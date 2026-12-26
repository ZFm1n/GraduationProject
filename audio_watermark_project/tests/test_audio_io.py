"""WAV 基础读写、参数校验和播放封装测试。"""

from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf

from src.audio import audio_io
from src.audio.audio_io import (
    AudioPlaybackError,
    AudioReadError,
    get_wav_info,
    play_wav,
    read_wav,
    write_wav,
)


def test_write_then_read_mono_roundtrip(tmp_path, mono_tone):
    samples, sample_rate = mono_tone
    output = tmp_path / "roundtrip.wav"

    returned = write_wav(output, samples, sample_rate)
    loaded, read_rate = read_wav(output)

    assert returned == output
    assert read_rate == sample_rate
    assert loaded.dtype == np.float32
    assert loaded.shape == samples.shape
    # PCM_16 的理论最大量化误差约为 1/65536≈1.53e-5，留出一点余量。
    np.testing.assert_allclose(loaded, samples, rtol=0.0, atol=4.0e-5)


def test_get_wav_info_reports_header_metadata(tmp_path, mono_tone):
    samples, sample_rate = mono_tone
    output = tmp_path / "metadata.wav"
    write_wav(output, samples, sample_rate)

    info = get_wav_info(output)

    assert info.path == output.resolve()
    assert info.sample_rate == sample_rate
    assert info.channels == 1
    assert info.frames == samples.shape[0]
    assert info.duration_seconds == pytest.approx(0.20, abs=1.0e-9)
    assert info.subtype == "PCM_16"
    assert info.format == "WAV"


def test_stereo_pcm24_roundtrip_and_optional_1d_read(tmp_path):
    sample_rate = 22_050
    t = np.arange(2205, dtype=np.float64) / sample_rate
    left = 0.30 * np.sin(2.0 * np.pi * 220.0 * t)
    right = -0.20 * np.sin(2.0 * np.pi * 330.0 * t)
    stereo = np.column_stack([left, right]).astype(np.float32)
    output = tmp_path / "stereo_24bit.wav"

    write_wav(output, stereo, sample_rate, subtype="PCM_24")
    loaded_2d, _ = read_wav(output)
    loaded_1d_spec, _ = read_wav(tmp_path / "stereo_24bit.wav", always_2d=False)

    assert loaded_2d.shape == (2205, 2) and loaded_2d.dtype == np.float32
    # 24 位整数的量化步长很小，读回值应与 float32 原值只差量化误差。
    np.testing.assert_allclose(loaded_2d, stereo, rtol=0.0, atol=2.0e-7)
    assert loaded_1d_spec.shape == (2205, 2)
    assert get_wav_info(output).subtype == "PCM_24"


def test_single_channel_can_be_returned_as_1d(tmp_path, mono_tone):
    samples, sample_rate = mono_tone
    output = tmp_path / "mono.wav"
    write_wav(output, samples, sample_rate)

    loaded_1d, read_rate = read_wav(output, always_2d=False)

    assert read_rate == sample_rate
    assert loaded_1d.ndim == 1
    assert loaded_1d.shape == (samples.shape[0],)


def test_write_creates_parent_directories_and_replaces_existing(tmp_path):
    output = tmp_path / "nested" / "dir" / "replace.wav"
    first = np.full((100, 1), 0.1, dtype=np.float32)
    second = np.full((160, 1), -0.2, dtype=np.float32)

    write_wav(output, first, 8000)
    write_wav(output, second, 8000)
    loaded, _ = read_wav(output)

    assert output.is_file()
    assert loaded.shape == (160, 1)
    np.testing.assert_allclose(loaded, second, rtol=0.0, atol=4.0e-5)
    assert list(output.parent.glob("*.tmp.wav")) == []


