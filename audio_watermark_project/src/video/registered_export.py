"""Embed once and register only after all selected media exports are available."""
from pathlib import Path

from config import DEFAULT_FFMPEG_TIMEOUT_SECONDS
from src.database.registry import DuplicateRegistration, Registry, canonical_id
from src.video import VIDEO_INPUT_TYPES, extract_audio, probe_media, run_ffmpeg
from src.watermark.cross_frame import RATE, embed_file

EXPORT_NAMES = {
    "wav": "marked.wav",
    "mp3": "marked.mp3",
    "aac": "marked.aac",
    "m4a": "marked.m4a",
    "mp4": "export.mp4",
}
DEFAULT_FORMATS = ("wav", "mp4")
AAC_ENCODING = ("-c:a", "aac", "-profile:a", "aac_low", "-b:a", "96k")
AUDIO_ENCODING = {
    "mp3": ("-c:a", "libmp3lame", "-b:a", "96k"),
    "aac": (*AAC_ENCODING, "-f", "adts"),
    "m4a": (*AAC_ENCODING, "-movflags", "+faststart"),
}


def export_video(source, marked, video, timeout):
    extension = source.suffix.lower().removeprefix(".")
    if extension in VIDEO_INPUT_TYPES:
        picture = ["-i", source]
        mapping = "0:V:0"
        codec = ["-c:v", "copy"]
        if extension != "mp4":
            streams = probe_media(source)["streams"]
            original = next((s for s in streams if s["codec_type"] == "video"
                             and not s.get("disposition", {}).get("attached_pic")), None)
            if original is None:
                raise ValueError("文件没有可用的视频画面。")
            copy_codecs = {"h264", "hevc", "av1", "vp9"}
            if original.get("codec_name") not in copy_codecs:
                if original.get("color_transfer") in {"smpte2084", "arib-std-b67"}:
                    raise ValueError("此 HDR 视频编码无法直接封装进 MP4，请先导出为 HEVC HDR。")
                codec = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18"]
    else:
        picture = ["-f", "lavfi", "-i", "color=color=0x162837:size=640x360:rate=25"]
        mapping = "0:v:0"
        codec = ["-c:v", "libx264", "-shortest"]
    run_ffmpeg([*picture, "-i", marked, "-map", mapping, "-map", "1:a:0",
                *codec, *AAC_ENCODING, "-movflags", "+faststart", video], timeout=timeout)


def register_export(source: Path, original_name, work: Path, registry: Registry,
                    identifier, title, holder, notes, *, output_dir=None,
                    timeout=DEFAULT_FFMPEG_TIMEOUT_SECONDS, picture_text=None, formats=None):
    """Explicit formats return a format-to-output mapping; legacy callers get WAV and MP4."""
    destination = output_dir if output_dir is not None else work
    selected = tuple(dict.fromkeys(formats)) if formats is not None else DEFAULT_FORMATS
    if not selected or any(kind not in EXPORT_NAMES for kind in selected):
        raise ValueError("请至少选择一种支持的输出格式。")
    if picture_text is not None:
        if formats is not None and selected != ("mp4",):
            raise ValueError("画面水印只支持导出 MP4。")
        selected = ("mp4",)
    targets = {kind: destination / EXPORT_NAMES[kind] for kind in selected}
    identifier = canonical_id(identifier)
    if not title.strip() or not holder.strip():
        raise ValueError("请填写作品名和登记持有人")
    if registry.lookup(identifier):
        raise DuplicateRegistration(f"{identifier} 已登记")

    if picture_text is not None:
        from src.watermark.video_picture import PICTURE_WATERMARK_VERSION, embed_picture

        embed_picture(source, targets["mp4"], identifier, picture_text, timeout=timeout)
        algorithm = f"picture@{PICTURE_WATERMARK_VERSION}"
    else:
        audio = extract_audio(source, work / "normalized.wav", sample_rate=RATE, channels=1, timeout=timeout)
        marked = targets.get("wav", work / "marked.wav")
        embed_file(audio, marked, identifier)
        for kind, target in targets.items():
            if kind == "mp4":
                export_video(source, marked, target, timeout)
            elif kind in AUDIO_ENCODING:
                run_ffmpeg(["-i", marked, "-vn", *AUDIO_ENCODING[kind], target], timeout=timeout)
        algorithm = "cross_frame@30ba001"

    outputs = targets if output_dir is not None else {kind: path.read_bytes() for kind, path in targets.items()}
    record = registry.register(identifier, title, holder, original_name, algorithm, notes)
    if formats is None:
        return record, outputs.get("wav"), outputs["mp4"]
    return record, outputs
