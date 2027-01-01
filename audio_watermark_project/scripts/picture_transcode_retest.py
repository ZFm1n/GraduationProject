"""Recheck both picture watermark versions against one saved transcode batch."""
import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
import re
from statistics import median
from time import perf_counter

import numpy as np
from scipy.fft import dctn

from platform_transcode_benchmark import ROOT, TIMEOUT, encode_picture
from src.database.registry import Registry
from src.video import run_ffmpeg
from src.video.registered_export import register_export
from src.watermark import video_picture as picture


def diagnose_v1(path, expected_id, expected_text):
    video = picture._picture_format(path)
    positions = picture._positions(video.width, video.height)
    copies = len(positions[0]) // picture.PACKET_BITS
    quantum = picture._quantum(False, copies, video)
    truth = picture._packet(expected_id, expected_text)
    votes, carrier_matches, near_zero = [], [], []
    with picture._ffmpeg(picture._raw_args(path, video, 96), TIMEOUT, read=True) as reader:
        while raw := reader.stdout.read(video.frame_bytes):
            blocks = picture._luma(raw, video)[positions].astype(np.float32)
            coeff = dctn(blocks, axes=(-2, -1), norm="ortho")
            differences = (coeff[:, 2, 3] - coeff[:, 3, 2]) / quantum
            votes.append(-np.cos(np.pi * differences).reshape(copies, -1).sum(axis=0))
            carrier_matches.append(np.mean(np.remainder(np.rint(differences), 2) == np.tile(truth, copies)))
            near_zero.append(np.mean(np.abs(differences) < 0.25))
    cumulative = np.cumsum(votes, axis=0)
    errors = np.count_nonzero((cumulative > 0) != truth, axis=1)
    baseline_count = min(24, len(errors))
    return dict(carrier_match_first_24=float(np.mean(carrier_matches[:24])),
                near_zero_first_24=float(np.mean(near_zero[:24])), bit_errors_24=int(errors[baseline_count - 1]),
                bit_errors_96=int(errors[-1]), best_prefix_errors=int(min(errors)),
                valid_crc_frames=sum(picture._decode(vote > 0) is not None for vote in votes),
                valid_crc_prefixes=sum(picture._decode(vote > 0) is not None for vote in cumulative))


def quality(control, marked):
    graph = ("[0:v]setpts=PTS-STARTPTS,split[c1][c2];[1:v]setpts=PTS-STARTPTS,split[m1][m2];"
             "[m1][c1]psnr=shortest=1[psnr];[m2][c2]ssim=shortest=1[ssim]")
    result = run_ffmpeg(["-i", control, "-i", marked, "-filter_complex", graph,
                         "-map", "[psnr]", "-map", "[ssim]", "-an", "-f", "null", "-"], timeout=TIMEOUT)
    psnr = re.search(r"PSNR y:([\d.]+).*?average:([\d.]+)", result.stderr)
    ssim = re.search(r"SSIM Y:([\d.]+).*?All:([\d.]+)", result.stderr)
    return dict(psnr_y=float(psnr[1]), psnr_average=float(psnr[2]),
                ssim_y=float(ssim[1]), ssim_average=float(ssim[2]))


