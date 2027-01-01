"""FFmpeg 调用与后续视频处理模块。"""

from .ffmpeg_utils import (
    FFmpegCommandError,
    FFmpegError,
    FFmpegNotFoundError,
    extract_audio,
    get_tool_path,
    get_tool_version,
    probe_media,
    run_ffmpeg,
)

VIDEO_INPUT_TYPES = ("mp4", "mov", "webm")

__all__ = [
    "FFmpegCommandError",
    "FFmpegError",
    "FFmpegNotFoundError",
    "VIDEO_INPUT_TYPES",
    "extract_audio",
    "get_tool_path",
    "get_tool_version",
    "probe_media",
    "run_ffmpeg",
]

