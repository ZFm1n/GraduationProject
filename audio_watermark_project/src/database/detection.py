"""MP4 文件独立抽轨、盲提取与登记查询。媒体或数据库异常交由调用方处理。"""
from pathlib import Path
from tempfile import TemporaryDirectory

from config import DEFAULT_FFMPEG_TIMEOUT_SECONDS
from src.audio import read_wav
from src.database.registry import Registry
from src.video import extract_audio
from src.watermark.cross_frame import FRAME, PACKET, RATE, extract_file


def inspect_media(media: Path, registry: Registry, *, timeout=DEFAULT_FFMPEG_TIMEOUT_SECONDS, picture=False):
    if picture:
        from src.watermark.video_picture import detect_picture

        watermark = detect_picture(media, timeout=timeout)
        identifier, text = watermark if watermark else (None, None)
        record = registry.lookup(identifier) if identifier else None
        return dict(status="registered" if record else "unregistered" if identifier else "not_detected",
                    copyright_id=identifier, record=record, method="picture", custom_text=text)
    with TemporaryDirectory() as work:
        wav = extract_audio(media, Path(work) / "audio.wav", sample_rate=RATE, channels=1, timeout=timeout)
        detection = extract_file(wav)
        reason = None
        if detection.copyright_id is None:
            samples, _ = read_wav(wav, always_2d=False)
            if len(samples) < FRAME * PACKET:
                reason = "音频长度不足 1.44 秒"
            elif not samples.any():
                reason = "音轨为静音"
    identifier = detection.copyright_id
    record = None
    status = "not_detected"
    if identifier is not None:
        record = registry.lookup(identifier)
        status = "registered" if record else "unregistered"
    result = dict(status=status, copyright_id=identifier, method=detection.method, record=record)
    if reason:
        result["reason"] = reason
    return result
