"""Exercise release-path media and SQLite operations without touching the business database."""
import csv
import sys
from datetime import datetime
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.audio import read_wav, write_wav
from src.database.detection import inspect_media
from src.database.registry import DuplicateRegistration, Registry
from src.video import FFmpegCommandError, FFmpegError, run_ffmpeg
from src.video.registered_export import register_export
from src.watermark.cross_frame import RATE


def main():
    out = ROOT / "results/release_regression" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    out.mkdir(parents=True)
    archive = ROOT / "results/paired_benchmark"
    db = Registry(out / "registry.sqlite3")
    rows = []

    def check(case, sample, expected, operation):
        start = perf_counter()
        try:
            actual = operation()
        except (ValueError, OSError, FFmpegError) as exc:
            actual = type(exc).__name__
        rows.append(dict(case=case, sample=sample, expected=expected, actual=actual,
                         passed=actual == expected, ms=round((perf_counter() - start) * 1000, 2)))

    def detected(media):
        result = inspect_media(media, db)
        return result["copyright_id"] or result["status"]

    def registration(folder, number):
        return register_export(source, source.name, folder, db, number, "回归样例", "测试持有人", "")

    source = archive / "example/control.wav"
    workspace = out / "wav_source"
    workspace.mkdir()
    record, wav, video = registration(workspace, "MUSIC841")
    assert wav and video
    check("TC01", "WAV-source export and persistent lookup", True,
          lambda: inspect_media(workspace / "marked.wav", Registry(db.path))["record"] == record)
    check("TC01", "WAV-source MP4 export", "MUSIC841", lambda: detected(workspace / "export.mp4"))

    with (ROOT / "results/adaptive_clock/trials.csv").open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            case = {"mp3_128k": "TC04", "tempo_095": "TC05", "tempo_105": "TC05",
                    "crop_3s": "TC06", "mix_10dB": "TC07"}.get(row["condition"])
            if case is None:
                continue
            folder = archive / row["source"]
            for kind, prefix, expected in (("positive", "cross_frame", row["after_id"]),
                                            ("control", "control", row["after_false_id"])):
                wave = folder / f"{prefix}_{row['condition']}.wav"
                check(case, f"{row['source']}/{row['condition']}/{kind}", expected or "not_detected",
                      lambda: detected(wave))
    for index, name in enumerate(("example", "Alarm01", "Alarm05", "Ring03"), start=1):
        samples, _ = read_wav(archive / name / "cross_frame.wav", always_2d=False)
        padded = out / f"{name}_offset.wav"
        write_wav(padded, np.r_[np.zeros(2192), samples], RATE)
        check("TC06", f"{name}/137ms offset", f"MUSIC{index:03d}", lambda: detected(padded))

    for name, count, reason in (("short", 12000, "音频长度不足 1.44 秒"), ("silence", 64000, "音轨为静音")):
        wave = out / f"{name}.wav"
        write_wav(wave, np.zeros(count), RATE)
        check("TC08", name, ("not_detected", reason, None),
              lambda: tuple(inspect_media(wave, db).get(k) for k in ("status", "reason", "record")))
    broken = out / "broken.mp4"
    broken.write_bytes(b"invalid media")
    silent = out / "no_audio.mp4"
    run_ffmpeg(["-f", "lavfi", "-i", "color=size=160x120", "-t", "1", "-an", silent])
    for path in (broken, silent):
        check("TC09", path.name, FFmpegCommandError.__name__, lambda: detected(path))
        check("TC09", f"valid after {path.name}", "MUSIC841", lambda: detected(workspace / "export.mp4"))
    check("TC10", "duplicate", DuplicateRegistration.__name__, lambda: registration(workspace, "MUSIC841"))
    check("TC10", "invalid", "ValueError", lambda: registration(workspace, "MUSICX"))
    check("TC10", "original record", True, lambda: db.list_works() == [record])
    original_marked = archive / "example/cross_frame.wav"
    def unregistered_details():
        result = inspect_media(original_marked, db)
        return result["status"], result["copyright_id"], result["record"]

    check("TC11", "unregistered watermark", ("unregistered", "MUSIC001", None), unregistered_details)

    retry = out / "retry"
    retry.mkdir()
    with patch("src.video.registered_export.run_ffmpeg", side_effect=FFmpegError("injected export failure")):
        check("TC12", "injected export failure", "FFmpegError", lambda: registration(retry, "MUSIC842"))
    check("TC12", "no registration or MP4 after failure", True,
          lambda: db.lookup("MUSIC842") is None and not (retry / "export.mp4").exists())
    check("TC12", "retry same identifier", "MUSIC842", lambda: registration(retry, "MUSIC842")[0]["copyright_id"])
    check("TC12", "retry result detection", "MUSIC842", lambda: detected(retry / "export.mp4"))
    check("TC12", "two unique registrations", 2, lambda: len(db.list_works()))

    with (out / "trials.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(out)
    print(f"{sum(row['passed'] for row in rows)}/{len(rows)} checks passed")
    for row in rows:
        if not row["passed"]:
            print(row)
    return 0 if all(row["passed"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
