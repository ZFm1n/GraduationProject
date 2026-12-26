"""WAV 音频的基础读取、写入、信息查询和播放。

设计约定：
1. 读取后的采样值统一为 float32，范围约在 [-1.0, 1.0]；
2. 默认形状为 (帧数, 声道数)，一行代表同一时刻的各个声道；
3. 本模块只负责“音频输入输出”，不包含任何水印算法。

soundfile 负责解析和写入 WAV 文件（底层为 libsndfile），
sounddevice 负责把采样数组送入 Windows 音频输出设备。
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import sounddevice as sd
import soundfile as sf

_WAV_SUFFIXES = {".wav", ".wave"}
_SUPPORTED_SUBTYPES = {"PCM_16", "PCM_24", "PCM_32", "FLOAT", "DOUBLE"}
_WAV_FORMATS = {"WAV", "WAVEX", "RF64"}


class AudioError(Exception):
    """音频基础模块的异常基类。"""


class AudioReadError(AudioError):
    """WAV 文件存在但无法解析时抛出。"""


class AudioWriteError(AudioError):
    """WAV 数据无法写入磁盘时抛出。"""


class AudioPlaybackError(AudioError):
    """系统没有可用输出设备或播放接口失败时抛出。"""


@dataclass(frozen=True)
class WavInfo:
    """WAV 文件头中的基础信息。"""

    path: Path
    sample_rate: int
    channels: int
    frames: int
    duration_seconds: float
    subtype: str
    format: str


def _checked_wav_path(path: str | os.PathLike[str]) -> Path:
    """把路径转成 Path，并检查扩展名和文件是否存在。"""

    wav_path = Path(path)
    if wav_path.suffix.lower() not in _WAV_SUFFIXES:
        raise ValueError(f"仅支持 .wav/.wave 文件，收到：{wav_path.name!r}")
    if not wav_path.is_file():
        raise FileNotFoundError(f"找不到 WAV 文件：{wav_path}")
    return wav_path


def get_wav_info(path: str | os.PathLike[str]) -> WavInfo:
    """只读取文件头，返回采样率、声道数、帧数、时长和编码类型。"""

    wav_path = _checked_wav_path(path)
    try:
        info = sf.info(str(wav_path))
    except (sf.LibsndfileError, RuntimeError) as exc:
        raise AudioReadError(f"无法解析 WAV 文件：{wav_path}\n原因：{exc}") from exc

    if info.format.upper() not in _WAV_FORMATS:
        raise AudioReadError(
            f"文件内容不是 WAV 格式（实际为 {info.format!r}）：{wav_path}"
        )
    if info.samplerate <= 0 or info.channels <= 0:
        raise AudioReadError(f"WAV 文件头包含无效的采样率或声道数：{wav_path}")

    return WavInfo(
        path=wav_path.resolve(),
        sample_rate=int(info.samplerate),
        channels=int(info.channels),
        frames=int(info.frames),
        duration_seconds=float(info.duration),
        subtype=str(info.subtype),
        format=str(info.format),
    )


def read_wav(
    path: str | os.PathLike[str],
    *,
    always_2d: bool = True,
) -> tuple[np.ndarray, int]:
    """读取 WAV 文件并返回 ``(float32 采样数组, 采样率)``。

    参数:
        path: WAV 文件路径。
        always_2d: 为 True（默认）时单声道也返回 (帧数, 1)；
            为 False 时单声道返回一维 (帧数,)。

    异常:
        FileNotFoundError: 文件不存在。
        ValueError: 不是 .wav/.wave 路径。
        AudioReadError: 文件损坏或不是 WAV 内容。
    """

    wav_path = _checked_wav_path(path)
    # 先看文件头，确保扩展名被改成 .wav 的其他格式不会被误当作 WAV。
    info = get_wav_info(wav_path)
    try:
        samples, sample_rate = sf.read(
            str(wav_path),
            dtype="float32",
            always_2d=always_2d,
        )
    except (sf.LibsndfileError, RuntimeError) as exc:
        raise AudioReadError(f"读取 WAV 采样数据失败：{wav_path}\n原因：{exc}") from exc

    # WAV 文件头与实际读取结果应一致；这里作为防御性检查。
    if int(sample_rate) != info.sample_rate:
        raise AudioReadError(
            f"WAV 文件头采样率（{info.sample_rate}）与读取结果（{sample_rate}）不一致"
        )
    return np.asarray(samples, dtype=np.float32), int(sample_rate)


def write_wav(
    path: str | os.PathLike[str],
    samples: Any,
    sample_rate: int,
    *,
    subtype: str = "PCM_16",
) -> Path:
    """把浮点采样数组写入 WAV 文件，返回输出路径。

    参数:
        path: 输出 .wav/.wave 路径；父目录不存在时自动创建。
        samples: 一维 (帧数,) 或二维 (帧数, 声道数) 浮点数组，范围 [-1.0, 1.0]。
        sample_rate: 正整数采样率，例如 44100。
        subtype: WAV 编码子类型，默认 PCM_16；也支持 PCM_24、PCM_32、FLOAT、DOUBLE。

    写入先落到同目录的临时文件，成功后再替换目标文件，避免失败时留下半个 WAV。
    """

    output_path = Path(path)
    if output_path.suffix.lower() not in _WAV_SUFFIXES:
        raise ValueError(f"仅支持 .wav/.wave 文件作为输出，收到：{output_path.name!r}")
    if isinstance(sample_rate, bool) or not isinstance(
        sample_rate, (int, np.integer)
    ):
        raise ValueError(f"sample_rate 必须是正整数，收到：{sample_rate!r}")
    if int(sample_rate) <= 0:
        raise ValueError(f"sample_rate 必须大于 0，收到：{sample_rate}")
    if subtype not in _SUPPORTED_SUBTYPES:
        raise ValueError(
            f"不支持的 WAV 编码 {subtype!r}；可选：{sorted(_SUPPORTED_SUBTYPES)}"
        )

    array = np.asarray(samples)
    if not np.issubdtype(array.dtype, np.floating):
        raise TypeError(
            "samples 必须是浮点数组（推荐 float32），"
            f"收到 dtype={array.dtype}。请先将整数采样归一化到 [-1.0, 1.0]。"
        )
    if array.ndim not in (1, 2):
        raise ValueError(f"samples 只能是一维或二维数组，收到形状：{array.shape}")
    if array.shape[0] == 0 or (array.ndim == 2 and array.shape[1] == 0):
        raise ValueError("samples 不能为空数组")
    if not np.isfinite(array).all():
        raise ValueError("samples 中包含 NaN 或无穷大，无法写入 WAV")
    peak = float(np.max(np.abs(array)))
    if peak > 1.0:
        raise ValueError(f"samples 必须在 [-1.0, 1.0] 内，当前峰值为 {peak:.6f}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    # NamedTemporaryFile 先关闭，让 libsndfile 在 Windows 上能够重新打开它。
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=output_path.parent,
            prefix=f".{output_path.stem}_",
            suffix=".tmp.wav",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
        sf.write(
            str(temp_path),
            array,
            int(sample_rate),
            subtype=subtype,
            format="WAV",
        )
        os.replace(temp_path, output_path)
        temp_path = None
    except (OSError, sf.LibsndfileError, RuntimeError) as exc:
        raise AudioWriteError(f"写入 WAV 文件失败：{output_path}\n原因：{exc}") from exc
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink(missing_ok=True)

    return output_path


def play_wav(
    path: str | os.PathLike[str],
    *,
    blocking: bool = True,
    device: int | str | None = None,
) -> float:
    """把 WAV 文件通过系统默认（或指定）输出设备播放，返回音频时长（秒）。

    ``blocking=True`` 时会等音频播放完才返回；非阻塞模式仅把音频交给
    sounddevice，返回时声音可能仍在播放。实际能否出声取决于 Windows 的
    输出设备和音量设置，因此设备错误会转成中文的 AudioPlaybackError。
    """

    samples, sample_rate = read_wav(path)
    try:
        sd.play(samples, samplerate=sample_rate, device=device)
        if blocking:
            sd.wait()
    except (sd.PortAudioError, ValueError, RuntimeError) as exc:
        raise AudioPlaybackError(
            f"播放 WAV 失败：{path}\n"
            "请检查 Windows 输出设备、系统音量，或通过 device 参数选择 sounddevice 输出设备。\n"
            f"原因：{exc}"
        ) from exc

    return float(samples.shape[0] / sample_rate)
