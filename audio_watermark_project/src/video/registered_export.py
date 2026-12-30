"""从 WAV 或 MP4 导出水印音频和视频，两个成品均生成后才登记。"""
from pathlib import Path

from src.database.registry import Registry, DuplicateRegistration, canonical_id
from src.video import extract_audio, run_ffmpeg
from src.watermark.cross_frame import RATE, embed_file


def register_export(source: Path, original_name, work: Path, registry: Registry,
                    identifier, title, holder, notes):
    identifier = canonical_id(identifier)
    if not title.strip() or not holder.strip():
        raise ValueError("请填写作品名和登记持有人")
    if registry.lookup(identifier):
        raise DuplicateRegistration(f"{identifier} 已登记")
    audio = extract_audio(source, work / "normalized.wav", sample_rate=RATE, channels=1)
    marked = work / "marked.wav"
    embed_file(audio, marked, identifier)
    if source.suffix.lower() == ".mp4":
        picture = ["-i", source]
        codec = ["-c:v", "copy"]
    else:
        picture = ["-f", "lavfi", "-i", "color=color=0x162837:size=640x360:rate=25"]
        codec = ["-c:v", "libx264", "-shortest"]
    video = work / "export.mp4"
    run_ffmpeg([*picture, "-i", marked, "-map", "0:v:0", "-map", "1:a:0",
                *codec, "-c:a", "aac", "-profile:a", "aac_low", "-b:a", "96k",
                "-movflags", "+faststart", video])
    wav_bytes, video_bytes = marked.read_bytes(), video.read_bytes()
    record = registry.register(identifier, title, holder, original_name, "cross_frame@30ba001", notes)
    return record, wav_bytes, video_bytes
