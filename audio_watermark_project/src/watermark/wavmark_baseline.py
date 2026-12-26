"""WavMark 0.0.3 的第三方 Baseline 集成层（不是自主水印算法）。

来源与归属
==========
- 项目：WavMark（https://github.com/wavmark/wavmark），MIT License。
- 论文：Guangyu Chen 等, "WavMark: Watermarking for Audio Generation",
  arXiv:2308.12770, 2023。
- PyPI：``wavmark==0.0.3``；本文件只调用其公开的
  ``load_model / encode_watermark / decode_watermark``，没有复制或改写
  WavMark 的神经网络、STFT 或同步检测算法。

本文件自主实现的部分仅是工程适配：
1. 把本项目的编号 ``MUSIC000~MUSIC999`` 映射为 16 bit 自定义负载；
2. 使用本项目的 WAV 模块读入音频，按 WavMark 要求取单声道并重采样到 16 kHz；
3. 将官方返回值整理成可记录的结果，并处理文件保存、输入校验和错误提示。

算法限制（来自第三方公开源码）
==============================
- WavMark 的自定义负载为 16 bit，另 16 bit 为固定同步模式；
- 官方 Python API 面向约 16 kHz 单声道信号；多声道时与官方工具一致，
  只取第一个声道，非 16 kHz 输入会重采样后再处理；
- 官方 ``encode_watermark`` 默认将音频按 16000 点有效区和 1600 点偏移区
  分块重复嵌入，因此至少需要 17600 个 16 kHz 采样（1.100 秒）才有一段
  可嵌入区域。输出 WavMark 会覆盖原音频格式；本集成层保存为单声道 16 kHz PCM_16 WAV。

不要把本文件或调用结果描述成“自主水印算法”。自主跨帧算法属于后续阶段。
"""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from config import WAVMARK_HUB_CACHE_DIR
from src.audio.audio_io import read_wav, write_wav
from src.watermark.copyright_id import (
    PAYLOAD_BITS,
    InvalidCopyrightPayload,
    decode_copyright_id,
    encode_copyright_id,
)

# 以下身份信息用于确认实际使用的是官方发布的第三方模型。
WAVMARK_PACKAGE_VERSION = "0.0.3"
WAVMARK_MODEL_REPO_ID = "M4869/WavMark"
WAVMARK_MODEL_FILENAME = (
    "step59000_snr39.99_pesq4.35_BERP_none0.30_mean1.81_std1.81.model.pkl"
)
# Hugging Face 仓库文件元数据公布的 LFS SHA-256，2026-12-26 实测一致。
WAVMARK_MODEL_SHA256 = "7a3d873d115c2c644685fb4cf109bdb299718296b88c871d3cf1c8e4cbc13144"

WAVMARK_SAMPLE_RATE = 16_000
# 官方 encode_watermark 调用 add_watermark(... num_point=16000, shift_range=0.1 ...)，
# 分块长度 = 16000 + 1600 = 17600。小于该长度官方实现会断言失败。
WAVMARK_MIN_SAMPLES = 17_600
WAVMARK_MIN_DURATION_SECONDS = WAVMARK_MIN_SAMPLES / WAVMARK_SAMPLE_RATE


class WavMarkError(RuntimeError):
    """WavMark 集成层异常基类。"""


class WavMarkDependencyError(WavMarkError):
    """未安装 WavMark/PyTorch 或依赖无法导入。"""


class WavMarkModelError(WavMarkError):
    """官方模型权重下载、校验或加载失败。"""


@dataclass(frozen=True)
class EmbedResult:
    """一次 WAV 水印嵌入的真实元数据。"""

    input_path: Path
    output_path: Path
    copyright_id: str
    payload: tuple[int, ...]
    snr_db: float
    encode_seconds: float
    encoded_sections: int
    skipped_sections: int
    original_sample_rate: int
    original_channels: int
    resampled: bool
    wavmark_sample_rate: int = WAVMARK_SAMPLE_RATE
    output_subtype: str = "PCM_16"
    raw_info: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass(frozen=True)
