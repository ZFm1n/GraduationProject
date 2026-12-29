"""MP4 文件独立抽轨、盲提取与登记查询。媒体或数据库异常交由调用方处理。"""
from pathlib import Path
from tempfile import TemporaryDirectory

from src.database.registry import Registry
from src.video import extract_audio
from src.watermark.cross_frame import RATE, extract_file


def inspect_media(media: Path, registry: Registry):
    with TemporaryDirectory() as work:
        wav = extract_audio(media, Path(work) / "audio.wav", sample_rate=RATE, channels=1)
        detection = extract_file(wav)
    identifier = detection.copyright_id
    record = None
    status = "not_detected"
    if identifier is not None:
        record = registry.lookup(identifier)
        status = "registered" if record else "unregistered"
    return dict(status=status, copyright_id=identifier, method=detection.method, record=record)
