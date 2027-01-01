"""Experimental magnitude-spectrum spread spectrum with the original packet format."""
from pathlib import Path

import numpy as np

from src.audio import write_wav
from .copyright_id import encode_copyright_id
from .cross_frame import FRAME, PACKET, RATE, STRENGTH, SYNC, Detection, _checksum, _read
from .frame_clock import _packet_views, _valid_ids

# Adjacent bins have similar host envelopes. Each pair receives opposite chips.
BINS = slice(24, 152)
CHIPS = np.random.default_rng(731).choice([-1, 1], size=64)
TARGET = 5 * STRENGTH
STEP = 8
HOPS = np.r_[FRAME, FRAME / np.linspace(0.92, 1.08, 33)]


def _contrasts(magnitudes):
    pairs = magnitudes.reshape(len(magnitudes), -1, 2)
    floor = np.maximum(np.median(magnitudes, axis=1)[:, None] * 0.15, 1e-8)
    return np.log(np.maximum(pairs[:, :, 0], floor)) - np.log(np.maximum(pairs[:, :, 1], floor))


def embed_file(source: Path, destination: Path, copyright_id: str, *, target_snr_db=None, ecc=False):
    """Optionally calibrate modulation gain to a reference waveform SNR."""
    if ecc:
        from .stft_ecc import encode

        signs = np.r_[SYNC, encode(copyright_id)]
    else:
        bits = encode_copyright_id(copyright_id)
        crc = np.unpackbits(np.frombuffer(_checksum(bits).to_bytes(2, "big"), dtype=np.uint8))
        signs = np.r_[SYNC, 2 * bits - 1, 2 * crc.astype(int) - 1]
    samples = _read(source)
    count = len(samples) // FRAME
    if count < PACKET:
        raise ValueError("需要至少一个完整水印包")
    frames = samples[:count * FRAME].reshape(count, FRAME)
    spectral = np.fft.rfft(frames, axis=1)
    band = spectral[:, BINS]
    score = _contrasts(abs(band)) @ CHIPS / len(CHIPS)
    delta = (TARGET * np.resize(signs, count) - score) / 2
    modulation = delta[:, None] * CHIPS
    original = samples.copy()

    def render(gain):
        frame_spectra = spectral.copy()
        active = frame_spectra[:, BINS]
        active[:, 0::2] *= np.exp(gain * modulation)
        active[:, 1::2] *= np.exp(-gain * modulation)
        result = original.copy()
        result[:count * FRAME] = np.fft.irfft(frame_spectra, n=FRAME, axis=1).ravel()
        result /= max(1, np.max(abs(result)) / 0.99996)
        return result

    if target_snr_db is None:
        samples = render(1)
    else:
        target_error = np.linalg.norm(original) * 10 ** (-target_snr_db / 20)
        if not np.isfinite(target_error) or target_error <= 0:
            raise ValueError("无法为该音频设定嵌入信噪比")
        low, high = 0.0, 1.0
        while np.linalg.norm(render(high) - original) < target_error:
            high *= 2
            if high > 16:
                raise ValueError("无法达到指定的嵌入信噪比")
        for _ in range(24):
            midpoint = (low + high) / 2
            if np.linalg.norm(render(midpoint) - original) < target_error:
                low = midpoint
            else:
                high = midpoint
        samples = render((low + high) / 2)
    write_wav(destination, samples, RATE)


def _scores(samples):
    windows = np.lib.stride_tricks.sliding_window_view(samples, FRAME)[::STEP]
    scores = []
    for start in range(0, len(windows), 2048):
        spectrum = np.fft.rfft(windows[start:start + 2048], axis=1)
        contrasts = _contrasts(abs(spectrum[:, BINS]))
        scores.append(contrasts @ CHIPS / len(CHIPS))
    return np.concatenate(scores)


def extract_file(path: Path, *, dtw=False, ecc=False, max_errors=2,
                 weak_symbols=6, full_correction_sync=13) -> Detection:
    """Try full packet sequences over candidate grid positions and spacings."""
    if ecc and dtw:
        raise ValueError("纠错实验只使用原帧间距搜索")
    if ecc:
        if not 0 <= max_errors <= 4:
            raise ValueError("纠错上限须为 0～4 位")
        if not 1 <= weak_symbols <= 32 or full_correction_sync not in (12, 13):
            raise ValueError("纠错前导门限须为 12 或 13，候选符号数须为 1～32")
        from .stft_ecc import decode_candidates

    samples = _read(path)
    if len(samples) < FRAME:
        return Detection(None, 0, "stft")
    scores = _scores(samples)
    found = set()
    best_errors = max_errors + 1
    for hop in HOPS:
        for phase in range(round(hop / STEP)):
            indices = np.rint(np.arange(phase, len(scores) - 0.5, hop / STEP)).astype(int)
            if len(indices) < PACKET:
                continue
            for windows in _packet_views(scores[indices]):
                if ecc:
                    candidates = decode_candidates(windows, max_errors, weak_symbols=weak_symbols,
                                                   full_correction_sync=full_correction_sync)
                    for errors, identifier in candidates:
                        if errors < best_errors:
                            found.clear()
                            best_errors = errors
                        if errors == best_errors:
                            found.add(identifier)
                else:
                    found.update(_valid_ids(windows))
        if not ecc and len(found) > 1:
            return Detection(None, 0, "stft")
    if len(found) == 1:
        return Detection(found.pop(), 1, f"stft_ecc_{best_errors}" if ecc else "stft")
    if dtw:
        from .stft_dtw import aligned_ids

        found = aligned_ids(scores)
        if len(found) == 1:
            return Detection(found.pop(), 1, "stft_dtw")
    return Detection(None, 0, "stft")
