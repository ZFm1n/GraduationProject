"""水印模块。

当前仅包含两条明确区分的内容：
- ``copyright_id``：本项目的测试编号到 16 bit 负载的适配；
- ``wavmark_baseline``：第三方 WavMark 0.0.3 的 Baseline 集成层。

自主跨帧水印、同步与纠错尚未实现，属于后续阶段。
"""

from .copyright_id import (
    PAYLOAD_BITS,
    InvalidCopyrightPayload,
    copyright_id_to_code,
    decode_copyright_id,
    encode_copyright_id,
)
from .wavmark_baseline import (
    WAVMARK_MIN_SAMPLES,
    WAVMARK_SAMPLE_RATE,
    EmbedResult,
    ExtractionResult,
    WavMarkBaseline,
    WavMarkDependencyError,
    WavMarkError,
    WavMarkModelError,
    ensure_model_file,
)

__all__ = [
    "EmbedResult",
    "ExtractionResult",
    "InvalidCopyrightPayload",
    "PAYLOAD_BITS",
    "WAVMARK_MIN_SAMPLES",
    "WAVMARK_SAMPLE_RATE",
    "WavMarkBaseline",
    "WavMarkDependencyError",
    "WavMarkError",
    "WavMarkModelError",
    "copyright_id_to_code",
    "decode_copyright_id",
    "encode_copyright_id",
    "ensure_model_file",
]
