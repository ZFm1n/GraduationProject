"""FFmpeg/FFprobe 的真实子进程集成测试（不模拟二进制）。"""

from __future__ import annotations

import numpy as np
import pytest

from config import FFMPEG_BINARY, FFMPEG_ENV_VAR, FFPROBE_ENV_VAR
from src.audio import get_wav_info, read_wav
from src.video import ffmpeg_utils
from src.video.ffmpeg_utils import (
    FFmpegCommandError,
    FFmpegNotFoundError,
    extract_audio,
    get_tool_path,
    get_tool_version,
    probe_media,
    run_ffmpeg,
)


@pytest.fixture(autouse=True)
def ignore_external_tool_overrides(monkeypatch):
    """测试默认使用项目私有二进制，不受调用者 shell 中临时变量影响。"""

    monkeypatch.delenv(FFMPEG_ENV_VAR, raising=False)
    monkeypatch.delenv(FFPROBE_ENV_VAR, raising=False)


def test_ffmpeg_and_ffprobe_are_found_and_report_versions():
    ffmpeg_path = get_tool_path("ffmpeg")
    ffprobe_path = get_tool_path("ffprobe")
    assert ffmpeg_path.is_file() and ffmpeg_path == FFMPEG_BINARY
    assert ffprobe_path.is_file()
    assert get_tool_version("ffmpeg").lower().startswith(
        "ffmpeg version 6.0-essentials_build-www.gyan.dev"
    )
    assert get_tool_version("ffprobe").lower().startswith(
        "ffprobe version 6.0-essentials_build-www.gyan.dev"
    )


def test_run_ffmpeg_generates_wav_that_probe_and_audio_io_read(tmp_path):
    output = tmp_path / "generated.wav"
    result = run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=660:sample_rate=16000:duration=0.2",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            output,
        ]
    )

    assert result.returncode == 0
    assert result.stdout == "" or isinstance(result.stdout, str)
    assert output.is_file()
    info = get_wav_info(output)
    assert info.sample_rate == 16_000
    assert info.channels == 1
    assert info.subtype == "PCM_16"
    assert info.frames == 3200
    samples, rate = read_wav(output)
    assert rate == 16_000 and samples.shape == (3200, 1)
    assert 0.01 < float(np.max(np.abs(samples))) <= 1.0

    metadata = probe_media(output)
    assert "wav" in metadata["format"]["format_name"]
    streams = metadata["streams"]
    assert len(streams) == 1
    assert streams[0]["codec_type"] == "audio"
    assert streams[0]["codec_name"] == "pcm_s16le"
    assert int(streams[0]["sample_rate"]) == 16_000
    assert int(streams[0]["channels"]) == 1
    assert float(metadata["format"]["duration"]) == pytest.approx(0.2, abs=0.01)


def test_extract_audio_resamples_stereo_to_mono_wav(tmp_path):
    source = tmp_path / "source_stereo_44k.wav"
    target = tmp_path / "converted_16k_mono.wav"
    run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100:duration=0.25",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            source,
        ]
    )

    returned = extract_audio(source, target, sample_rate=16_000, channels=1)

    assert returned == target and target.is_file()
    info = get_wav_info(target)
    assert (info.sample_rate, info.channels, info.subtype) == (16_000, 1, "PCM_16")
    samples, rate = read_wav(target)
    assert rate == 16_000
    assert samples.shape == (4000, 1)
    assert float(np.max(np.abs(samples))) > 0.01
    audio_stream = next(s for s in probe_media(target)["streams"] if s["codec_type"] == "audio")
    assert audio_stream["codec_name"] == "pcm_s16le"
    assert audio_stream["sample_rate"] == "16000"
    assert audio_stream["channels"] == 1


def test_ffmpeg_nonzero_exit_is_reported_with_stderr(tmp_path):
    missing = tmp_path / "does_not_exist.wav"
    with pytest.raises(FFmpegCommandError) as error_info:
        run_ffmpeg(["-i", missing, "-f", "null", "-"])

    error = error_info.value
    assert error.returncode != 0
    assert error.returncode is not None
    assert error.stderr.strip() != ""
    assert "FFmpeg 执行失败" in str(error)
    assert error.command[0] == str(FFMPEG_BINARY)
    assert "-nostdin" in error.command


def test_ffmpeg_check_false_returns_failed_process_without_raising(tmp_path):
    result = run_ffmpeg(
        ["-i", tmp_path / "missing.wav", "-f", "null", "-"],
        check=False,
    )
    assert result.returncode != 0
    assert result.stderr.strip() != ""


def test_probe_missing_file_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError, match="媒体文件不存在"):
        probe_media(tmp_path / "missing.mp4")


def test_tool_path_env_override_and_clear_error(tmp_path, monkeypatch):
    monkeypatch.setenv(FFMPEG_ENV_VAR, str(FFMPEG_BINARY))
    assert get_tool_path("ffmpeg") == FFMPEG_BINARY.resolve()

    monkeypatch.setenv(FFMPEG_ENV_VAR, str(tmp_path / "no_such_ffmpeg.exe"))
    with pytest.raises(FFmpegNotFoundError, match=FFMPEG_ENV_VAR):
        get_tool_path("ffmpeg")
    with pytest.raises(ValueError, match="仅支持"):
        get_tool_path("ffplay")


def test_missing_local_tool_gives_actionable_error(tmp_path, monkeypatch):
    # 将查找位置指向不存在的私有目录和空 PATH，确认错误信息包含安装指引。
    monkeypatch.setattr(ffmpeg_utils, "FFMPEG_BINARY", tmp_path / "missing.exe")
    monkeypatch.setattr(ffmpeg_utils.shutil, "which", lambda name: None)
    with pytest.raises(FFmpegNotFoundError) as error_info:
        get_tool_path("ffmpeg")
    assert "install_ffmpeg.ps1" in str(error_info.value)


def test_run_ffmpeg_rejects_string_command_and_empty_arguments():
    with pytest.raises(TypeError, match="参数列表"):
        run_ffmpeg("ffmpeg -version")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="不能为空"):
        run_ffmpeg([])
