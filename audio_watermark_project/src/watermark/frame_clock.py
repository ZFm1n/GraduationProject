"""Recover a repeated spreading-code packet on a drifting symbol clock."""
import numpy as np
from scipy.ndimage import maximum_filter1d, minimum_filter1d, uniform_filter1d
from scipy.signal import fftconvolve, istft, stft

from .copyright_id import decode_copyright_id
from .cross_frame import CARRIER, FRAME, PACKET, SYNC, _checksum


def _correlations(samples):
    # Whiten each band against its local background so narrowband host tones
    # do not dominate the broadband matched filter.
    _, _, spectrum = stft(samples, nperseg=256, noverlap=192)
    power = uniform_filter1d(abs(spectrum) ** 2, 31, axis=1)
    floor = np.maximum(power.max(axis=0) * 1e-5, 1e-14)
    _, whitened = istft(spectrum / np.sqrt(np.maximum(power, floor)),
                        nperseg=256, noverlap=192)
    return fftconvolve(whitened[:len(samples)], CARRIER[::-1], mode="valid")


def _valid_ids(windows):
    sync_width = len(SYNC)
    matches = np.sum(np.sign(windows[:, :sync_width]) == SYNC, axis=1)
    for row in windows[matches >= sync_width - 1]:
        bits = (row[sync_width:] > 0).astype(np.uint8)
        stored_crc = int.from_bytes(np.packbits(bits[16:]).tobytes(), "big")
        if stored_crc != _checksum(bits[:16]):
            continue
        try:
            yield decode_copyright_id(bits[:16])
        except ValueError:
            continue


def _packet_views(values):
    windows = np.lib.stride_tricks.sliding_window_view(values, PACKET)
    yield windows
    if len(windows) > PACKET:
        yield windows[:-PACKET] + windows[PACKET:]
    # Fold partial repeats into the same symbol positions. Try all cyclic
    # origins because a crop can begin anywhere in a packet.
    if len(values) >= 2 * PACKET:
        folded = np.bincount(np.arange(len(values)) % PACKET, weights=values)
        yield np.lib.stride_tricks.sliding_window_view(np.r_[folded, folded[:-1]], PACKET)


def _search_clocks(scores):
    width = 2 * round(0.38 * FRAME) + 1
    upper = maximum_filter1d(scores, width)
    lower = minimum_filter1d(scores, width)
    strongest = np.where(upper >= -lower, upper, lower)
    found = set()
    for speed in np.linspace(0.92, 1.08, 33):
        hop = FRAME / speed
        for phase in np.arange(0, hop, 48):
            indices = np.arange(phase, len(scores) - 1, hop).astype(int)
            if len(indices) < PACKET:
                continue
            for windows in _packet_views(strongest[indices]):
                found.update(_valid_ids(windows))
    return found


def adaptive_ids(samples):
    # Bound per-search memory on long recordings. The overlap retains at least
    # two complete repeated packets across chunk boundaries at the slowest clock.
    chunk = 8 * 16000
    stride = chunk - 4 * 16000
    found = set()
    for start in range(0, len(samples), stride):
        part = samples[start:start + chunk]
        if len(part) < FRAME * PACKET:
            break
        corr = _correlations(part)
        magnitude = abs(corr)
        # Peak scaling caps a single dominant frame. Mean scaling preserves
        # strong, isolated matches when other frames are masked by overlap-add.
        for scale in (maximum_filter1d(magnitude, 2 * FRAME),
                      uniform_filter1d(magnitude, 3 * FRAME)):
            found.update(_search_clocks(corr / np.maximum(scale, 1e-6)))
        if len(found) > 1 or start + chunk >= len(samples):
            break
    return found
