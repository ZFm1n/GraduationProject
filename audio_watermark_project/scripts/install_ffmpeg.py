"""把固定版本、经过校验的 FFmpeg/FFprobe 安装到项目私有目录。

来源与原因
----------
ffmpeg-binaries 1.1.0 的 Windows 轮子内置 Gyan.dev 的 64 位静态
FFmpeg 6.0 essentials 构建（ffmpeg.exe、ffprobe.exe、ffplay.exe）。
PyPI 在本开发机上的下载速度明显快于 GitHub Release，因此用它作为
可重复安装来源。这里只复制本项目需要的 ffmpeg.exe 与 ffprobe.exe，
不把整个 Python 包作为运行依赖安装。

安全性
------
1. wheel 版本、文件名和 SHA-256 全部固定；校验不通过绝不打开/解压；
2. 只解压白名单中的两个 exe 与许可/说明文本，不执行包内任意代码；
3. 新文件先放临时目录，检查版本成功后再替换 .tools/ffmpeg/bin。

该脚本不是水印算法的一部分，仅在需要重装本地 FFmpeg 时运行。
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TOOLS_ROOT = PROJECT_ROOT / ".tools"
FFMPEG_ROOT = TOOLS_ROOT / "ffmpeg"
BIN_DIR = FFMPEG_ROOT / "bin"
DOWNLOAD_DIR = TOOLS_ROOT / "downloads" / "fast"

PACKAGE = "ffmpeg-binaries"
PACKAGE_VERSION = "1.1.0"
WHEEL_FILENAME = "ffmpeg_binaries-1.1.0-py3-none-win_amd64.whl"
EXPECTED_SHA256 = "8d5fbaf2d28fcc72e8d2c22628977cf8863641592c9ec15358290490f9195b9e"
EXPECTED_FFMPEG_PREFIX = "ffmpeg version 6.0-essentials_build-www.gyan.dev"
EXPECTED_FFPROBE_PREFIX = "ffprobe version 6.0-essentials_build-www.gyan.dev"

# wheel 内的路径 -> (.tools/ffmpeg 下的目标路径, 是否可执行)
EXTRACT_MAP = {
    "ffmpeg/binaries/bin/ffmpeg.exe": ("bin/ffmpeg.exe", True),
    "ffmpeg/binaries/bin/ffprobe.exe": ("bin/ffprobe.exe", True),
    "ffmpeg/binaries/README.txt": ("README-ffmpeg.txt", False),
    "ffmpeg_binaries-1.1.0.dist-info/licenses/LICENSE": ("LICENSE-ffmpeg-binaries.txt", False),
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _version_line(executable: Path) -> str:
    result = subprocess.run(
        [str(executable), "-version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        raise RuntimeError(f"{executable.name} -version 执行失败：{result.stderr.strip()}")
    return result.stdout.splitlines()[0].strip()


def _already_installed() -> bool:
    ffmpeg_exe = BIN_DIR / "ffmpeg.exe"
    ffprobe_exe = BIN_DIR / "ffprobe.exe"
    if not (ffmpeg_exe.is_file() and ffprobe_exe.is_file()):
        return False
    try:
        return _version_line(ffmpeg_exe).startswith(
            EXPECTED_FFMPEG_PREFIX
        ) and _version_line(ffprobe_exe).startswith(EXPECTED_FFPROBE_PREFIX)
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return False


def _download_wheel(wheel_path: Path) -> None:
    if wheel_path.is_file() and _sha256(wheel_path) == EXPECTED_SHA256:
        print(f"[cache] 已找到校验通过的安装包：{wheel_path}")
        return
    if wheel_path.exists():
        wheel_path.unlink()
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[download] 从 PyPI 下载 {PACKAGE}=={PACKAGE_VERSION}（仅用于提取本地工具）")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "download",
            "--only-binary=:all:",
            "--no-deps",
            "--disable-pip-version-check",
            "--dest",
            str(DOWNLOAD_DIR),
            f"{PACKAGE}=={PACKAGE_VERSION}",
        ],
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"pip download 失败，退出码 {result.returncode}")
    if not wheel_path.is_file():
        raise RuntimeError(f"下载完成但未找到预期文件：{wheel_path}")


def _extract_verified(wheel_path: Path) -> None:
    # 轮子内容在使用前已通过 SHA-256 校验。
    with tempfile.TemporaryDirectory(prefix="ffmpeg-install-", dir=str(TOOLS_ROOT)) as temp_name:
        staging = Path(temp_name)
        with zipfile.ZipFile(wheel_path) as archive:
            members = {item.filename: item for item in archive.infolist()}
            for source_name, (relative_target, _) in EXTRACT_MAP.items():
                if source_name not in members:
                    raise RuntimeError(f"安装包缺少预期文件：{source_name}")
                target = staging / relative_target
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(members[source_name]) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)

        staged_ffmpeg = staging / "bin" / "ffmpeg.exe"
        staged_ffprobe = staging / "bin" / "ffprobe.exe"
        ffmpeg_line = _version_line(staged_ffmpeg)
        ffprobe_line = _version_line(staged_ffprobe)
        if not ffmpeg_line.startswith(EXPECTED_FFMPEG_PREFIX):
            raise RuntimeError(f"ffmpeg 版本不符合预期：{ffmpeg_line}")
        if not ffprobe_line.startswith(EXPECTED_FFPROBE_PREFIX):
            raise RuntimeError(f"ffprobe 版本不符合预期：{ffprobe_line}")

        FFMPEG_ROOT.mkdir(parents=True, exist_ok=True)
        BIN_DIR.mkdir(parents=True, exist_ok=True)
        for source_name, (relative_target, _) in EXTRACT_MAP.items():
            source = staging / relative_target
            target = FFMPEG_ROOT / relative_target
            target.parent.mkdir(parents=True, exist_ok=True)
            # 同卷替换；Windows 上目标不存在时 os.replace 也能工作。
            source.replace(target)

    print(f"[version] {ffmpeg_line}")
    print(f"[version] {ffprobe_line}")


def main() -> int:
    parser = argparse.ArgumentParser(description="安装项目私有 FFmpeg 6.0 / FFprobe 6.0")
    parser.add_argument("--force", action="store_true", help="即使版本正确也重新校验安装")
    args = parser.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        if (not args.force) and _already_installed():
            print(f"[skip] FFmpeg 6.0 / FFprobe 6.0 已安装：{BIN_DIR}")
            return 0

        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
        wheel_path = DOWNLOAD_DIR / WHEEL_FILENAME
        _download_wheel(wheel_path)
        actual = _sha256(wheel_path)
        if actual != EXPECTED_SHA256:
            wheel_path.unlink(missing_ok=True)
            raise RuntimeError(
                f"安装包 SHA-256 不匹配：期望 {EXPECTED_SHA256}，实际 {actual}；已删除且未解压"
            )
        print(f"[verify] SHA-256 OK：{actual}")
        _extract_verified(wheel_path)
        print(f"[done] FFmpeg / FFprobe 6.0 已安装到 {BIN_DIR}")
        return 0
    except Exception as exc:
        print(f"[error] 安装失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
