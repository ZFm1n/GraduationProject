"""Compare blind detection before and after a local short-video transcode."""
import argparse
import csv
from datetime import datetime
import hashlib
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.database.detection import inspect_media
from src.database.registry import Registry
from src.video import FFmpegError, extract_audio, get_tool_version, probe_media, run_ffmpeg
from src.video.registered_export import export_video, register_export
from src.watermark.cross_frame import RATE
from src.watermark.video_picture import _encoder_options, _picture_format


HDR_SOURCE = "视频04 实拍自然 HDR.mp4"
HDR_SHAREABLE_SOURCE = "视频04 实拍自然 HDR（去定位信息）.mp4"
SAMPLES = (
    ("city", "城市街景·配乐", "视频01 城市街景.mp4", "01 钢琴与大提琴.mp3"),
    ("beach", "阴天海滩·无声", "视频02 阴天海滩.mp4", None),
    ("bee", "花间熊蜂·原声", "视频03 花间熊蜂.mp4", None),
    ("hdr", "实拍 HDR·无声", HDR_SOURCE, None),
    ("hdr_music", "实拍 HDR·配乐", HDR_SOURCE, "03 木吉他与轻打击乐.mp3"),
)
PLATFORM_CRF = "26"
PLATFORM_AUDIO = ["-c:a", "aac", "-profile:a", "aac_low", "-b:a", "128k", "-ar", "48000", "-ac", "2"]
TIMEOUT = 600


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def make_source(video, soundtrack, destination):
    duration = float(probe_media(video)["format"]["duration"])
    run_ffmpeg(["-i", video, "-i", soundtrack, "-map", "0:v:0", "-map", "1:a:0",
                "-t", f"{duration:.6f}", "-c:v", "copy", *PLATFORM_AUDIO,
                "-movflags", "+faststart", destination], timeout=TIMEOUT)
    return destination


def prepare_source(video, soundtrack, folder):
    video_stream = probe_media(video)["streams"][0]
    if video_stream.get("color_transfer") == "arib-std-b67" and video_stream.get("pix_fmt") == "yuv420p":
        # An existing test asset is tagged HLG, but has already been quantized to 8 bits.
        source = folder / "source_sdr.mp4"
        filters = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=mobius,"
                   "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
        run_ffmpeg(["-i", video, "-map", "0:v:0", "-an", "-vf", filters, "-c:v", "libx264",
                    "-preset", "fast", "-crf", "18", "-color_primaries", "bt709", "-colorspace", "bt709",
                    "-color_trc", "bt709", "-color_range", "tv", source], timeout=TIMEOUT)
        return source, "8-bit HLG to BT.709 SDR before embedding"
    if soundtrack:
        return make_source(video, soundtrack, folder / "source.mp4"), "Added local soundtrack before embedding"
    return video, None


def encode_picture(source, destination, *, platform):
    picture = _picture_format(source, exporting=True)
    options = _encoder_options(picture)
    if platform:
        options[options.index("-crf") + 1] = PLATFORM_CRF
    filters = [] if picture.hdr else ["scale=in_range=auto:out_range=tv"]
    filters.append(f"fps={picture.fps}")
    audio = PLATFORM_AUDIO if platform else ["-c:a", "copy"]
    args = ["-i", source, "-map", "0:v:0", "-map", "0:a:0?", "-vf", ",".join(filters),
            "-pix_fmt", picture.pixel_format, *options, *audio, "-movflags", "+faststart", destination]
    run_ffmpeg(args, timeout=TIMEOUT)
    if platform:
        streams = probe_media(destination)["streams"]
        video = streams[0]
        expected = {"codec_name": "hevc" if picture.hdr else "h264", "pix_fmt": picture.pixel_format,
                    "width": picture.width, "height": picture.height}
        if picture.hdr:
            expected.update(profile="Main 10", color_transfer=picture.transfer,
                            color_primaries="bt2020", color_space="bt2020nc")
        if any(video.get(field) != value for field, value in expected.items()):
            raise ValueError(f"Unexpected output video parameters: {destination}")
        for stream in streams[1:]:
            if (stream["codec_name"], stream["sample_rate"], stream["channels"]) != ("aac", "48000", 2):
                raise ValueError(f"Unexpected output audio parameters: {destination}")