def test_read_missing_or_non_wav_path_is_rejected(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_wav(tmp_path / "missing.wav")
    with pytest.raises(ValueError, match="仅支持"):
        read_wav(tmp_path / "song.mp3")
    with pytest.raises(ValueError, match="仅支持"):
        write_wav(tmp_path / "song.flac", np.zeros((10, 1), dtype=np.float32), 8000)


def test_corrupt_or_disguised_file_raises_audio_read_error(tmp_path):
    corrupt = tmp_path / "corrupt.wav"
    corrupt.write_bytes(b"this is not a wav file")
    with pytest.raises(AudioReadError, match="无法解析"):
        read_wav(corrupt)

    # 扩展名是 .wav，但实际内容写成 FLAC，应被文件头检查拒绝。
    disguised = tmp_path / "actually_flac.wav"
    sf.write(str(disguised), np.zeros(100, dtype=np.float32), 8000, format="FLAC")
    with pytest.raises(AudioReadError, match="不是 WAV"):
        read_wav(disguised)


@pytest.mark.parametrize(
    ("samples", "sample_rate", "exception", "message"),
    [
        (np.array([0.0, 1.2], dtype=np.float32), 8000, ValueError, "峰值"),
        (np.array([0.0, np.nan], dtype=np.float32), 8000, ValueError, "NaN"),
        (np.array([0, 100], dtype=np.int16), 8000, TypeError, "浮点数组"),
        (np.zeros((10, 1), dtype=np.float32), 0, ValueError, "大于 0"),
        (np.zeros((0, 1), dtype=np.float32), 8000, ValueError, "不能为空"),
        (np.zeros((10, 1), dtype=np.float32), 8000, ValueError, "PCM_99"),
    ],
)
def test_invalid_write_inputs_fail_before_creating_file(
    tmp_path, samples, sample_rate, exception, message
):
    output = tmp_path / "should_not_exist.wav"
    subtype = "PCM_99" if message == "PCM_99" else "PCM_16"
    with pytest.raises(exception, match=message):
        write_wav(output, samples, sample_rate, subtype=subtype)
    assert not output.exists()


def test_play_wav_delegates_to_sounddevice_and_waits(tmp_path, mono_tone, monkeypatch):
    samples, sample_rate = mono_tone
    output = tmp_path / "play.wav"
    write_wav(output, samples, sample_rate)
    calls = {}

    def fake_play(data, samplerate, device):
        calls["data"] = data.copy()
        calls["samplerate"] = samplerate
        calls["device"] = device

    def fake_wait():
        calls["waited"] = True

    monkeypatch.setattr(audio_io.sd, "play", fake_play)
    monkeypatch.setattr(audio_io.sd, "wait", fake_wait)

    duration = play_wav(output)

    assert calls["waited"] is True
    assert calls["samplerate"] == sample_rate
    assert calls["device"] is None
    assert calls["data"].shape == samples.shape
    assert calls["data"].dtype == np.float32
    assert duration == pytest.approx(samples.shape[0] / sample_rate)


def test_play_wav_nonblocking_does_not_call_wait(tmp_path, mono_tone, monkeypatch):
    samples, sample_rate = mono_tone
    output = tmp_path / "nonblocking.wav"
    write_wav(output, samples, sample_rate)
    played = []
    monkeypatch.setattr(audio_io.sd, "play", lambda data, samplerate, device: played.append(device))

    def unexpected_wait():
        raise AssertionError("非阻塞播放不应调用 wait()")

    monkeypatch.setattr(audio_io.sd, "wait", unexpected_wait)
    duration = play_wav(output, blocking=False, device=3)

    assert played == [3]
    assert duration == pytest.approx(0.20)


def test_play_wav_wraps_device_failure(tmp_path, mono_tone, monkeypatch):
    samples, sample_rate = mono_tone
    output = tmp_path / "device_failure.wav"
    write_wav(output, samples, sample_rate)

    def broken_play(*args, **kwargs):
        raise RuntimeError("模拟输出设备不可用")

    monkeypatch.setattr(audio_io.sd, "play", broken_play)
    with pytest.raises(AudioPlaybackError, match="播放 WAV 失败"):
        play_wav(output)
