"""Verify text and identifier recovery using one video with its audio removed."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.database.detection import inspect_media
from src.database.registry import Registry
from src.video import probe_media, run_ffmpeg
from src.video.registered_export import register_export


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    database = Registry(args.output / "works.sqlite3")
    original, out = args.input.resolve(), args.output
    silent_control = out / "source_silent.mp4"
    run_ffmpeg(["-i", original, "-map", "0:v:0", "-an", "-c:v", "copy", silent_control])
    jobs = [(original, "MUSIC751"), (silent_control, "MUSIC752")]
    results = []
    for source, identifier in jobs:
        work = out / identifier
        work.mkdir()
        _, _, marked = register_export(source, source.name, work, database, identifier,
                                       "画面水印实测", "实验登记", "",
                                       output_dir=work, picture_text="青岛·校园影像", timeout=120)
        demuxed = work / "without_audio.mp4"
        run_ffmpeg(["-i", marked, "-map", "0:v:0", "-c:v", "copy", "-an", demuxed])
        assert not any(s["codec_type"] == "audio" for s in probe_media(demuxed)["streams"])
        for label, path, expected in [("原片", source, None), ("导出", marked, identifier),
                                      ("导出后去音轨", demuxed, identifier)]:
            start = perf_counter()
            result = inspect_media(path, database, picture=True)
            elapsed_ms = round((perf_counter() - start) * 1000, 2)
            assert result["copyright_id"] == expected
            assert result["custom_text"] == ("青岛·校园影像" if expected else None)
            streams = probe_media(path)["streams"]
            results.append(dict(job=identifier, case=label,
                                audio=any(s["codec_type"] == "audio" for s in streams),
                                found=result["copyright_id"], text=result["custom_text"], ms=elapsed_ms))
        quality = run_ffmpeg(["-i", source, "-i", marked,
                              "-lavfi", "psnr", "-an", "-f", "null", "-"])
        similarity = run_ffmpeg(["-i", source, "-i", marked,
                                 "-lavfi", "ssim", "-an", "-f", "null", "-"])
        results.append(dict(job=identifier, psnr=re.search(r"average:([\d.]+)", quality.stderr)[1],
                            ssim=re.search(r"All:([\d.]+)", similarity.stderr)[1]))
    source_hash = hashlib.sha256(original.read_bytes()).hexdigest()
    evidence = dict(source=original.name, source_sha256=source_hash, results=results)
    (out / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(evidence, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
