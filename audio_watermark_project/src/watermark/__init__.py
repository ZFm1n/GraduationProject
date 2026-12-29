"""版权编号、WavMark 基线与自主跨帧水印模块。"""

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
