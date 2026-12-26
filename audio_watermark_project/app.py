"""阶段 1 基础验证页面：检查环境、读取并试听 WAV。

阶段 2 的 WavMark 第三方 Baseline 已通过 Python 模块和实验脚本验证，
但本最小页面尚未接入水印操作。这里保留阶段 1 的只读诊断/试听功能，
避免界面让人误以为水印或自主算法已经集成到页面。
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import ensure_project_directories  # noqa: E402
from src.audio import AudioError, get_wav_info, read_wav  # noqa: E402
from src.video import FFmpegError, get_tool_path, get_tool_version  # noqa: E402

st.set_page_config(page_title="音频水印原型 · 阶段 1", page_icon="🎧", layout="centered")


def _show_environment() -> None:
    """在侧边栏显示真实的 Python 与 FFmpeg 检查结果。"""

    with st.sidebar:
        st.header("运行环境")
        st.write(f"Python：{sys.version.split()[0]}")
        st.write(f"NumPy：{np.__version__}")
        try:
            st.write(f"FFmpeg：{get_tool_version('ffmpeg')}")
            st.write(f"FFprobe：{get_tool_version('ffprobe')}")
            st.caption(f"工具目录：{get_tool_path('ffmpeg').parent}")
            st.success("FFmpeg 已就绪")
        except (FFmpegError, OSError) as exc:
            st.error(f"FFmpeg 尚未就绪：{exc}")


def _describe_audio(audio_bytes: bytes) -> None:
    """把上传内容写到临时 WAV，再交给项目自己的读取模块校验。"""

    with tempfile.TemporaryDirectory(prefix="audio_watermark_stage1_") as temp_dir:
        wav_path = Path(temp_dir) / "upload.wav"
        wav_path.write_bytes(audio_bytes)
        try:
            info = get_wav_info(wav_path)
            samples, sample_rate = read_wav(wav_path)
        except (AudioError, OSError, ValueError) as exc:
            st.error(f"读取失败：{exc}")
            return

    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64)))) if samples.size else 0.0
    rms_dbfs = 20.0 * np.log10(rms) if rms > 0 else float("-inf")
    st.success("WAV 读取成功，可以在下方试听。")
    first, second, third = st.columns(3)
    first.metric("采样率", f"{sample_rate:,} Hz")
    second.metric("声道数", str(info.channels))
    third.metric("时长", f"{info.duration_seconds:.3f} s")
    st.write(
        f"编码：`{info.subtype}`　帧数：{info.frames:,}　"
        f"峰值：{peak:.4f}　RMS：{rms_dbfs:.2f} dBFS"
    )
    # st.audio 把 WAV 字节交给浏览器播放，不依赖本机声卡能否被 Python 直接打开。
    st.audio(audio_bytes, format="audio/wav")


def main() -> None:
    ensure_project_directories()
    st.title("音频水印原型")
    st.caption("阶段 1 基础验证页 · WavMark Baseline 已提供脚本，尚未接入本页面")
    st.info(
        "本页面仅验证 WAV 读取、播放和 FFmpeg 调用；WavMark 0.0.3 第三方 Baseline 已通过 Python API "
        "与实验脚本运行，但尚未接入本页面；自主跨帧同步、纠错等算法尚未实现。"
    )
    _show_environment()

    st.subheader("上传并试听 WAV")
    st.write("请选择 PCM/FLOAT 编码的 .wav 或 .wave 文件，上传后先由后端读取校验，再在浏览器中播放。")
    uploaded = st.file_uploader("选择 WAV 文件", type=["wav", "wave"])
    if uploaded is not None:
        _describe_audio(uploaded.getvalue())

    st.divider()
    st.subheader("本阶段已提供的基础能力")
    st.markdown(
        """
- **WAV 读取**：返回 float32 采样数组与采样率，并区分单/多声道形状。
- **WAV 写入**：支持 PCM_16、PCM_24、PCM_32、FLOAT、DOUBLE，先写临时文件再替换目标文件。
- **音频播放**：`sounddevice` 调用 Windows 输出设备；页面内也可用浏览器试听。
- **FFmpeg 调用**：自动定位项目私有程序，支持版本查询、媒体探测和音轨提取为 WAV。
        """
    )


if __name__ == "__main__":
    main()
