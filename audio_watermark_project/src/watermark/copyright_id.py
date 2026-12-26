"""把本项目测试用版权编号映射为 WavMark 的 16 bit 负载。

这是项目自己的编号适配层，不是水印算法，也不属于 WavMark 原项目。

容量边界：
    WavMark 0.0.3 的自定义负载只有 16 bit。本阶段约定编号格式为
    ``MUSIC`` + 三位十进制数字（MUSIC000 ~ MUSIC999，共 1000 个值）。
    编号的数字部分先转成 0~999 的整数，再写成 16 位无符号大端二进制；
    高 6 位固定为 0，低 10 位保存数值。

因此：
    MUSIC001 -> 整数 1 -> 0000000000000001

这个方案只能无损表示上述有限编号集合。任意字符串、更长编号或更大的
版权库需要后续用“已登记的 16 bit 代码 -> 版权 ID”映射表/数据库查询，
不能直接塞进 WavMark 的 16 bit 自定义负载。
"""

from __future__ import annotations

import re
from typing import Iterable

import numpy as np

# WavMark 官方 Basic Usage 使用的自定义负载长度（固定前缀另占 16 bit）
PAYLOAD_BITS = 16
_ID_PATTERN = re.compile(r"MUSIC(\d{3})\Z")
_MAX_CODE = 999


class InvalidCopyrightPayload(ValueError):
    """提取出的位串无法对应对当前约定的版权编号时抛出。"""


def copyright_id_to_code(copyright_id: str) -> int:
    """把 ``MUSIC000``~``MUSIC999`` 转成 0~999 的整数编码。"""

    if not isinstance(copyright_id, str):
        raise TypeError("版权编号必须是字符串，例如 MUSIC001")
    match = _ID_PATTERN.fullmatch(copyright_id)
    if match is None:
        raise ValueError(
            "WavMark 基线当前仅支持 MUSIC000~MUSIC999 格式的版权编号，"
            f"收到：{copyright_id!r}"
        )
    return int(match.group(1))


def encode_copyright_id(copyright_id: str) -> np.ndarray:
    """把版权编号编码成长度 16、元素为 0/1 的 int64 数组。"""

    code = copyright_id_to_code(copyright_id)
    # 高位先写（大端），使 MUSIC001 的负载为 ...0001，便于人工核对。
    return np.array(
        [(code >> shift) & 1 for shift in range(PAYLOAD_BITS - 1, -1, -1)],
        dtype=np.int64,
    )


def decode_copyright_id(payload: Iterable[int]) -> str:
    """把 WavMark 盲提取得到的 16 bit 负载还原为版权编号。

    只有恰好 16 个 0/1 位且对应数值在 0~999 时才返回编号；
    其他情况抛出 ValueError 或其子类 InvalidCopyrightPayload。
    """

    bits = list(payload)
    if len(bits) != PAYLOAD_BITS:
        raise ValueError(f"负载必须恰好有 {PAYLOAD_BITS} bit，收到 {len(bits)} bit")
    if any(isinstance(bit, (bool, np.bool_)) is False and bit not in (0, 1) for bit in bits):
        raise ValueError("负载只能包含 0 或 1")
    # 上面的成员检查对 np.bool_、np.int64 也成立，统一转成普通 int。
    normalized = [int(bit) for bit in bits]
    code = 0
    for bit in normalized:
        code = (code << 1) | bit
    if code > _MAX_CODE:
        raise InvalidCopyrightPayload(
            f"负载数值 {code} 超出当前约定的 MUSIC000~MUSIC999 范围"
        )
    return f"MUSIC{code:03d}"
