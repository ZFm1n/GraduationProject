"""阶段 2：WavMark 0.0.3 Baseline 的真实嵌入、盲提取与初步干扰实验。

重要声明
--------
水印嵌入和检测由第三方 WavMark 官方 Python API 完成；本脚本只负责工程编排，
不实现也不声称拥有 WavMark 的神经网络、同步或冗余算法。

默认流程
--------
1. 输入官方 WavMark 仓库附带的 example.wav，版权编号 MUSIC001；
2. 调用 WavMarkBaseline.embed_file 生成 16 kHz 单声道 PCM_16 水印 WAV；
3. 对原始未加水印音频做阴性对照，对正常水印 WAV 做盲提取；
4. 用 FFmpeg 生成 MP3 重编码（默认 128 kbps）和速度变化（默认 0.95x、1.05x）；
5. 对每个攻击输出只调用 WavMarkBaseline.extract_file，保存结果/耗时/BER；
6. 全部输入、输出、每次提取 JSON、嵌入 JSON、攻击说明、CSV/JSON 汇总和日志
   写入 results/stage2_wavmark/<版权编号>/。

运行（项目根目录）：
    .\\.venv\\Scripts\\python.exe scripts\\stage2_wavmark_experiment.py

任何失败都会如实写入结果，不修改结果来掩盖失败。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import logging
import platform
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import STAGE2_RESULTS_DIR  # noqa: E402
from src.audio import get_wav_info, read_wav  # noqa: E402
from src.video import extract_audio, get_tool_version, probe_media, run_ffmpeg  # noqa: E402
from src.watermark import (  # noqa: E402
    WAVMARK_SAMPLE_RATE,
    WavMarkBaseline,
    decode_copyright_id,
    encode_copyright_id,
)
from src.watermark.wavmark_baseline import (  # noqa: E402
    WAVMARK_MODEL_FILENAME,
    WAVMARK_MODEL_REPO_ID,
    WAVMARK_MODEL_SHA256,
    WAVMARK_PACKAGE_VERSION,
)

DEFAULT_INPUT = PROJECT_ROOT / "tests" / "assets" / "wavmark_example.wav"
LOGGER = logging.getLogger("stage2.wavmark")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _relative(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def _audio_summary(path: Path) -> dict[str, Any]:
    info = get_wav_info(path)
    samples, _ = read_wav(path)
    return {
        "path": path,
        "sample_rate": info.sample_rate,
        "channels": info.channels,
        "frames": info.frames,
        "duration_seconds": info.duration_seconds,
        "subtype": info.subtype,
        "peak": float(np.max(np.abs(samples))) if samples.size else 0.0,
        "rms": float(np.sqrt(np.mean(np.square(samples, dtype=np.float64)))) if samples.size else 0.0,
    }


def _snr_db(original: np.ndarray, processed: np.ndarray) -> float:
    """信号变化信噪比：10*log10(原信号能量/误差能量)，数组应为同一形状。"""

    original = np.asarray(original, dtype=np.float64).reshape(-1)
    processed = np.asarray(processed, dtype=np.float64).reshape(-1)
    if original.shape != processed.shape:
        raise ValueError(f"SNR 要求等长数组：{original.shape} vs {processed.shape}")
    noise_energy = float(np.sum((original - processed) ** 2))
    if noise_energy == 0.0:
        return float("inf")
    signal_energy = float(np.sum(original**2))
    return 10.0 * float(np.log10(max(signal_energy / noise_energy, 1.0e-30)))


def _setup_logging(log_path: Path) -> None:
    LOGGER.setLevel(logging.INFO)
    LOGGER.handlers.clear()
    LOGGER.propagate = False
    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s", "%Y-%m-%d %H:%M:%S")
    file_handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    file_handler.setFormatter(formatter)
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    LOGGER.addHandler(file_handler)
    LOGGER.addHandler(stream_handler)


def _environment_info() -> dict[str, Any]:
    import torch
    import torchaudio
    import wavmark

    return {
        "run_started_local": time.strftime("%Y-%m-%d %H:%M:%S %z"),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "wavmark_version": importlib.metadata.version("wavmark"),
        "torch_version": torch.__version__,
        "torch_cuda_available": bool(torch.cuda.is_available()),
        "torch_num_threads": int(torch.get_num_threads()),
        "torchaudio_version": torchaudio.__version__,
        "numpy_version": np.__version__,
        "soundfile_version": sf.__version__,
        "libsndfile_version": sf.__libsndfile_version__,
        "ffmpeg_version": get_tool_version("ffmpeg"),
        "ffprobe_version": get_tool_version("ffprobe"),
        "wavmark_module_file": str(Path(wavmark.__file__).resolve()),
        "third_party_baseline": {
            "name": "WavMark",
            "version": WAVMARK_PACKAGE_VERSION,
            "license": "MIT",
            "source": "https://github.com/wavmark/wavmark",
            "paper": "arXiv:2308.12770",
            "used_api": ["load_model", "encode_watermark", "decode_watermark"],
        },
        "model": {
            "repo_id": WAVMARK_MODEL_REPO_ID,
            "filename": WAVMARK_MODEL_FILENAME,
            "expected_sha256": WAVMARK_MODEL_SHA256,
        },
    }


def _evaluate_extraction(
    *,
    case: str,
    expected_copyright_id: str | None,
    extraction: Any,
    extraction_path: Path,
    output_root: Path,
    input_audio: dict[str, Any],
    extraction_input_for_attack: Path,
    attack_parameters: dict[str, Any],
) -> dict[str, Any]:
    """把一次真实提取整理为 JSON；成功仅按恢复出的位和 ID 判断。"""

    expected_payload = (
        tuple(int(bit) for bit in encode_copyright_id(expected_copyright_id))
        if expected_copyright_id is not None
        else None
    )
    detected = bool(extraction.detected)
    extracted_payload = extraction.payload
    if expected_payload is None:
        # 阴性对照：目标是“不要检测到水印”。
        success = not detected
        bit_errors = None
        ber_percent = None
    else:
        success = (
            detected
            and extraction.copyright_id == expected_copyright_id
            and extracted_payload == expected_payload
        )
        if extracted_payload is None:
            # 没有通过固定 16-bit 同步模式时没有有效负载，BER 记为 null 而非伪造 100%。
            bit_errors = None
            ber_percent = None
        else:
            bit_errors = sum(int(a != b) for a, b in zip(expected_payload, extracted_payload))
            bit_errors += abs(len(expected_payload) - len(extracted_payload))
            ber_percent = 100.0 * bit_errors / len(expected_payload)

    record = {
        "schema_version": 1,
        "case": case,
        "algorithm": "WavMark 0.0.3 (third-party baseline)",
        "blind_extraction": True,
        "expected_copyright_id": expected_copyright_id,
        "expected_payload_bits": list(expected_payload) if expected_payload is not None else None,
        "extraction_input": _relative(extraction_input_for_attack, output_root),
        "extraction_input_audio": {
            "sample_rate": input_audio["sample_rate"],
            "channels": input_audio["channels"],
            "frames": input_audio["frames"],
            "duration_seconds": input_audio["duration_seconds"],
            "subtype": input_audio["subtype"],
        },
        "attack_parameters": attack_parameters,
        "status": extraction.status,
        "detected": detected,
        "extracted_copyright_id": extraction.copyright_id,
        "extracted_payload_bits": list(extracted_payload) if extracted_payload is not None else None,
        "matched_windows": int(extraction.matched_windows),
        "matched_positions_samples": list(extraction.match_positions_samples),
        "matched_positions_seconds": list(extraction.match_positions_seconds),
        "extraction_seconds": float(extraction.elapsed_seconds),
        "bit_errors": bit_errors,
        "ber_percent": ber_percent,
        "success": bool(success),
        "decision_rule": (
            "阴性对照：未检测到即成功；水印样本：检测到且恢复的全部 16 bit 与预期相同、"
            "映射版权 ID 相同才成功。"
        ),
        "extraction_result_file": _relative(extraction_path, output_root),
    }
    _write_json(extraction_path, record)
    return record


def _error_record(
    *,
    case: str,
    expected_copyright_id: str | None,
    exc: Exception,
    extraction_path: Path,
    output_root: Path,
    attack_parameters: dict[str, Any],
) -> dict[str, Any]:
    """真实异常也写入结果，绝不丢案或改成成功。"""

    record = {
        "schema_version": 1,
        "case": case,
        "algorithm": "WavMark 0.0.3 (third-party baseline)",
        "blind_extraction": True,
        "expected_copyright_id": expected_copyright_id,
        "attack_parameters": attack_parameters,
        "status": "error",
        "detected": None,
        "extracted_copyright_id": None,
        "matched_windows": None,
        "extraction_seconds": None,
        "bit_errors": None,
        "ber_percent": None,
        "success": False,
        "error_type": type(exc).__name__,
        "error_message": str(exc),
        "extraction_result_file": _relative(extraction_path, output_root),
    }
    _write_json(extraction_path, record)
    return record


def _summary_row(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "case": record["case"],
        "algorithm": record["algorithm"],
        "expected_copyright_id": record.get("expected_copyright_id"),
        "extracted_copyright_id": record.get("extracted_copyright_id"),
        "status": record.get("status"),
        "detected": record.get("detected"),
        "success": record.get("success"),
        "bit_errors": record.get("bit_errors"),
        "ber_percent": record.get("ber_percent"),
        "matched_windows": record.get("matched_windows"),
        "extraction_seconds": record.get("extraction_seconds"),
        "result_file": record.get("extraction_result_file"),
    }


def _prepare_mp3_attack(watermarked: Path, attacks_dir: Path, copyright_id: str, bitrate_kbps: int) -> tuple[Path, Path, dict[str, Any]]:
    mp3_path = attacks_dir / f"{copyright_id}_mp3_{bitrate_kbps}kbps.mp3"
    decoded_wav = attacks_dir / f"{copyright_id}_mp3_{bitrate_kbps}kbps_decoded.wav"
    started = time.perf_counter()
    run_ffmpeg(
        [
            "-i",
            watermarked,
            "-vn",
            "-map",
            "0:a:0",
            "-c:a",
            "libmp3lame",
            "-b:a",
            f"{bitrate_kbps}k",
            mp3_path,
        ]
    )
    metadata = probe_media(mp3_path)
    audio_stream = next(stream for stream in metadata["streams"] if stream.get("codec_type") == "audio")
    # 真实 MP3 不能直接被本项目 WAV 读取器解码；先由 FFmpeg 解码为 16 kHz 单声道 PCM WAV。
    extract_audio(mp3_path, decoded_wav, sample_rate=WAVMARK_SAMPLE_RATE, channels=1)
    elapsed = time.perf_counter() - started
    return mp3_path, decoded_wav, {
        "attack_type": "mp3_reencode",
        "attack_seconds": float(elapsed),
        "encoder": "libmp3lame",
        "requested_bitrate_kbps": bitrate_kbps,
        "ffprobe_codec_name": audio_stream.get("codec_name"),
        "ffprobe_bit_rate": audio_stream.get("bit_rate"),
        "mp3_file_bytes": mp3_path.stat().st_size,
        "decoded_wav_sample_rate": WAVMARK_SAMPLE_RATE,
        "decoded_wav_channels": 1,
    }


def _prepare_speed_attack(watermarked: Path, attacks_dir: Path, copyright_id: str, factor: float) -> tuple[Path, dict[str, Any]]:
    if not 0.5 <= factor <= 2.0:
        raise ValueError("本实验的 atempo 速度因子须在 0.5~2.0 范围内")
    label = format(factor, "g")
    attacked_wav = attacks_dir / f"{copyright_id}_speed_{label}x.wav"
    started = time.perf_counter()
    # atempo 改变速度/时长而尽量保持音高；输出统一为 WavMark 要求的 16 kHz 单声道 PCM WAV。
    run_ffmpeg(
        [
            "-i",
            watermarked,
            "-vn",
            "-af",
            f"atempo={label}",
            "-ar",
            str(WAVMARK_SAMPLE_RATE),
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            attacked_wav,
        ]
    )
    info = get_wav_info(attacked_wav)
    return attacked_wav, {
        "attack_type": "speed_change",
        "attack_seconds": float(time.perf_counter() - started),
        "ffmpeg_audio_filter": "atempo",
        "speed_factor": factor,
        "pitch_preserved_by_filter": True,
        "output_sample_rate": info.sample_rate,
        "output_channels": info.channels,
        "output_frames": info.frames,
        "output_duration_seconds": info.duration_seconds,
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="WavMark Baseline 真实嵌入/盲提取实验")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="原始 WAV（默认 WavMark 官方 example.wav）")
    parser.add_argument("--copyright-id", default="MUSIC001", help="测试版权编号，格式 MUSIC000~MUSIC999")
    parser.add_argument("--output-dir", type=Path, default=None, help="实验输出目录")
    parser.add_argument("--mp3-bitrates", type=int, nargs="*", default=[128], help="MP3 CBR 码率列表（kbps）")
    parser.add_argument("--speed-factors", type=float, nargs="*", default=[0.95, 1.05], help="FFmpeg atempo 速度因子列表")
    parser.add_argument("--skip-negative-control", action="store_true", help="不运行原始未加水印阴性对照")
    args = parser.parse_args()

    # 先校验编号格式，避免跑了很久模型才发现编号不可表示。
    expected_payload = tuple(int(bit) for bit in encode_copyright_id(args.copyright_id))
    decoded_id = decode_copyright_id(expected_payload)
    if decoded_id != args.copyright_id:
        raise AssertionError("版权编号编解码往返不一致")
    if not args.input.is_file():
        raise FileNotFoundError(f"输入 WAV 不存在：{args.input}")

    output_root = (args.output_dir or (STAGE2_RESULTS_DIR / args.copyright_id)).resolve()
    artifacts_dir = output_root / "artifacts"
    attacks_dir = artifacts_dir / "attacks"
    extractions_dir = output_root / "extractions"
    for directory in (output_root, artifacts_dir, attacks_dir, extractions_dir):
        directory.mkdir(parents=True, exist_ok=True)
    _setup_logging(output_root / "run.log")

    started_all = time.perf_counter()
    LOGGER.info("=== WavMark 0.0.3 Baseline 真实实验开始（第三方算法，非自主实现） ===")
    LOGGER.info("输入：%s；版权编号：%s；输出目录：%s", args.input, args.copyright_id, output_root)
    LOGGER.info("编号适配：%s -> 16 bit %s -> %s", args.copyright_id, list(expected_payload), decoded_id)

    environment = _environment_info()
    # 这些是运行环境/记录信息；不把本机完整 Python 路径复制到后续提交的报告中。
    _write_json(output_root / "environment.json", environment)
    LOGGER.info("Windows=%s Python=%s", environment["platform"], environment["python"])
    LOGGER.info(
        "wavmark=%s torch=%s (cuda=%s, threads=%s) torchaudio=%s librosa=%s",
        environment["wavmark_version"],
        environment["torch_version"],
        environment["torch_cuda_available"],
        environment["torch_num_threads"],
        environment["torchaudio_version"],
        importlib.metadata.version("librosa"),
    )
    LOGGER.info("FFmpeg：%s", environment["ffmpeg_version"])
    LOGGER.info("FFprobe：%s", environment["ffprobe_version"])
    LOGGER.info("官方模型来源：%s / %s", WAVMARK_MODEL_REPO_ID, WAVMARK_MODEL_FILENAME)

    # 保存原始输入副本，并记录哈希。
    input_artifact = artifacts_dir / f"{args.copyright_id}_original.wav"
    if args.input.resolve() != input_artifact.resolve():
        shutil.copy2(args.input, input_artifact)
    input_info = _audio_summary(input_artifact)
    input_sha256 = _sha256(input_artifact)
    LOGGER.info(
        "原始输入副本：%s（%s Hz，%s 声道，%s 帧，%.3f s，%s，SHA-256=%s）",
        _relative(input_artifact, output_root),
        input_info["sample_rate"],
        input_info["channels"],
        input_info["frames"],
        input_info["duration_seconds"],
        input_info["subtype"],
        input_sha256,
    )

    # 加载官方 WavMark；不是本项目模型，也不训练或改写权重。
    baseline = WavMarkBaseline()
    LOGGER.info("加载官方模型...")
    load_started = time.perf_counter()
    baseline.load()
    load_seconds = time.perf_counter() - load_started
    if baseline.model_path is None or _sha256(baseline.model_path) != WAVMARK_MODEL_SHA256:
        raise RuntimeError("加载后的模型路径或权重 SHA-256 与官方固定值不一致")
    LOGGER.info(
        "模型已加载：device=%s，加载耗时 %.3f s，权重 SHA-256 校验一致；官方 load_model 已设为 eval。",
        baseline.device,
        load_seconds,
    )

    # 真实嵌入，使用 MUSIC001。
    watermarked_path = artifacts_dir / f"{args.copyright_id}_watermarked.wav"
    LOGGER.info("开始 WavMark 官方 encode_watermark 嵌入 %s ...", args.copyright_id)
    embed = baseline.embed_file(input_artifact, watermarked_path, args.copyright_id, show_progress=False)
    watermarked_info = _audio_summary(watermarked_path)
    original_samples, original_rate = read_wav(input_artifact)
    watermarked_samples, watermarked_rate = read_wav(watermarked_path)
    if original_rate != WAVMARK_SAMPLE_RATE or watermarked_rate != WAVMARK_SAMPLE_RATE:
        raise AssertionError("官方样例应保持 16 kHz")
    if original_samples.shape != watermarked_samples.shape:
        raise AssertionError("嵌入前后形状不一致")
    post_write_snr = _snr_db(original_samples, watermarked_samples)
    LOGGER.info(
        "嵌入完成：耗时 %.3f s，encoded_sections=%s，skip_sections=%s，WavMark 报告 SNR=%.4f dB，保存 PCM_16 后实测 SNR=%.4f dB",
        embed.encode_seconds,
        embed.encoded_sections,
        embed.skipped_sections,
        embed.snr_db,
        post_write_snr,
    )
    LOGGER.info(
        "水印输出：%s（%s Hz，%s 声道，%s 帧，%.3f s，%s，峰值 %.6f，SHA-256=%s）",
        _relative(watermarked_path, output_root),
        watermarked_info["sample_rate"],
        watermarked_info["channels"],
        watermarked_info["frames"],
        watermarked_info["duration_seconds"],
        watermarked_info["subtype"],
        watermarked_info["peak"],
        _sha256(watermarked_path),
    )
    embedding_record = {
        "schema_version": 1,
        "algorithm": "WavMark 0.0.3 (third-party baseline)",
        "third_party": environment["third_party_baseline"],
        "model_sha256": WAVMARK_MODEL_SHA256,
        "model_load_seconds": float(load_seconds),
        "device": baseline.device,
        "copyright_id": args.copyright_id,
        "payload_bits": list(expected_payload),
        "payload_integer": int(args.copyright_id.removeprefix("MUSIC")),
        "payload_bits_count": 16,
        "fixed_pattern_bits_count": 16,
        "official_api_parameters": {
            "sample_rate_hz": WAVMARK_SAMPLE_RATE,
            "pattern_bit_length": 16,
            "min_snr_db": 20,
            "max_snr_db": 38,
            "show_progress": False,
        },
        "input_artifact": _relative(input_artifact, output_root),
        "input_sha256": input_sha256,
        "input_audio": {k: v for k, v in input_info.items() if k != "path"},
        "output_artifact": _relative(watermarked_path, output_root),
        "output_sha256": _sha256(watermarked_path),
        "output_audio": {k: v for k, v in watermarked_info.items() if k != "path"},
        "metrics": {
            "wavmark_reported_snr_db": embed.snr_db,
            "post_pcm16_write_snr_db": post_write_snr,
            "encode_seconds": embed.encode_seconds,
            "encoded_sections": embed.encoded_sections,
            "skipped_sections": embed.skipped_sections,
        },
        "notes": [
            "嵌入/同步/检测由第三方 WavMark 算法完成，本项目仅做编号适配与文件封装。",
            "SNR 衡量水印音频相对原音频的变化，不等同于主观不可感知性结论。",
            "未做 PESQ 感知评价。",
        ],
    }
    _write_json(output_root / "embedding.json", embedding_record)

    records: list[dict[str, Any]] = []
    attacks_metadata: list[dict[str, Any]] = []

    def run_extraction_case(
        case: str,
        expected_id: str | None,
        extraction_input: Path,
        attack_parameters: dict[str, Any],
    ) -> dict[str, Any]:
        LOGGER.info("开始盲提取：case=%s，输入=%s", case, _relative(extraction_input, output_root))
        extraction_input_info = _audio_summary(extraction_input)
        extraction_path = extractions_dir / f"{case}.json"
        try:
            extraction = baseline.extract_file(extraction_input, show_progress=False)
            record = _evaluate_extraction(
                case=case,
                expected_copyright_id=expected_id,
                extraction=extraction,
                extraction_path=extraction_path,
                output_root=output_root,
                input_audio=extraction_input_info,
                extraction_input_for_attack=extraction_input,
                attack_parameters=attack_parameters,
            )
            LOGGER.info(
                "盲提取结束：case=%s，status=%s，detected=%s，提取编号=%s，成功=%s，bit_errors=%s，BER=%s，匹配窗口=%s，耗时 %.3f s",
                case,
                record["status"],
                record["detected"],
                record["extracted_copyright_id"],
                record["success"],
                record["bit_errors"],
                record["ber_percent"],
                record["matched_windows"],
                record["extraction_seconds"],
            )
            return record
        except Exception as exc:
            LOGGER.exception("case=%s 提取发生真实异常：%s", case, exc)
            return _error_record(
                case=case,
                expected_copyright_id=expected_id,
                exc=exc,
                extraction_path=extraction_path,
                output_root=output_root,
                attack_parameters=attack_parameters,
            )

    # 阴性对照：原始音频没有水印，应该检测不到。不参与“提取成功率”的分母。
    if not args.skip_negative_control:
        records.append(
            run_extraction_case(
                "unwatermarked_control",
                None,
                input_artifact,
                {"attack_type": "none_negative_control", "note": "原始未加水印音频"},
            )
        )

    # 正常水印音频不做任何攻击。
    records.append(run_extraction_case("clean", args.copyright_id, watermarked_path, {"attack_type": "none"}))

    # MP3 重编码攻击：ffmpeg -> mp3 -> ffmpeg 解码成 16k 单声道 WAV -> 盲提取。
    for bitrate in args.mp3_bitrates:
        if bitrate <= 0:
            raise ValueError("MP3 码率必须为正整数")
        case = f"mp3_{bitrate}kbps"
        LOGGER.info("生成 MP3 攻击：bitrate=%s kbps（libmp3lame）", bitrate)
        mp3_path, decoded_wav, metadata = _prepare_mp3_attack(watermarked_path, attacks_dir, args.copyright_id, bitrate)
        metadata.update(
            {
                "case": case,
                "artifact": _relative(mp3_path, output_root),
                "decoded_artifact": _relative(decoded_wav, output_root),
                "mp3_sha256": _sha256(mp3_path),
                "decoded_wav_sha256": _sha256(decoded_wav),
            }
        )
        attacks_metadata.append(metadata)
        LOGGER.info(
            "MP3 生成并解码完成：耗时 %.3f s，codec=%s，码率≈%s bit/s，MP3 大小=%s bytes，解码 WAV=%s 帧",
            metadata["attack_seconds"],
            metadata["ffprobe_codec_name"],
            metadata["ffprobe_bit_rate"],
            metadata["mp3_file_bytes"],
            get_wav_info(decoded_wav).frames,
        )
        records.append(
            run_extraction_case(
                case,
                args.copyright_id,
                decoded_wav,
                {
                    "attack_type": "mp3_reencode",
                    "requested_bitrate_kbps": bitrate,
                    "encoder": "libmp3lame",
                    "decoded_to_16k_mono_wav": True,
                    "attack_artifact": _relative(mp3_path, output_root),
                    "attack_seconds": metadata["attack_seconds"],
                },
            )
        )

    # 速度变化攻击：FFmpeg atempo（保持音高），输出 16k 单声道 PCM WAV。
    for factor in args.speed_factors:
        case = f"speed_{format(factor, 'g')}x"
        LOGGER.info("生成速度变化攻击：atempo=%s", format(factor, "g"))
        speed_wav, metadata = _prepare_speed_attack(watermarked_path, attacks_dir, args.copyright_id, factor)
        metadata.update({"case": case, "artifact": _relative(speed_wav, output_root), "sha256": _sha256(speed_wav)})
        attacks_metadata.append(metadata)
        LOGGER.info(
            "速度变化完成：耗时 %.3f s，factor=%s，输出时长 %.3f s（原始水印 %.3f s），帧数=%s",
            metadata["attack_seconds"],
            factor,
            metadata["output_duration_seconds"],
            watermarked_info["duration_seconds"],
            metadata["output_frames"],
        )
        records.append(
            run_extraction_case(
                case,
                args.copyright_id,
                speed_wav,
                {
                    "attack_type": "speed_change",
                    "speed_factor": factor,
                    "ffmpeg_audio_filter": "atempo",
                    "pitch_preserved_by_filter": True,
                    "attack_artifact": _relative(speed_wav, output_root),
                    "attack_seconds": metadata["attack_seconds"],
                },
            )
        )

    _write_json(output_root / "attacks.json", attacks_metadata)
    summary_rows = [_summary_row(record) for record in records]
    summary_payload = {
        "schema_version": 1,
        "algorithm": "WavMark 0.0.3 (third-party baseline)",
        "copyright_id": args.copyright_id,
        "payload_bits": list(expected_payload),
        "definitions": {
            "ber": "仅对检测到并返回 16 bit 负载的样本，按预期负载与恢复负载不同位数/16计算；未检测到记为 null。",
            "success": "水印样本要求检测到、全部 16 bit 正确且映射版权 ID 正确；unwatermarked_control 要求未检测到。",
            "detection": "WavMark 官方默认：16-bit 固定模式完全匹配才认为有候选窗口。",
        },
        "records": summary_rows,
    }
    _write_json(output_root / "summary.json", summary_payload)
    csv_fields = list(summary_rows[0].keys()) if summary_rows else []
    with (output_root / "summary.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=csv_fields)
        writer.writeheader()
        writer.writerows(summary_rows)

    LOGGER.info("=== 汇总 ===")
    for row in summary_rows:
        LOGGER.info(
            "%-24s 期望=%-9s 提取=%-9s status=%-12s success=%-5s BER=%-6s 窗口=%-4s 耗时=%ss",
            row["case"],
            row["expected_copyright_id"],
            row["extracted_copyright_id"],
            row["status"],
            row["success"],
            row["ber_percent"],
            row["matched_windows"],
            None if row["extraction_seconds"] is None else round(row["extraction_seconds"], 3),
        )
    clean_record = next(record for record in records if record["case"] == "clean")
    LOGGER.info("实验总耗时 %.3f s；结果目录：%s", time.perf_counter() - started_all, output_root)
    LOGGER.info(
        "干净水印 WAV 验收：%s（必须 true 才满足阶段 2 基本验收）",
        clean_record["success"],
    )
    if clean_record["success"] is not True:
        LOGGER.error("正常水印音频未能恢复出正确版权编号，阶段 2 基本验收失败。")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
