import numpy as np

from src.audio import write_wav
from src.watermark import stft_spread


def test_magnitude_watermark_round_trip(tmp_path):
    source = tmp_path / "source.wav"
    marked = tmp_path / "marked.wav"
    signal = np.random.default_rng(80).normal(0, 0.08, 16000 * 4)
    write_wav(source, signal, 16000)
    stft_spread.embed_file(source, marked, "MUSIC042")
    assert stft_spread.extract_file(marked).copyright_id == "MUSIC042"
    assert stft_spread.extract_file(source).copyright_id is None


def test_matched_snr_and_dtw(tmp_path):
    from src.audio import read_wav
    from src.watermark.cross_frame import PACKET, SYNC, _checksum
    from src.watermark.copyright_id import encode_copyright_id
    from src.watermark.stft_dtw import aligned_ids

    source = tmp_path / "source.wav"
    marked = tmp_path / "matched.wav"
    raw = np.random.default_rng(22).normal(0, 0.08, 16000 * 4)
    write_wav(source, raw, 16000)
    stft_spread.embed_file(source, marked, "MUSIC042", target_snr_db=27)
    x = read_wav(source, always_2d=False)[0]
    y = read_wav(marked, always_2d=False)[0]
    assert abs(20 * np.log10(np.linalg.norm(x) / np.linalg.norm(x - y)) - 27) < 0.05

    payload = encode_copyright_id("MUSIC042")
    crc = np.unpackbits(np.frombuffer(_checksum(payload).to_bytes(2, "big"), dtype=np.uint8))
    signs = np.r_[SYNC, payload * 2 - 1, crc.astype(int) * 2 - 1]
    positions = 20 + 63 * np.arange(PACKET) + np.resize([0, 2, 4, 2], PACKET)
    scores = np.zeros(2900)
    scores[positions] = signs * 0.32
    assert aligned_ids(scores) == {"MUSIC042"}


def test_ecc_corrects_weak_signs_and_respects_preamble():
    from src.watermark.cross_frame import PACKET, SYNC
    from src.watermark.stft_ecc import CODEBOOK, decode_candidates, encode

    zero_word = next(iter(CODEBOOK))
    assert min((word ^ zero_word).bit_count() for word in CODEBOOK if word != zero_word) >= 12
    packet = np.r_[SYNC, encode("MUSIC042")].astype(float)
    assert len(packet) == PACKET
    assert list(decode_candidates(packet[None])) == [(0, "MUSIC042")]
    packet[[18, 24]] *= -0.1
    assert list(decode_candidates(packet[None])) == [(2, "MUSIC042")]
    packet[[27, 33]] *= -0.1
    assert not list(decode_candidates(packet[None]))
    assert list(decode_candidates(packet[None], max_errors=4)) == [(4, "MUSIC042")]
    packet[0] *= -1
    assert not list(decode_candidates(packet[None], max_errors=4))


def test_ecc_sync_and_symbol_limits_are_independent():
    from src.watermark.cross_frame import SYNC
    from src.watermark.stft_ecc import decode_candidates, encode

    confidence = np.linspace(0.1, 0.4, 32)
    payload = encode("MUSIC814") * confidence
    payload[[3, 13]] *= -1
    packet = np.r_[SYNC, payload]
    packet[0] *= -1
    for sync, weak in [(13, 6), (12, 6), (13, 14)]:
        assert not list(decode_candidates(packet[None], weak_symbols=weak, full_correction_sync=sync))
    assert list(decode_candidates(packet[None], weak_symbols=14,
                                  full_correction_sync=12)) == [(2, "MUSIC814")]
