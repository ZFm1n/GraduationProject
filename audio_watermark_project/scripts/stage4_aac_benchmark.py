"""Compare archived WAVs, AAC-LC and MP4 stream-copy on the same blind decoder."""
import csv
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from time import perf_counter

import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.video import extract_audio, get_tool_version, probe_media, run_ffmpeg
from src.watermark.cross_frame import extract_file


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    archive = ROOT / "results/paired_benchmark"
    out = ROOT / "results/stage4_aac" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    out.mkdir(parents=True)
    with (archive / "trials.csv").open(encoding="utf-8-sig") as stream:
        sources = [r for r in csv.DictReader(stream)
                   if r["condition"] == "clean" and r["algorithm"] == "cross_frame"]
    if len({r["source"] for r in sources}) != 4 or len(sources) != 4:
        raise ValueError("Expected four archived sources")
    version = subprocess.check_output(["git", "rev-parse", "HEAD:audio_watermark_project/src/watermark"],
                                      cwd=ROOT, text=True).strip()
    meta = dict(watermark_git_tree=version, ffmpeg=get_tool_version(), target_bps=96000,
                ffprobe=get_tool_version("ffprobe"), media={})
    picture = out / "picture.mp4"
    run_ffmpeg(["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25", "-t", "4",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", picture])
    rows = []
    for source in sources:
        for kind, base in [("positive", "cross_frame"), ("negative", "control")]:
            folder = out / source["source"] / kind
            folder.mkdir(parents=True)
            wav = archive / source["source"] / (base + ".wav")
            aac, mp4 = folder / "encoded.m4a", folder / "export.mp4"
            run_ffmpeg(["-i", wav, "-c:a", "aac", "-profile:a", "aac_low", "-b:a", "96k", aac])
            run_ffmpeg(["-i", picture, "-i", aac, "-map", "0:v:0", "-map", "1:a:0",
                        "-c", "copy", mp4])
            # Decode both streams to exercise the complete exported container.
            run_ffmpeg(["-v", "error", "-xerror", "-i", mp4, "-f", "null", "-"])
            for route, media in [("WAV", wav), ("AAC", aac), ("MP4", mp4)]:
                probe = probe_media(media)
                meta["media"][f"{source['source']}/{kind}/{route}"] = probe
                stream = next(s for s in probe["streams"] if s["codec_type"] == "audio")
                if route != "WAV" and (stream["codec_name"], stream["profile"]) != ("aac", "LC"):
                    raise ValueError("Unexpected encoded stream")
                if route == "MP4" and not any(s["codec_type"] == "video" for s in probe["streams"]):
                    raise ValueError("Missing video")
                audio = wav if route == "WAV" else extract_audio(media, folder / f"{route}.wav",
                                                                  sample_rate=16000, channels=1)
                start = perf_counter()
                result = extract_file(audio)
                elapsed = perf_counter() - start
                pcm, _ = sf.read(audio, dtype="int16")
                rows.append(dict(source=source["source"], kind=kind, route=route,
                                 expected=source["expected"] if kind=="positive" else "",
                                 recovered=result.copyright_id or "", method=result.method,
                                 seconds=round(elapsed, 4), samples=len(pcm),
                                 stream_bps=stream.get("bit_rate"), duration=stream["duration"],
                                 media_sha256=digest(media),
                                 pcm_sha256=hashlib.sha256(pcm.tobytes()).hexdigest()))
    with (out / "trials.csv").open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    (out / "probe.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
