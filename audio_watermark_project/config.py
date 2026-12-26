"""项目集中配置。

本阶段只保存路径、默认音频格式和 FFmpeg 超时等基础参数。
所有路径都由本文件所在目录推导，因此不必把项目写死到某台电脑的绝对路径。
"""

from __future__ import annotations

from pathlib import Path

# 项目根目录：audio_watermark_project/
PROJECT_ROOT = Path(__file__).resolve().parent

# 代码与文档目录
SRC_DIR = PROJECT_ROOT / "src"
DOCS_DIR = PROJECT_ROOT / "docs"
TESTS_DIR = PROJECT_ROOT / "tests"

# 数据和结果目录（运行时生成的文件不提交到 Git）
DATA_DIR = PROJECT_ROOT / "data"
ORIGINALS_DIR = DATA_DIR / "originals"
WATERMARKED_DIR = DATA_DIR / "watermarked"
VIDEOS_DIR = DATA_DIR / "videos"
RESULTS_DIR = PROJECT_ROOT / "results"

# 第三方本地工具目录；FFmpeg 由 scripts/install_ffmpeg.ps1 安装并校验
TOOLS_DIR = PROJECT_ROOT / ".tools"
FFMPEG_DIR = TOOLS_DIR / "ffmpeg"
FFMPEG_BINARY = FFMPEG_DIR / "bin" / "ffmpeg.exe"
FFPROBE_BINARY = FFMPEG_DIR / "bin" / "ffprobe.exe"

# 可通过环境变量覆盖自动查找到的可执行文件路径
FFMPEG_ENV_VAR = "FFMPEG_BINARY"
FFPROBE_ENV_VAR = "FFPROBE_BINARY"

# FFmpeg 是独立子进程：设置超时，避免损坏文件导致调用无限等待
DEFAULT_FFMPEG_TIMEOUT_SECONDS = 120
DEFAULT_FFPROBE_TIMEOUT_SECONDS = 30

# WAV 基础读写默认值
DEFAULT_WAV_SUBTYPE = "PCM_16"
DEFAULT_SAMPLE_RATE = 44_100


def ensure_project_directories() -> None:
    """创建运行所需的可写目录；目录已存在时不做任何修改。"""

    for directory in (
        ORIGINALS_DIR,
        WATERMARKED_DIR,
        VIDEOS_DIR,
        RESULTS_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)