def measure(job, file, db, version):
    start = perf_counter()
    found = picture.detect_picture(file, legacy_only=version == 1)
    identifier, text = found or (None, None)
    record = db.lookup(identifier) if identifier else None
    elapsed = round(1000 * (perf_counter() - start), 2)
    expected = job["expected_id"]
    if expected is None:
        result = "false_positive" if identifier else "true_negative"
    elif identifier is None:
        result = "miss"
    elif identifier != expected:
        result = "wrong_id"
    else:
        result = "correct"
    fields = ("sample", "title", "mode", "role", "stage", "expected_id", "expected_text")
    return dict(**{key: job[key] for key in fields}, version=version,
                media=str(file), actual_id=identifier, actual_text=text, registered=record is not None,
                elapsed_ms=elapsed, result=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "results/picture_robustness" /
                        datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    parser.add_argument("--reuse-exports", action="store_true")
    args = parser.parse_args()
    baseline, out = args.baseline.resolve(), args.output.resolve()
    out.mkdir(parents=True, exist_ok=args.reuse_exports)
    print(out, flush=True)
    evidence = json.loads((baseline / "evidence.json").read_text(encoding="utf-8"))
    cases = [case for case in evidence["trials"] if case["mode"] == "picture"]
    old_db = Registry(baseline / "registry.sqlite3")
    new_db = Registry(out / "registry.sqlite3")
    outputs, comparisons, diagnostics = {}, [], []
    for source in evidence["sources"]:
        sample = source["sample"]
        group = [case for case in cases if case["sample"] == sample]
        marked = {case["stage"]: case for case in group if case["role"] == "marked"}
        control = next(baseline / case["media"] for case in group
                       if case["role"] == "control" and case["stage"] == "before")
        folder = out / sample
        truth = marked["before"]
        exported = folder / "export.mp4"
        after = folder / "marked_transcoded.mp4"
        if not args.reuse_exports:
            folder.mkdir()
            register_export(Path(source["source"]), source["video"], folder, new_db,
                            truth["expected_id"], source["title"], "实验登记", "",
                            output_dir=folder, timeout=TIMEOUT, picture_text=truth["expected_text"],
                            formats=("mp4",))
            encode_picture(exported, after, platform=True)
        elif new_db.lookup(truth["expected_id"]) is None or not after.is_file():
            raise ValueError(f"Incomplete saved export for {sample}")
        outputs[(sample, "before")] = exported
        outputs[(sample, "after")] = after
        comparisons.append(dict(sample=sample, before=quality(control, baseline / truth["media"]),
                                after=quality(control, exported)))
        for case in marked.values():
            metrics = diagnose_v1(baseline / case["media"], case["expected_id"], case["expected_text"])
            diagnostics.append(dict(sample=sample, stage=case["stage"], **metrics))
        print(f"Prepared {sample}", flush=True)

    rows = []
    for case in cases:
        original = baseline / case["media"]
        candidate = original if case["role"] == "control" else outputs[(case["sample"], case["stage"])]
        rows.append(measure(case, original, old_db, 1))
        rows.append(measure(case, candidate, new_db, 2))
        if case["role"] == "marked" and case["stage"] == "before":
            assert picture.detect_picture(original) == (case["expected_id"], case["expected_text"])

    summary = []
    for version in (1, 2):
        for stage in ("before", "after"):
            group = [r for r in rows if r["version"] == version and r["stage"] == stage]
            marked_rows = [r for r in group if r["role"] == "marked"]
            controls = [r for r in group if r["role"] == "control"]
            summary.append(dict(version=version, stage=stage, positive=len(marked_rows), negative=len(controls),
                                correct_id=sum(r["result"] == "correct" for r in marked_rows),
                                correct_text=sum(r["actual_text"] == r["expected_text"] for r in marked_rows),
                                full_payload=sum(r["result"] == "correct" and r["actual_text"] == r["expected_text"]
                                                 for r in marked_rows),
                                wrong_id=sum(r["result"] == "wrong_id" for r in marked_rows),
                                miss=sum(r["result"] == "miss" for r in marked_rows),
                                false_positive=sum(r["result"] == "false_positive" for r in controls),
                                marked_median_ms=median(r["elapsed_ms"] for r in marked_rows),
                                control_median_ms=median(r["elapsed_ms"] for r in controls)))

    for name, data in (("trials", rows), ("summary", summary), ("v1_diagnostics", diagnostics)):
        with (out / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=data[0])
            writer.writeheader()
            writer.writerows(data)
    (out / "evidence.json").write_text(json.dumps(dict(baseline=str(baseline), summary=summary, trials=rows,
                                                      v1_diagnostics=diagnostics, quality=comparisons),
                                                  ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
