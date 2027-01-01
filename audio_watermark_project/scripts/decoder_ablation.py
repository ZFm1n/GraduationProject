"""Paired decoder ablation on the archived independent and regression WAVs."""
import csv
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.watermark.copyright_id import encode_copyright_id
from src.watermark.cross_frame import _read, _fixed_detection
from src.watermark.frame_clock import DecoderTrace, adaptive_ids


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def save_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def inputs():
    independent = ROOT / "results/independent"
    for row in read_csv(independent / "trials.csv"):
        case, kind = row["condition"], row["kind"]
        filename = f"{kind}_{case}.wav"
        if case == "clean":
            filename = "marked.wav" if kind == "positive" else "original.wav"
        yield "independent", row["clip"], kind, case, row["expected"], row["actual"], independent / f"clip{row['clip']}" / filename
    archive = ROOT / "results/paired_benchmark"
    for row in read_csv(ROOT / "results/adaptive_clock/trials.csv"):
        condition = row["condition"]
        suffix = "" if condition == "clean" else "_" + condition
        for kind, base, expected, prior in (
            ("positive", "cross_frame", row["expected"], row["after_id"]),
            ("negative", "control", "", row["after_false_id"]),
        ):
            yield "regression", row["source"], kind, condition, expected, prior, archive / row["source"] / f"{base}{suffix}.wav"


def main():
    out = ROOT / "results/decoder_ablation" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    out.mkdir(parents=True)
    rows, diagnostics = [], []
    for dataset, clip, kind, case, expected, prior, path in inputs():
        start = perf_counter()
        samples = _read(path)
        fixed = _fixed_detection(samples)
        baseline_ids = {fixed.copyright_id} if fixed.copyright_id else adaptive_ids(samples)
        elapsed = (perf_counter() - start) * 1000
        baseline = next(iter(baseline_ids)) if len(baseline_ids) == 1 else ""
        assert baseline == prior, (path, baseline, prior)
        info = dict(dataset=dataset, clip=clip, kind=kind, condition=case, expected=expected)
        rows.append(dict(**info, variant="baseline", actual=baseline, ms=elapsed))
        if expected and not baseline:
            trace = DecoderTrace(encode_copyright_id(expected))
            _fixed_detection(samples, trace)
            adaptive_ids(samples, trace=trace)
            values = asdict(trace)
            del values["expected_bits"]
            diagnostics.append(dict(**info, **values))
        for variant, track, combine in (
            ("track", True, False), ("combine", False, True), ("both", True, True)
        ):
            # Evaluate each modification as an added fallback after the old detector.
            start = perf_counter()
            actual = baseline
            if not baseline_ids:
                candidates = adaptive_ids(samples, track=track, combine=combine)
                actual = next(iter(candidates)) if len(candidates) == 1 else ""
            extra = 0 if baseline_ids else (perf_counter() - start) * 1000
            rows.append(dict(**info, variant=variant, actual=actual, ms=elapsed + extra))
        print(dataset, clip, kind, case, flush=True)
    save_csv(out / "trials.csv", rows)
    save_csv(out / "diagnostics.csv", diagnostics)
    print(out)


if __name__ == "__main__":
    main()