def prepare_pairs(inputs, out, db):
    sources = []
    jobs = []
    for i, (key, title, video_name, soundtrack_name) in enumerate(SAMPLES):
        folder = out / key
        folder.mkdir()
        video = inputs / video_name
        if video_name == HDR_SOURCE and not video.is_file():
            video = inputs / HDR_SHAREABLE_SOURCE
        soundtrack = inputs / soundtrack_name if soundtrack_name else None
        source, preparation = prepare_source(video, soundtrack, folder)
        streams = probe_media(source)["streams"]
        has_audio = any(stream["codec_type"] == "audio" for stream in streams)
        sources.append(dict(sample=key, title=title, video=video.name, video_sha256=sha256(video),
                            soundtrack=soundtrack_name, soundtrack_sha256=sha256(soundtrack) if soundtrack else None,
                            source=str(source), source_sha256=sha256(source), preparation=preparation, has_audio=has_audio,
                            hdr=streams[0].get("color_transfer") == "smpte2084"))
        for mode in ("audio", "picture") if has_audio else ("picture",):
            work = folder / mode
            work.mkdir()
            expected_id = f"MUSIC{880 + 2 * i + (mode == 'picture'):03d}"
            expected_text = f"青岛·转码测试{i + 1}" if mode == "picture" else None
            _, exported = register_export(source, video_name, work, db, expected_id, title,
                                          "实验登记", "", output_dir=work, timeout=TIMEOUT,
                                          picture_text=expected_text, formats=("mp4",))
            control = work / "control.mp4"
            if mode == "picture":
                encode_picture(source, control, platform=False)
            else:
                dry_wave = extract_audio(source, work / "control.wav", sample_rate=RATE, channels=1)
                export_video(source, dry_wave, control, TIMEOUT)
            for role, before in (("marked", exported["mp4"]), ("control", control)):
                after = work / f"{role}_transcoded.mp4"
                encode_picture(before, after, platform=True)
                for stage, file in (("before", before), ("after", after)):
                    jobs.append(dict(sample=key, title=title, mode=mode, role=role, stage=stage,
                                     media=file.relative_to(out).as_posix(),
                                     expected_id=expected_id if role == "marked" else None,
                                     expected_text=expected_text if role == "marked" else None))
        print(f"Prepared {key}", flush=True)
    return sources, jobs


def measure(job, out, db):
    start = perf_counter()
    try:
        detection = inspect_media(out / job["media"], db, picture=job["mode"] == "picture", timeout=TIMEOUT)
    except (FFmpegError, OSError, ValueError) as exc:
        return dict(**job, actual_id=None, actual_text=None, method=None, lookup=None, result="error",
                    elapsed_ms=round(1000 * (perf_counter() - start), 2), error=str(exc))
    elapsed = round(1000 * (perf_counter() - start), 2)
    identifier = detection["copyright_id"]
    text = detection.get("custom_text")
    expected = job["expected_id"]
    if expected is None:
        status = "false_positive" if identifier is not None else "true_negative"
    elif identifier is None:
        status = "miss"
    elif identifier != expected:
        status = "wrong_id"
    else:
        status = "correct"
    return dict(**job, actual_id=identifier, actual_text=text, method=detection["method"],
                lookup=detection["status"], result=status, elapsed_ms=elapsed, error=None)


def summarize(rows):
    for mode in ("audio", "picture"):
        for stage in ("before", "after"):
            group = [row for row in rows if row["mode"] == mode and row["stage"] == stage]
            positive = [row for row in group if row["role"] == "marked"]
            negative = [row for row in group if row["role"] == "control"]
            correct = sum(row["result"] == "correct" for row in positive)
            yield dict(mode=mode, stage=stage, positive=len(positive), negative=len(negative), correct=correct,
                       recovery_rate=correct / len(positive), wrong_id=sum(r["result"] == "wrong_id" for r in positive),
                       miss=sum(r["result"] == "miss" for r in positive),
                       false_positive=sum(r["result"] == "false_positive" for r in negative),
                       text_and_id_correct=(sum(r["result"] == "correct" and r["actual_text"] == r["expected_text"]
                                                 for r in positive) if mode == "picture" else None),
                       errors=sum(r["result"] == "error" for r in group),
                       marked_median_ms=median(r["elapsed_ms"] for r in positive),
                       control_median_ms=median(r["elapsed_ms"] for r in negative))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=ROOT.parent / "测试用例")
    parser.add_argument("--output", type=Path, default=ROOT / "results/platform_transcode" /
                        datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    print(out, flush=True)
    db = Registry(out / "registry.sqlite3")
    sources, jobs = prepare_pairs(args.inputs.resolve(), out, db)
    rows = [measure(job, out, db) for job in jobs]
    summary = list(summarize(rows))
    evidence = dict(ffmpeg=get_tool_version(), crf=int(PLATFORM_CRF), audio_options=PLATFORM_AUDIO,
                    sources=sources, summary=summary, trials=rows)
    (out / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    for name, data in (("trials", rows), ("summary", summary)):
        with (out / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=data[0])
            writer.writeheader()
            writer.writerows(data)
    print(json.dumps(summary, indent=2), flush=True)
    return int(any(row["result"] == "error" for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
