"""16 kHz mono cross-frame watermark with a public band-limited spreading sequence."""
from dataclasses import dataclass
from pathlib import Path
from binascii import crc_hqx

import numpy as np
from scipy.signal import fftconvolve

from src.audio import read_wav, write_wav
from .copyright_id import encode_copyright_id, decode_copyright_id

RATE = 16000
FRAME = 512
SYNC = np.array([1, 1, 1, 1, 1, -1, -1, 1, 1, -1, 1, -1, 1])
PACKET = len(SYNC) + 16 + 16
STRENGTH = 0.035


def _carrier():
    # Fixed phases across 2–5 kHz. Taper the edges to avoid abrupt frame joins.
    spectrum = np.zeros(FRAME // 2 + 1, complex)
    phases = np.random.default_rng(413).uniform(0, 2 * np.pi, 96)
    spectrum[64:160] = np.exp(1j * phases)
    wave = np.fft.irfft(spectrum) * np.hanning(FRAME)
    return wave / np.linalg.norm(wave)


CARRIER = _carrier()


def _read(path):
    samples, rate = read_wav(path, always_2d=False)
    if rate != RATE or samples.ndim != 1 or not np.isfinite(samples).all():
        raise ValueError("需要有限采样值的 16 kHz 单声道 WAV")
    return samples.astype(float)


def _checksum(bits):
    return crc_hqx(np.packbits(bits).tobytes(), 0xffff)


def embed_file(source: Path, destination: Path, copyright_id: str):
    bits = encode_copyright_id(copyright_id)
    check = np.unpackbits(np.frombuffer(_checksum(bits).to_bytes(2, "big"), dtype=np.uint8))
    signs = np.concatenate((SYNC, 2 * bits - 1, 2 * check.astype(int) - 1))
    samples = _read(source)
    count = len(samples) // FRAME
    if count < PACKET:
        raise ValueError("音频至少需要一个完整水印包（1.44 秒）")
    frames = samples[:count * FRAME].reshape(count, FRAME)
    # Set the signed projection instead of adding a fixed tone over host interference.
    target = STRENGTH * np.linalg.norm(frames, axis=1) * np.resize(signs, count)
    frames += (target - frames @ CARRIER)[:, None] * CARRIER
    samples /= max(1, np.max(np.abs(samples)) / 0.99996)
    write_wav(destination, samples, RATE)


@dataclass(frozen=True)
class Detection:
    copyright_id: str | None
    packets: int
    method: str = "fixed"


def _fixed_detection(samples, trace=None) -> Detection:
    if len(samples) < FRAME * PACKET:
        return Detection(None, 0)
    # Sliding projections cover every sample phase, including cuts inside a frame.
    projection = fftconvolve(samples, CARRIER[::-1], mode="valid")
    energy = np.r_[0., np.cumsum(samples ** 2)]
    norms = np.sqrt(np.maximum(energy[FRAME:] - energy[:-FRAME], 0))
    scores = projection / np.maximum(norms, 1e-8)
    starts = len(samples) - FRAME * PACKET + 1
    sync_error = np.zeros(starts)
    for i, sign in enumerate(SYNC):
        values = scores[i * FRAME:i * FRAME + starts]
        sync_error += (values - sign * STRENGTH) ** 2
    # Use sync amplitude agreement as well as polarity to reject host-only frames.
    candidates = np.flatnonzero(sync_error < len(SYNC) * (0.25 * STRENGTH) ** 2)
    if trace is not None:
        trace.fixed_sync += len(candidates)
    votes = {}
    last_start = -FRAME
    for start in candidates:
        if start - last_start < FRAME:
            continue
        payload = scores[start + len(SYNC) * FRAME:start + PACKET * FRAME:FRAME]
        if np.any(np.abs(payload) < 0.25 * STRENGTH):
            continue
        if trace is not None:
            trace.fixed_symbols += 1
        bits = (payload > 0).astype(np.uint8)
        check = int.from_bytes(np.packbits(bits[16:]).tobytes(), "big")
        if _checksum(bits[:16]) != check:
            continue
        if trace is not None:
            trace.fixed_crc += 1
        try:
            identifier = decode_copyright_id(bits[:16])
        except ValueError:
            continue
        votes[identifier] = votes.get(identifier, 0) + 1
        last_start = start
    if not votes:
        return Detection(None, 0)
    best = max(votes.values())
    winners = [key for key, count in votes.items() if count == best]
    return Detection(winners[0], best) if len(winners) == 1 else Detection(None, 0)

def extract_fixed_file(path: Path) -> Detection:
    """Original fixed-clock decoder retained for paired experiments."""
    return _fixed_detection(_read(path))


def extract_file(path: Path) -> Detection:
    """Blind detection, with clock recovery when the fixed decoder has no ID."""
    from .frame_clock import adaptive_ids

    samples = _read(path)
    fixed = _fixed_detection(samples)
    if fixed.copyright_id is not None or len(samples) < FRAME * PACKET:
        return fixed
    candidates = adaptive_ids(samples)
    if len(candidates) == 1:
        # The recovered packet can combine several partial repeats.
        return Detection(candidates.pop(), 1, "adaptive")
    return Detection(None, 0, "adaptive")
