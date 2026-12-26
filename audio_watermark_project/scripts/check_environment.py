"""阶段 1 的真实环境冒烟检查。

用法（在项目根目录）：
    .\\.venv\\Scripts\\python.exe scripts\\check_environment.py
    .\\.venv\\Scripts\\python.exe scripts\\check_environment.py --play

--play 会真实播放一段 0.45 秒的 440 Hz 低音量测试音，用来验证系统输出设备。
脚本会生成小体积测试 WAV；这些文件位于 data/originals 和 results/stage1_smoke，
已被 .gitignore 排除。
"""

from __future__ import annotations

import argparse
import importlib.metadata
import platform
import sys
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import (  # noqa: E402
    ORIGINALS_DIR,
    RESULTS_DIR,
    ensure_project_directories,
)
from src.audio import get_wav_info, play_wav, read_wav, write_wav  # noqa: E402
from src.video import (  # noqa: E402
    extract_audio,
    get_tool_path,
    get_tool_version,
    probe_media,
    run_ffmpeg,
)


def _package_version(name: str) -> str:
    return importlib.metadata.version(name)


def _print_passed(message: str) -> None:
    print(f"[PASS] {message}")


def check_wav_roundtrip_and_playback(play: bool) -> Path:
    """生成测试音，写 WAV、读回来比较，并可选地交给系统输出设备播放。"""

    sample_rate = 48_000
    duration_seconds = 0.45
    frame_count = round(sample_rate * duration_seconds)
    time_axis = np.arange(frame_count, dtype=np.float64) / sample_rate
    # 低音量 440 Hz 正弦波；首尾加 10 ms 线性淡入淡出，降低扬声器“咔哒”声。
    tone = 0.15 * np.sin(2.0 * np.pi * 440.0 * time_axis)
    fade_frames = min(round(sample_rate * 0.01), frame_count // 2)
    if fade_frames > 0:
        ramp = np.linspace(0.0, 1.0, fade_frames, endpoint=False)
        tone[:fade_frames] *= ramp
        tone[-fade_frames:] *= ramp[::-1]

    test_wav = ORIGINALS_DIR / "stage1_demo_tone.wav"
    write_wav(test_wav, tone.astype(np.float32), sample_rate, subtype="PCM_16")
    info = get_wav_info(test_wav)
    loaded, read_rate = read_wav(test_wav)
    peak_error = float(np.max(np.abs(loaded[:, 0] - tone)))

    assert read_rate == sample_rate, "读回采样率不一致"
    assert loaded.shape == (frame_count, 1), f"读回形状异常：{loaded.shape}"
    assert loaded.dtype == np.float32, f"读回 dtype 异常：{loaded.dtype}"
    assert peak_error < 1.0e-4, f"PCM_16 读取误差过大：{peak_error}"

    _print_passed(
        f"WAV 写入并读回：{info.sample_rate} Hz，{info.channels} 声道，"
        f"{info.frames} 帧，{info.duration_seconds:.3f} s，{info.subtype}，"
        f"最大绝对误差 {peak_error:.8f}"
    )
    print(f"       测试音频：{test_wav}")

    if play:
        default_output = sd.query_devices(kind="output")
        print(
            f"       默认输出设备：{default_output['name']} "
            f"（默认采样率 {default_output['default_samplerate']:.0f} Hz）"
        )
        started = time.perf_counter()
        played_seconds = play_wav(test_wav, blocking=True)
        elapsed = time.perf_counter() - started
        assert abs(played_seconds - duration_seconds) < 0.01
        _print_passed(f"真实调用系统输出设备播放完成，阻塞 {elapsed:.3f} s 后返回")
    else:
        print("[SKIP] 未传 --play：没有打开系统输出设备；仅验证读取与写入。")
    return test_wav


def check_ffmpeg() -> None:
    """使用真实 FFmpeg/FFprobe 子进程处理一段由 FFmpeg 生成的正弦音。"""

    print(f"       FFmpeg 路径：{get_tool_path('ffmpeg')}")
    print(f"       FFprobe 路径：{get_tool_path('ffprobe')}")
    ffmpeg_version = get_tool_version("ffmpeg")
    ffprobe_version = get_tool_version("ffprobe")
    assert "ffmpeg version" in ffmpeg_version.lower()
    assert "ffprobe version" in ffprobe_version.lower()
    print(f"       {ffmpeg_version}")
    print(f"       {ffprobe_version}")

    smoke_dir = RESULTS_DIR / "stage1_smoke"
    smoke_dir.mkdir(parents=True, exist_ok=True)
    generated_wav = smoke_dir / "ffmpeg_generated_tone.wav"
    extracted_wav = smoke_dir / "ffmpeg_extracted_audio.wav"

    result = run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=660:sample_rate=44100:duration=0.25",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            generated_wav,
        ]
    )
    assert result.returncode == 0 and generated_wav.is_file()
    _print_passed("FFmpeg 通过 lavfi 生成 0.25 s 双声道测试 WAV")

    metadata = probe_media(generated_wav)
    audio_streams = [s for s in metadata.get("streams", []) if s.get("codec_type") == "audio"]
    assert len(audio_streams) == 1
    stream = audio_streams[0]
    assert stream.get("codec_name") == "pcm_s16le"
    assert int(stream.get("sample_rate", 0)) == 44_100
    assert int(stream.get("channels", 0)) == 2
    _print_passed("FFprobe JSON 探测：pcm_s16le，44100 Hz，2 声道")

    extract_audio(generated_wav, extracted_wav, sample_rate=16_000, channels=1)
    extracted_info = get_wav_info(extracted_wav)
    extracted_samples, extracted_rate = read_wav(extracted_wav)
    assert extracted_info.subtype == "PCM_16"
    assert extracted_info.sample_rate == 16_000 and extracted_rate == 16_000
    assert extracted_info.channels == 1 and extracted_samples.shape[1] == 1
    assert np.max(np.abs(extracted_samples)) > 0.01
    _print_passed(
        f"FFmpeg 重采样/混为单声道并用本模块读回："
        f"{extracted_info.sample_rate} Hz，{extracted_info.channels} 声道，"
        f"{extracted_info.frames} 帧，峰值 {float(np.max(np.abs(extracted_samples))):.4f}"
    )
    print(f"       FFmpeg 生成文件：{generated_wav}")
    print(f"       FFmpeg 提取文件：{extracted_wav}")


