"""Extended BCH payload for the existing 32 symbols after the preamble."""
from functools import reduce
from itertools import combinations
from operator import or_

import numpy as np

from .cross_frame import SYNC
from .copyright_id import copyright_id_to_code

# Narrow-sense binary BCH(31,11,11), roots alpha^1 through alpha^10 in
# GF(32) with primitive polynomial x^5+x^2+1. Extend with even parity.
GENERATOR = 0x1626D5
WHITENING = 0x6CB49A72
BIT_MASKS = 1 << np.arange(31, -1, -1, dtype=np.uint64)


def _word(identifier):
    # The eleventh input bit is reserved at zero. Only 1000 IDs are valid.
    data = identifier << 21
    remainder = data
    while remainder.bit_length() > 20:
        remainder ^= GENERATOR << (remainder.bit_length() - 21)
    word = data | remainder
    return ((word << 1) | (word.bit_count() & 1)) ^ WHITENING


CODEBOOK = {_word(identifier): f"MUSIC{identifier:03d}" for identifier in range(1000)}


def encode(copyright_id):
    word = _word(copyright_id_to_code(copyright_id))
    return np.where(BIT_MASKS & np.uint64(word), 1, -1)


def decode_candidates(windows, max_errors=2, *, weak_symbols=6, full_correction_sync=13):
    """Check exact words and correct low-confidence signs."""
    width = len(SYNC)
    matches = np.sum(np.sign(windows[:, :width]) == SYNC, axis=1)
    for row, sync_matches in zip(windows[matches >= width - 1], matches[matches >= width - 1]):
        payload = row[width:]
        word = int((payload > 0) @ BIT_MASKS)
        exact = CODEBOOK.get(word)
        if exact is not None:
            yield 0, exact
            continue
        # Limit the search across timing candidates using sync and symbol confidence.
        weak = np.argsort(abs(payload), kind="stable")[:weak_symbols]
        masks = [int(BIT_MASKS[i]) for i in weak]
        limit = max_errors if sync_matches >= full_correction_sync else min(1, max_errors)
        for count in range(1, limit + 1):
            for flips in combinations(masks, count):
                mask = reduce(or_, flips)
                identifier = CODEBOOK.get(word ^ mask)
                if identifier is not None:
                    yield count, identifier