class ExtractionResult:
    """一次 WavMark 盲提取结果。

    盲提取阶段只读取待检测音频；不接收原始音频、原始负载或预期版权 ID。
    ``status`` 为 ``extracted``、``not_detected`` 或 ``invalid_code``。
    """

    input_path: Path
    status: str
    detected: bool
    copyright_id: str | None
    payload: tuple[int, ...] | None
    matched_windows: int
    match_positions_samples: tuple[int, ...]
    match_positions_seconds: tuple[float, ...]
    elapsed_seconds: float
    wavmark_sample_rate: int = WAVMARK_SAMPLE_RATE
    raw_info: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _plain_info(info: dict[str, Any]) -> dict[str, Any]:
    """只把 numpy 标量转成 Python 标量，保留其余官方字段原名。"""

    return {
        key: value.item() if isinstance(value, np.generic) else value
        for key, value in info.items()
    }


def ensure_model_file(cache_dir: str | os.PathLike[str] | None = None) -> Path:
    """获取并校验官方 WavMark 预训练权重，返回本地文件路径。

    权重下载到项目的 ``.tools/huggingface/hub``（已由 .gitignore 排除），
    校验发布在 Hugging Face 仓库元数据中的 SHA-256 后才返回。
    若本机已有正确缓存，huggingface_hub 会直接复用而不重复下载。
    """

    target_cache = Path(cache_dir) if cache_dir is not None else WAVMARK_HUB_CACHE_DIR
    target_cache.mkdir(parents=True, exist_ok=True)
    # 避免 Windows 无开发者模式时的长警告淹没真实运行日志；不改变下载行为。
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as exc:  # pragma: no cover - 依赖缺失的防御性分支
        raise WavMarkDependencyError(
            "未安装 huggingface-hub，请先运行 pip install -r requirements.txt"
        ) from exc

    try:
        cached_path = hf_hub_download(
            repo_id=WAVMARK_MODEL_REPO_ID,
            filename=WAVMARK_MODEL_FILENAME,
            cache_dir=str(target_cache),
        )
    except Exception as exc:
        raise WavMarkModelError(
            "下载 WavMark 官方权重失败，请检查 huggingface.co 网络连通性或已有缓存。"
            f"原始错误：{type(exc).__name__}: {exc}"
        ) from exc

    model_path = Path(cached_path)
    actual = _sha256_file(model_path)
    if actual.lower() != WAVMARK_MODEL_SHA256:
        raise WavMarkModelError(
            "WavMark 权重 SHA-256 校验失败："
            f"期望 {WAVMARK_MODEL_SHA256}，实际 {actual}；拒绝加载。"
        )
    return model_path


def _read_as_wavmark_signal(
    path: str | os.PathLike[str],
) -> tuple[np.ndarray, dict[str, Any]]:
    """读取 WAV 并转成 WavMark 期望的单声道 16 kHz float32 一维数组。

    多声道取第一声道（与 WavMark 官方 file_reader 的行为一致），
    非 16 kHz 用 WavMark 同样依赖的 resampy 重采样。
    """

    samples, sample_rate = read_wav(path)
    original_channels = int(samples.shape[1])
    original_frames = int(samples.shape[0])
    # read_wav 默认 always_2d=True -> (帧数, 声道数)。
    signal = np.ascontiguousarray(samples[:, 0], dtype=np.float32)
    resampled = sample_rate != WAVMARK_SAMPLE_RATE
    if resampled:
        try:
            import resampy
        except ImportError as exc:  # pragma: no cover
            raise WavMarkDependencyError(
                "输入不是 16 kHz，需要 resampy 重采样；请安装 requirements.txt"
            ) from exc
        signal = np.asarray(
            resampy.resample(signal.astype(np.float64), sample_rate, WAVMARK_SAMPLE_RATE),
            dtype=np.float32,
        )
    signal = np.ascontiguousarray(signal.reshape(-1), dtype=np.float32)
    metadata = {
        "original_sample_rate": int(sample_rate),
        "original_channels": original_channels,
        "original_frames": original_frames,
        "resampled": bool(resampled),
        "wavmark_frames": int(signal.shape[0]),
    }
    return signal, metadata


