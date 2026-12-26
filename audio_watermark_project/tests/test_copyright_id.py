"""本项目版权编号 <-> WavMark 16 bit 自定义负载的适配测试。"""

from __future__ import annotations

import numpy as np
import pytest

from src.watermark import (
    PAYLOAD_BITS,
    InvalidCopyrightPayload,
    copyright_id_to_code,
    decode_copyright_id,
    encode_copyright_id,
)


@pytest.mark.parametrize(
    ("copyright_id", "code"),
    [("MUSIC000", 0), ("MUSIC001", 1), ("MUSIC042", 42), ("MUSIC999", 999)],
)
def test_copyright_id_roundtrip_and_numeric_code(copyright_id, code):
    bits = encode_copyright_id(copyright_id)

    assert copyright_id_to_code(copyright_id) == code
    assert bits.shape == (PAYLOAD_BITS,)
    assert bits.dtype == np.int64
    assert set(bits.tolist()) <= {0, 1}
    assert int("".join(str(bit) for bit in bits), 2) == code
    assert decode_copyright_id(bits) == copyright_id
    assert decode_copyright_id(bits.tolist()) == copyright_id


def test_music001_payload_is_exact_16_bit_big_endian_one():
    assert encode_copyright_id("MUSIC001").tolist() == [0] * 15 + [1]


@pytest.mark.parametrize(
    "bad_id",
    ["", "MUSIC", "MUSIC01", "MUSIC0001", "music001", "MUSIC-01", "MUSIC1000", "MUSIC00A", " MUSIC001"],
)
def test_unsupported_copyright_ids_are_rejected(bad_id):
    with pytest.raises(ValueError, match="MUSIC000~MUSIC999"):
        encode_copyright_id(bad_id)


def test_non_string_copyright_id_is_rejected():
    with pytest.raises(TypeError, match="字符串"):
        encode_copyright_id(1)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "bad_payload",
    [[0] * 15, [0] * 17, [2] + [0] * 15, [-1] + [0] * 15, ["0"] * 16],
)
def test_invalid_payload_shapes_or_values_are_rejected(bad_payload):
    with pytest.raises(ValueError):
        decode_copyright_id(bad_payload)


def test_bits_above_music999_raise_invalid_payload():
    # 1000 的 16 位二进制超出当前 MUSIC000~MUSIC999 的约定。
    bits = [(1000 >> shift) & 1 for shift in range(15, -1, -1)]
    with pytest.raises(InvalidCopyrightPayload, match="超出"):
        decode_copyright_id(bits)


def test_decode_accepts_numpy_boolean_payload():
    bits = encode_copyright_id("MUSIC025").astype(bool)
    assert decode_copyright_id(bits) == "MUSIC025"
