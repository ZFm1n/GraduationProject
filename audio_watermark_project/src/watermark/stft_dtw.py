"""Banded dynamic time warping for STFT packet candidates."""
import numpy as np
from scipy.ndimage import maximum_filter1d

from .cross_frame import PACKET, SYNC
from .frame_clock import _valid_ids
from .stft_spread import HOPS, STEP

RADIUS = 8
MAX_STEP_CHANGE = 5
OFFSETS = np.arange(-RADIUS, RADIUS + 1)


def _candidate_grids(scores):
    # Rank starts by the known preamble before aligning the full packet.
    high = maximum_filter1d(scores, 2 * RADIUS + 1)
    low = maximum_filter1d(-scores, 2 * RADIUS + 1)
    for hop in np.unique(HOPS):
        nominal = np.rint(np.arange(PACKET) * hop / STEP).astype(int)
        count = len(scores) - nominal[-1] - 2 * RADIUS
        if count <= 0:
            continue
        merit = np.zeros(count)
        for offset, sign in zip(nominal, SYNC):
            channel = high if sign > 0 else low
            merit += np.clip(channel[RADIUS + offset:RADIUS + offset + count], -0.35, 0.35)
        best = np.argpartition(merit, -min(count, 48))[-min(count, 48):]
        yield RADIUS + best, nominal


def _align(scores, starts, nominal):
    # State = packet symbol and offset from the nominated clock. Edges with
    # excessively large changes in spacing are forbidden.
    indices = starts[:, None, None] + nominal[None, :, None] + OFFSETS[None, None, :]
    values = scores[indices]
    reward = np.minimum(abs(values), 0.35)
    reward[:, :len(SYNC)] = np.clip(values[:, :len(SYNC)] * SYNC[None, :, None], -0.35, 0.35)
    step = abs(OFFSETS[:, None] - OFFSETS)
    penalty = np.where(step <= MAX_STEP_CHANGE, 0.005 * step, np.inf)
    cost = reward[:, 0]
    parents = []
    for symbol in range(1, PACKET):
        transitions = cost[:, :, None] - penalty
        parents.append(np.argmax(transitions, axis=1))
        cost = reward[:, symbol] + transitions.max(axis=1)
    rows = np.arange(len(starts))
    state = cost.argmax(axis=1)
    packets = np.empty((len(starts), PACKET))
    for symbol in range(PACKET - 1, -1, -1):
        packets[:, symbol] = values[rows, symbol, state]
        if symbol:
            state = parents[symbol - 1][rows, state]
    return packets


def aligned_ids(scores):
    found = set()
    for starts, nominal in _candidate_grids(scores):
        found.update(_valid_ids(_align(scores, starts, nominal)))
        if len(found) > 1:
            break
    return found
