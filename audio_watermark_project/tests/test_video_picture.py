import pytest

from src.video import probe_media, run_ffmpeg
from src.watermark.video_picture import detect_picture, embed_picture


def test_picture_watermark_survives_audio_removal(tmp_path):
    source = tmp_path / "original.mp4"
    marked = tmp_path / "marked.mp4"
    mute = tmp_path / "mute.mp4"
    run_ffmpeg(["-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:d=0.4",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=0.4",
                "-c:v", "libx264", "-c:a", "aac", "-shortest", source])
    assert detect_picture(source) is None
    embed_picture(source, marked, "MUSIC019", "校园影像")
    run_ffmpeg(["-i", marked, "-map", "0:v:0", "-c:v", "copy", "-an", mute])
    assert detect_picture(mute) == ("MUSIC019", "校园影像")


def test_picture_watermark_survives_crf26_recompression(tmp_path):
    source = tmp_path / "original.mp4"
    marked = tmp_path / "marked.mp4"
    result = tmp_path / "recompressed.mp4"
    control = tmp_path / "recompressed_control.mp4"
    run_ffmpeg(["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:d=0.8",
                "-c:v", "libx264", source])
    embed_picture(source, marked, "MUSIC022", "转码水印")
    for input_file, target in ((marked, result), (source, control)):
        run_ffmpeg(["-i", input_file, "-c:v", "libx264", "-crf", "26", target])
    assert detect_picture(result) == ("MUSIC022", "转码水印")
    assert detect_picture(control) is None


@pytest.mark.parametrize(("extension", "video_codec", "audio_codec"), [
    ("mov", "libx264", "pcm_s16le"),
    ("webm", "libvpx", "libopus"),
])
def test_picture_imports_short_video_containers_and_exports_aac(tmp_path, extension, video_codec, audio_codec):
    source = tmp_path / f"source.{extension}"
    marked = tmp_path / "marked.mp4"
    run_ffmpeg(["-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:d=0.4",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=0.4",
                "-c:v", video_codec, "-c:a", audio_codec, "-shortest", source])
    if extension == "mov":
        rotated = tmp_path / "rotated.mov"
        run_ffmpeg(["-display_rotation", "90", "-i", source, "-c", "copy", rotated])
        source = rotated
    assert detect_picture(source) is None
    embed_picture(source, marked, "MUSIC021", "短视频")
    assert detect_picture(marked) == ("MUSIC021", "短视频")
    video, audio = probe_media(marked)["streams"]
    assert audio["codec_name"] == "aac"
    expected_dimensions = (180, 320) if extension == "mov" else (320, 180)
    assert (video["width"], video["height"]) == expected_dimensions


@pytest.mark.parametrize("transfer", ["smpte2084", "arib-std-b67"])
def test_hdr_round_trip_preserves_signaling_and_recovers_payload(tmp_path, transfer):
    source = tmp_path / "hdr.mp4"
    marked = tmp_path / "marked.mp4"
    mastering = ("master-display=G(13250,34500)B(7500,3000)R(34000,16000)"
                 "WP(15635,16450)L(10000000,50):max-cll=1000,400")
    extra = f":hdr10=1:{mastering}" if transfer == "smpte2084" else ""
    run_ffmpeg(["-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:d=0.4",
                "-c:v", "libx265", "-preset", "fast", "-pix_fmt", "yuv420p10le",
                "-color_range", "tv", "-color_primaries", "bt2020", "-colorspace", "bt2020nc",
                "-color_trc", transfer, "-x265-params", f"pools=2:log-level=error{extra}", source])
    assert detect_picture(source) is None
    embed_picture(source, marked, "MUSIC020", "高动态影像")
    assert detect_picture(marked) == ("MUSIC020", "高动态影像")
    original_stream = probe_media(source)["streams"][0]
    marked_stream = probe_media(marked)["streams"][0]
    assert marked_stream["profile"] == "Main 10"
    for field in ("width", "height", "pix_fmt", "color_range", "color_primaries", "color_space", "color_transfer"):
        assert marked_stream[field] == original_stream[field]
    if transfer == "smpte2084":
        static_types = {"Mastering display metadata", "Content light level metadata"}
        source_data, marked_data = [
            {entry["side_data_type"]: entry for entry in probe_media(file, video_frame_sample=True)
             ["frames"][0]["side_data_list"] if entry["side_data_type"] in static_types}
            for file in (source, marked)
        ]
        assert set(source_data) == static_types
        assert marked_data == source_data
