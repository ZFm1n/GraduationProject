"""FFmpeg / FFprobe 的统一调用封装。

这一层只解决三个基础问题：
1. 在项目私有目录、环境变量和系统 PATH 中找到可执行文件；
2. 用参数列表调用子进程，避免手工拼接命令造成路径或引号错误；
3. 把失败原因（退出码、stderr）包装成可读异常，便于界面显示和测试。

本阶段不实现视频攻击、合成或水印相关业务。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Sequence

from config import (
    DEFAULT_FFMPEG_TIMEOUT_SECONDS,
    DEFAULT_FFPROBE_TIMEOUT_SECONDS,
    FFMPEG_BINARY,
    FFMPEG_ENV_VAR,
    FFPROBE_BINARY,
    FFPROBE_ENV_VAR,
)


class FFmpegError(RuntimeError):
    """FFmpeg 工具链异常基类。"""


class FFmpegNotFoundError(FFmpegError, FileNotFoundError):
    """找不到 ffmpeg.exe 或 ffprobe.exe 时抛出。"""


class FFmpegCommandError(FFmpegError):
    """工具已启动，但返回非零退出码或执行超时时抛出。"""

    def __init__(
        self,
        message: str,
        *,
        command: Sequence[str],
        returncode: int | None,
        stdout: str = "",
        stderr: str = "",
    ) -> None:
        super().__init__(message)
        self.command = list(command)
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _tail(text: str, max_lines: int = 8) -> str:
    """只保留错误输出最后若干行，防止界面被很长的日志淹没。"""

    lines = [line for line in text.strip().splitlines() if line.strip()]
    return "\n".join(lines[-max_lines:]) if lines else "（无错误输出）"


def get_tool_path(tool_name: str) -> Path:
    """按“环境变量 → 项目私有目录 → 系统 PATH”的顺序查找 ffmpeg/ffprobe。

    可用 FFMPEG_BINARY 或 FFPROBE_BINARY 显式指定可执行文件。显式路径无效时
    直接报错，而不是悄悄退回项目副本，以免使用者误以为正在使用指定版本。
    """

    if tool_name == "ffmpeg":
        env_var, local_binary = FFMPEG_ENV_VAR, FFMPEG_BINARY
    elif tool_name == "ffprobe":
        env_var, local_binary = FFPROBE_ENV_VAR, FFPROBE_BINARY
    else:
        raise ValueError(f"仅支持查找 ffmpeg 或 ffprobe，收到：{tool_name!r}")

    override = os.environ.get(env_var)
    if override:
        override_path = Path(override).expanduser()
        if not override_path.is_file():
            raise FFmpegNotFoundError(
                f"环境变量 {env_var} 指向的文件不存在：{override_path}"
            )
        return override_path.resolve()

    if local_binary.is_file():
        return local_binary

    from_path = shutil.which(tool_name)
    if from_path:
        return Path(from_path)

    raise FFmpegNotFoundError(
        f"未找到 {tool_name}。请在项目根目录运行：\n"
        "  powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\\install_ffmpeg.ps1\n"
        f"也可以把环境变量 {env_var} 设置为可执行文件的完整路径。"
    )


def _no_window_kwargs() -> dict[str, Any]:
    """Windows 下避免从 GUI 调用时弹出黑色控制台窗口。"""

    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def _run_process(
    command: Sequence[str],
    *,
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    """统一的子进程执行入口，文本模式并容忍日志中的少量非 UTF-8 字节。"""

    try:
        return subprocess.run(
            list(command),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            **_no_window_kwargs(),
        )
    except subprocess.TimeoutExpired as exc:
        raise FFmpegCommandError(
            f"命令执行超时（{timeout} 秒）：{command[0]}",
            command=command,
            returncode=None,
        ) from exc
    except OSError as exc:
        raise FFmpegError(f"无法启动进程 {command[0]}：{exc}") from exc


def run_ffmpeg(
    arguments: Sequence[str | os.PathLike[str]],
    *,
    overwrite: bool = True,
    timeout: int = DEFAULT_FFMPEG_TIMEOUT_SECONDS,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """执行 FFmpeg，返回 CompletedProcess。

    参数:
        arguments: 传给 ffmpeg 的参数列表，例如 ``["-i", "in.wav", "out.wav"]``。
        overwrite: True 时传 ``-y`` 覆盖输出文件；False 时传 ``-n`` 禁止覆盖。
        timeout: 超时秒数。
        check: True 时非零退出码会抛出 FFmpegCommandError；False 时返回原始结果。

    安全约定：不接受整段 shell 字符串，始终以参数列表启动子进程，因此路径中的
    空格、中文或引号不会被 shell 重新解释。调用方不要用该函数执行不可信命令。
    """

    if isinstance(arguments, (str, bytes)):
        raise TypeError("arguments 必须是参数列表，不能是整段命令字符串")
    if not arguments:
        raise ValueError("arguments 不能为空")
    if timeout <= 0:
        raise ValueError("timeout 必须大于 0")

    executable = get_tool_path("ffmpeg")
    command = [str(executable), "-hide_banner", "-nostdin", "-y" if overwrite else "-n"]
    command.extend(os.fspath(item) for item in arguments)
    result = _run_process(command, timeout=timeout)

    if check and result.returncode != 0:
        raise FFmpegCommandError(
            f"FFmpeg 执行失败（退出码 {result.returncode}）：\n{_tail(result.stderr)}",
            command=command,
            returncode=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
        )
    return result


def get_tool_version(tool_name: str = "ffmpeg") -> str:
    """返回 ffmpeg/ffprobe ``-version`` 输出的第一行。"""

    executable = get_tool_path(tool_name)
    result = _run_process([str(executable), "-version"], timeout=DEFAULT_FFPROBE_TIMEOUT_SECONDS)
    if result.returncode != 0:
        raise FFmpegCommandError(
            f"{tool_name} 无法报告版本（退出码 {result.returncode}）：\n{_tail(result.stderr)}",
            command=[str(executable), "-version"],
            returncode=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
        )
    first_line = result.stdout.strip().splitlines()
    if not first_line:
        raise FFmpegError(f"{tool_name} -version 没有返回版本信息")
    return first_line[0].strip()


def probe_media(
    media_path: str | os.PathLike[str],
    *,
    timeout: int = DEFAULT_FFPROBE_TIMEOUT_SECONDS,
    video_frame_sample: bool = False,
) -> dict[str, Any]:
    """读取媒体信息，或采样首段视频帧的附加元数据。"""

    path = Path(media_path)
    if not path.is_file():
        raise FileNotFoundError(f"待检测的媒体文件不存在：{path}")

    executable = get_tool_path("ffprobe")
    command = [
        str(executable),
        "-v",
        "error",
        "-print_format",
        "json",
    ]
    if video_frame_sample:
        command.extend(["-select_streams", "V:0", "-read_intervals", "%+#12",
                        "-show_frames", "-show_entries", "frame=side_data_list"])
    else:
        command.extend(["-show_format", "-show_streams"])
    command.append(str(path))
    result = _run_process(command, timeout=timeout)
    if result.returncode != 0:
        raise FFmpegCommandError(
            f"FFprobe 无法解析媒体文件（退出码 {result.returncode}）：\n{_tail(result.stderr)}",
            command=command,
            returncode=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
        )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise FFmpegError(f"FFprobe 输出不是合法 JSON：{exc}") from exc
    if not isinstance(payload, dict):
        raise FFmpegError("FFprobe 输出格式异常：顶层应为 JSON 对象")
    return payload


def extract_audio(
    input_path: str | os.PathLike[str],
    output_path: str | os.PathLike[str],
    *,
    sample_rate: int | None = None,
    channels: int | None = None,
    overwrite: bool = True,
    timeout: int = DEFAULT_FFMPEG_TIMEOUT_SECONDS,
) -> Path:
    """从音频或视频中取出首条音轨，输出为 PCM 16 位 WAV。

    这是阶段 1 的 FFmpeg 基础能力：后续视频处理模块可以在此基础上实现
    音轨提取、合成和攻击模拟。sample_rate 与 channels 为 None 时保持原值。
    """

    source = Path(input_path)
    target = Path(output_path)
    if not source.is_file():
        raise FileNotFoundError(f"输入媒体文件不存在：{source}")
    if target.suffix.lower() != ".wav":
        raise ValueError(f"输出文件必须使用 .wav 扩展名：{target.name!r}")
    if sample_rate is not None and (
        isinstance(sample_rate, bool) or not isinstance(sample_rate, int) or sample_rate <= 0
    ):
        raise ValueError("sample_rate 必须是正整数或 None")
    if channels is not None and (
        isinstance(channels, bool) or not isinstance(channels, int) or channels <= 0
    ):
        raise ValueError("channels 必须是正整数或 None")
    if source.resolve() == target.resolve():
        raise ValueError("输入和输出不能是同一个文件")

    target.parent.mkdir(parents=True, exist_ok=True)
    arguments: list[str | os.PathLike[str]] = [
        "-i",
        source,
        "-vn",
        "-map",
        "0:a:0",
        "-c:a",
        "pcm_s16le",
    ]
    if sample_rate is not None:
        arguments.extend(["-ar", str(sample_rate)])
    if channels is not None:
        arguments.extend(["-ac", str(channels)])
    arguments.append(target)

    run_ffmpeg(arguments, overwrite=overwrite, timeout=timeout)
    if not target.is_file():
        raise FFmpegError(f"FFmpeg 报告成功，但未生成输出文件：{target}")
    return target