class WavMarkBaseline:
    """官方 WavMark 0.0.3 的薄封装，用于“路线 A”第三方 Baseline。

    典型用法::

        baseline = WavMarkBaseline()
        embed = baseline.embed_file("input.wav", "watermarked.wav", "MUSIC001")
        extracted = baseline.extract_file("watermarked.wav")

    其中 ``extract_file`` 完全盲提取：它只接收待检测文件，不接触原音频或
    预期编号。构造对象时不会加载模型；首次实际嵌入/提取才加载。
    """

    def __init__(
        self,
        *,
        model_path: str | os.PathLike[str] | None = None,
        cache_dir: str | os.PathLike[str] | None = None,
        device: str | None = None,
        decode_batch_size: int = 10,
    ) -> None:
        if isinstance(decode_batch_size, bool) or not isinstance(decode_batch_size, int) or decode_batch_size <= 0:
            raise ValueError("decode_batch_size 必须是正整数")
        self._requested_model_path = Path(model_path) if model_path is not None else None
        self._cache_dir = Path(cache_dir) if cache_dir is not None else None
        self._requested_device = device
        self.decode_batch_size = decode_batch_size
        self._wavmark: Any = None
        self._torch: Any = None
        self._model: Any = None
        self._device_name: str | None = None
        self._resolved_model_path: Path | None = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    @property
    def device(self) -> str | None:
        return self._device_name

    @property
    def model_path(self) -> Path | None:
        return self._resolved_model_path

    def load(self) -> "WavMarkBaseline":
        """加载官方模型并返回自身（可链式调用）；重复调用不会重复加载。"""

        if self._model is not None:
            return self
        try:
            import torch
            import wavmark
        except Exception as exc:  # ImportError 或二进制扩展加载错误
            raise WavMarkDependencyError(
                "无法导入 WavMark/PyTorch，请运行 pip install -r requirements.txt。"
                f"原始错误：{type(exc).__name__}: {exc}"
            ) from exc

        model_path = (
            self._requested_model_path
            if self._requested_model_path is not None
            else ensure_model_file(self._cache_dir)
        )
        if not model_path.is_file():
            raise WavMarkModelError(f"WavMark 权重文件不存在：{model_path}")
        device_name = self._requested_device or ("cuda:0" if torch.cuda.is_available() else "cpu")
        try:
            device = torch.device(device_name)
            model = wavmark.load_model(path=str(model_path))
            model = model.to(device)
            model.eval()
        except Exception as exc:
            raise WavMarkModelError(
                f"加载官方 WavMark 权重失败（{model_path}，device={device_name}）：{exc}"
            ) from exc
        self._torch, self._wavmark, self._model = torch, wavmark, model
        self._device_name = str(device)
        self._resolved_model_path = model_path
        return self

    def _too_short_message(self, samples: int, action: str) -> str:
        return (
            f"WavMark 官方默认参数要求至少 {WAVMARK_MIN_SAMPLES} 个 16 kHz 采样"
            f"（{WAVMARK_MIN_DURATION_SECONDS:.3f} 秒）才能{action}；"
            f"当前（取单声道并转为 16 kHz 后）只有 {samples} 个采样。"
        )

    def embed_file(
        self,
        input_path: str | os.PathLike[str],
        output_path: str | os.PathLike[str],
        copyright_id: str,
        *,
        show_progress: bool = False,
    ) -> EmbedResult:
        """嵌入 WavMark 水印并把官方输出保存为单声道 16 kHz PCM_16 WAV。

        嵌入的是 ``copyright_id`` 经本项目适配得到的 16 bit 负载。
        ``snr_db`` 来自 WavMark 官方 ``encode_watermark`` 返回的 info["snr"]。
        """

        payload_array = encode_copyright_id(copyright_id)  # 先校验编号，再触碰模型
        source = Path(input_path)
        target = Path(output_path)
        if source.resolve() == target.resolve():
            raise ValueError("输入 WAV 与输出 WAV 不能是同一个文件")
        signal, meta = _read_as_wavmark_signal(source)
        if signal.shape[0] < WAVMARK_MIN_SAMPLES:
            raise ValueError(self._too_short_message(int(signal.shape[0]), "嵌入"))

        self.load()
        started = time.perf_counter()
        try:
            # 调用第三方公开 Python API；模型加载/前后向与同步均由 WavMark 实现。
            watermarked, raw_info = self._wavmark.encode_watermark(
                self._model,
                signal,
                payload_array,
                show_progress=show_progress,
            )
        except Exception as exc:
            raise WavMarkError(f"WavMark 官方 encode_watermark 执行失败：{exc}") from exc
        encode_seconds = time.perf_counter() - started
        watermarked = np.asarray(watermarked, dtype=np.float32).reshape(-1)
        if watermarked.shape[0] != signal.shape[0]:
            raise WavMarkError(
                "WavMark 输出长度异常："
                f"输入 {signal.shape[0]} 帧，输出 {watermarked.shape[0]} 帧"
            )
        if not np.isfinite(watermarked).all():
            raise WavMarkError("WavMark 输出包含 NaN 或无穷大，拒绝保存")
        peak = float(np.max(np.abs(watermarked))) if watermarked.size else 0.0
        if peak > 1.0:
            raise WavMarkError(
                f"WavMark 嵌入后的峰值 {peak:.6f} 超过 PCM_16 的 [-1, 1] 可表示范围；"
                "本集成层不会悄悄削波，请先降低输入音频增益再试。"
            )
        # 用本项目的原子写入保存官方输出，量化格式固定为 PCM_16。
        write_wav(target, watermarked, WAVMARK_SAMPLE_RATE, subtype="PCM_16")
        info = _plain_info(raw_info if isinstance(raw_info, dict) else {})
        try:
            snr_db = float(info["snr"])
        except (KeyError, TypeError, ValueError) as exc:
            raise WavMarkError("WavMark 返回值缺少有效的 SNR 信息") from exc
        return EmbedResult(
            input_path=source,
            output_path=target,
            copyright_id=copyright_id,
            payload=tuple(int(bit) for bit in payload_array),
            snr_db=snr_db,
            encode_seconds=float(encode_seconds),
            encoded_sections=int(info.get("encoded_sections", 0)),
            skipped_sections=int(info.get("skip_sections", 0)),
            original_sample_rate=meta["original_sample_rate"],
            original_channels=meta["original_channels"],
            resampled=meta["resampled"],
            raw_info=info,
        )

    def extract_file(
        self,
        input_path: str | os.PathLike[str],
        *,
        show_progress: bool = False,
    ) -> ExtractionResult:
        """只对待检测 WAV 做盲提取，返回 WavMark 检测/恢复结果。

        方法签名没有原音频、原始位串或预期编号，从接口上隔离“盲提取”。
        文本版权 ID 由提取出的 16 bit 负载按本项目约定反解得到。
        """

        source = Path(input_path)
        signal, _ = _read_as_wavmark_signal(source)
        if signal.shape[0] < WAVMARK_MIN_SAMPLES:
            raise ValueError(self._too_short_message(int(signal.shape[0]), "检测"))
        self.load()
        started = time.perf_counter()
        try:
            decoded, raw_info = self._wavmark.decode_watermark(
                self._model,
                signal,
                decode_batch_size=self.decode_batch_size,
                show_progress=show_progress,
            )
        except Exception as exc:
            raise WavMarkError(f"WavMark 官方 decode_watermark 执行失败：{exc}") from exc
        elapsed_seconds = time.perf_counter() - started
        info = raw_info if isinstance(raw_info, dict) else {}
        matched_results = list(info.get("results", []))
        positions = tuple(int(item["start_position"]) for item in matched_results)
        plain_info = _plain_info(info)
        if decoded is None:
            return ExtractionResult(
                input_path=source,
                status="not_detected",
                detected=False,
                copyright_id=None,
                payload=None,
                matched_windows=0,
                match_positions_samples=(),
                match_positions_seconds=(),
                elapsed_seconds=float(elapsed_seconds),
                raw_info=plain_info,
            )

        bits = tuple(int(bit) for bit in np.asarray(decoded).reshape(-1))
        if len(bits) != PAYLOAD_BITS:
            raise WavMarkError(
                f"WavMark 返回的负载长度异常：期望 {PAYLOAD_BITS} bit，实际 {len(bits)} bit"
            )
        try:
            copyright_id = decode_copyright_id(bits)
        except (ValueError, InvalidCopyrightPayload):
            return ExtractionResult(
                input_path=source,
                status="invalid_code",
                detected=True,
                copyright_id=None,
                payload=bits,
                matched_windows=len(matched_results),
                match_positions_samples=positions,
                match_positions_seconds=tuple(position / WAVMARK_SAMPLE_RATE for position in positions),
                elapsed_seconds=float(elapsed_seconds),
                raw_info=plain_info,
            )
        return ExtractionResult(
            input_path=source,
            status="extracted",
            detected=True,
            copyright_id=copyright_id,
            payload=bits,
            matched_windows=len(matched_results),
            match_positions_samples=positions,
            match_positions_seconds=tuple(position / WAVMARK_SAMPLE_RATE for position in positions),
            elapsed_seconds=float(elapsed_seconds),
            raw_info=plain_info,
        )
