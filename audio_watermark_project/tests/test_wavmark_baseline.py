"""第三方 WavMark Baseline 集成测试。

包含真实官方模型加载、真实嵌入和真正不提供原音频/预期负载的盲提取；
不是 mock，也不实现或替代 WavMark 算法。
"""

from __future__ import annotations

import hashlib

import numpy as np
import pytest

from config import PROJECT_ROOT
from src.audio import get_wav_info, read_wav, write_wav
from src.watermark import WavMarkBaseline, encode_copyright_id
from src.watermark.wavmark_baseline import WAVMARK_MODEL_SHA256, WAVMARK_SAMPLE_RATE

EXAMPLE_WAV = PROJECT_ROOT / "tests" / "assets" / "wavmark_example.wav"
EXPECTED_EXAMPLE_SHA256 = "4135e6329b4e83938a8f1aec4e18607ce9c198a582c59af771fd5531dacf01f3"


def _make_test_wav(path, *, frames=19_200, sample_rate=16_000, subtype="PCM_16"):
    """生成 1.2 秒多频衰减音，作为不涉及第三方版权的合成测试音频。"""

    t = np.arange(frames, dtype=np.float64) / sample_rate
    envelope = np.exp(-0.35 * t)
    tone = envelope * (
        0.18 * np.sin(2.0 * np.pi * 220.0 * t)
        + 0.10 * np.sin(2.0 * np.pi * 440.0 * t)
        + 0.05 * np.sin(2.0 * np.pi * 880.0 * t)
    )
    write_wav(path, tone.astype(np.float32), sample_rate, subtype=subtype)
    return path


def test_bundled_wavmark_example_matches_pinned_official_fixture():
    assert EXAMPLE_WAV.is_file()
    assert hashlib.sha256(EXAMPLE_WAV.read_bytes()).hexdigest() == EXPECTED_EXAMPLE_SHA256
    info = get_wav_info(EXAMPLE_WAV)
    assert (info.sample_rate, info.channels, info.frames, info.subtype) == (
        16_000,
        1,
        128_320,
        "PCM_16",
    )


def test_invalid_id_and_short_audio_fail_before_loading_model(tmp_path):
    baseline = WavMarkBaseline()
    with pytest.raises(ValueError, match="MUSIC000~MUSIC999"):
        baseline.embed_file(tmp_path / "not_used.wav", tmp_path / "out.wav", "NOT_AN_ID")
    assert baseline.is_loaded is False

    short = _make_test_wav(tmp_path / "short.wav", frames=16_000)
    with pytest.raises(ValueError, match="17600"):
        baseline.embed_file(short, tmp_path / "never.wav", "MUSIC001")
    assert baseline.is_loaded is False
    assert not (tmp_path / "never.wav").exists()

    with pytest.raises(ValueError, match="17600"):
        baseline.extract_file(short)
    assert baseline.is_loaded is False


@pytest.fixture(scope="module")
def loaded_official_baseline():
    baseline = WavMarkBaseline()
    baseline.load()
    assert baseline.is_loaded
    assert baseline.model_path is not None
    assert hashlib.sha256(baseline.model_path.read_bytes()).hexdigest() == WAVMARK_MODEL_SHA256
    return baseline


def test_real_wavmark_embed_and_blind_extract_music001(tmp_path, loaded_official_baseline):
    baseline = loaded_official_baseline
    original = _make_test_wav(tmp_path / "music_original.wav")

    # 先证明原始未加水印音频不会被当成有水印（真实模型阴性对照）。
    negative = baseline.extract_file(original)
    assert negative.status == "not_detected"
    assert negative.detected is False
    assert negative.copyright_id is None
    assert negative.payload is None
    assert negative.matched_windows == 0

    watermarked = tmp_path / "music_watermarked.wav"
    embedded = baseline.embed_file(original, watermarked, "MUSIC001")
    assert embedded.copyright_id == "MUSIC001"
    assert embedded.payload == tuple(int(bit) for bit in encode_copyright_id("MUSIC001"))
    assert embedded.encoded_sections >= 1
    assert embedded.wavmark_sample_rate == WAVMARK_SAMPLE_RATE
    assert embedded.encode_seconds > 0
    assert np.isfinite(embedded.snr_db)

    info = get_wav_info(watermarked)
    assert (info.sample_rate, info.channels, info.frames, info.subtype) == (
        16_000,
        1,
        19_200,
        "PCM_16",
    )
    original_samples, _ = read_wav(original)
    watermarked_samples, _ = read_wav(watermarked)
    assert original_samples.shape == watermarked_samples.shape
    assert np.isfinite(watermarked_samples).all()
    assert not np.array_equal(original_samples, watermarked_samples)

    # 盲提取接口只接收待检测 WAV 路径，不传入原音频、预期负载或版权 ID。
    extracted = baseline.extract_file(watermarked)
    assert extracted.status == "extracted"
    assert extracted.detected is True
    assert extracted.copyright_id == "MUSIC001"
    assert extracted.payload == embedded.payload
    assert extracted.matched_windows >= 1
    assert len(extracted.match_positions_samples) == extracted.matched_windows
    assert extracted.elapsed_seconds > 0

    # 重复提取应再次成功；官方模型为确定性 eval 推理。
    repeated = baseline.extract_file(watermarked)
    assert repeated.copyright_id == "MUSIC001"
    assert repeated.payload == embedded.payload
