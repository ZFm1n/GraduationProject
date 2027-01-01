"""Recover a repeated spreading-code packet on a drifting symbol clock."""
from dataclasses import dataclass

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


@dataclass
class DecoderTrace:
    expected_bits: np.ndarray
    fixed_sync: int = 0
    fixed_symbols: int = 0
    fixed_crc: int = 0
    adaptive_sync: int = 0
    adaptive_crc: int = 0
    min_id_errors: int | None = None


def _valid_ids(windows, trace=None):
    sync_width = len(SYNC)
    matches = np.sum(np.sign(windows[:, :sync_width]) == SYNC, axis=1)
    candidates = windows[matches >= sync_width - 1]
    if trace is not None and len(candidates):
        trace.adaptive_sync += len(candidates)
        payload_bits = candidates[:, sync_width:sync_width + 16] > 0
        errors = int(np.count_nonzero(payload_bits != trace.expected_bits, axis=1).min())
        if trace.min_id_errors is None or errors < trace.min_id_errors:
            trace.min_id_errors = errors
    for row in candidates:
        bits = (row[sync_width:] > 0).astype(np.uint8)
        stored_crc = int.from_bytes(np.packbits(bits[16:]).tobytes(), "big")
        if stored_crc != _checksum(bits[:16]):
            continue
        if trace is not None:
            trace.adaptive_crc += 1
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


def _tracked_values(scores, indices, hop):
    """Track strong nearby peaks while limiting the drift from the average clock."""
    radius = round(0.22 * FRAME)
    values = np.empty(len(indices))
    offset = 0.0
    for i, nominal in enumerate(indices):
        center = min(len(scores) - 1, max(0, int(nominal + offset)))
        lo, hi = max(0, center - radius), min(scores.size, center + radius + 1)
        window = scores[lo:hi]
        peak = lo + abs(window).argmax()
        values[i] = scores[peak]
        if abs(scores[peak]) > 0.25:
            offset = min(hop / 3, max(-hop / 3, 0.65 * offset + 0.35 * (peak - nominal)))
    return values


def _weighted_packets(values):
    """Combine corresponding symbols with bounded influence from individual peaks."""
    if len(values) < 2 * PACKET:
        return
    bounded = np.tanh(values)
    for phase in range(PACKET):
        # Include partial copies at either end, weighting each copy by how
        # well its observed preamble agrees with the known sync pattern.
        total = np.zeros(PACKET)
        for start in range(phase - PACKET, len(values), PACKET):
            left = max(0, -start)
            right = min(PACKET, len(values) - start)
            if left >= right:
                continue
            copy = bounded[start + left:start + right]
            sync_end = min(right, len(SYNC))
            weight = 0.5
            if left < sync_end:
                agreement = np.mean(np.sign(copy[:sync_end-left]) == SYNC[left:sync_end])
                weight = max(0.1, agreement ** 2)
            total[left:right] += weight * copy
        yield total


def _search_clocks(scores, trace=None, track=False, combine=False):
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
            values = _tracked_values(scores, indices, hop) if track else strongest[indices]
            if combine:
                packets = list(_weighted_packets(values))
                if packets:
                    found.update(_valid_ids(np.asarray(packets), trace))
            else:
                for windows in _packet_views(values):
                    found.update(_valid_ids(windows, trace))
    return found


def adaptive_ids(samples, *, trace=None, track=False, combine=False):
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
            found.update(_search_clocks(corr / np.maximum(scale, 1e-6), trace, track, combine))
        if len(found) > 1 or start + chunk >= len(samples):
            break
    return found