def main() -> int:
    parser = argparse.ArgumentParser(description="阶段 1 音频与 FFmpeg 环境冒烟检查")
    parser.add_argument(
        "--play",
        action="store_true",
        help="真实播放 0.45 秒测试音，检查 Windows 输出设备",
    )
    args = parser.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ensure_project_directories()
    print("=== 阶段 1 环境检查 ===")
    print(f"时间：{time.strftime('%Y-%m-%d %H:%M:%S %z')}")
    print(f"操作系统：{platform.platform()}")
    print(f"Python：{platform.python_version()}（{sys.executable}）")
    print(
        "依赖："
        f"numpy {_package_version('numpy')}，"
        f"soundfile {_package_version('soundfile')}（libsndfile {sf.__libsndfile_version__}），"
        f"sounddevice {_package_version('sounddevice')}，"
        f"streamlit {_package_version('streamlit')}"
    )
    print(f"PortAudio：{sd.get_portaudio_version()[1]}")
    print()
    try:
        check_wav_roundtrip_and_playback(play=args.play)
        print()
        check_ffmpeg()
    except Exception as exc:  # 冒烟脚本需要把任何失败清楚打印出来并返回非零码
        print(f"[FAIL] {type(exc).__name__}: {exc}")
        return 1

    print()
    print("=== 全部阶段 1 冒烟检查通过 ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
