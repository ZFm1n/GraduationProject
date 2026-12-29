"""Re-run both blind decoders on the exact WAV files used in the paired benchmark."""
import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.audio import read_wav
from src.watermark.cross_frame import extract_file, extract_fixed_file


def load_table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def save_table(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def main():
    source = ROOT / "results/paired_benchmark"
    out = ROOT / "results/adaptive_clock"
    out.mkdir(exist_ok=True, parents=True)
    trials = []
    quality = {}
    for prior in load_table(source / "trials.csv"):
        if prior["algorithm"] != "cross_frame":
            continue
        name, case = prior["source"], prior["condition"]
        folder = source / name
        if name not in quality:
            x, _ = read_wav(folder / "control.wav")
            y, _ = read_wav(folder / "cross_frame.wav")
            x, y = x.astype(float), y.astype(float)
            quality[name] = 20 * np.log10(np.linalg.norm(x) / np.linalg.norm(x - y))
        suffix = ".wav" if case == "clean" else f"_{case}.wav"
        row = dict(source=name, condition=case, expected=prior["expected"], snr_db=quality[name])
        for label, extract in [("before", extract_fixed_file), ("after", extract_file)]:
            positive = extract(folder / ("cross_frame" + suffix))
            negative = extract(folder / ("control" + suffix))
            row[label + "_id"] = positive.copyright_id or ""
            row[label + "_success"] = int(positive.copyright_id == prior["expected"])
            row[label + "_false_id"] = negative.copyright_id or ""
            row[label + "_method"] = positive.method
        if row["before_id"] != prior["recovered"] or bool(row["before_false_id"]) != bool(int(prior["false_detection"])):
            raise ValueError(f"Fixed decoder disagrees with archived trial: {name} {case}")
        trials.append(row)
    if len({(r["source"], r["condition"]) for r in trials}) != 24 or len(trials) != 24:
        raise ValueError("Expected 24 distinct archived source/condition pairs")
    save_table(out / "trials.csv", trials)
    summary = []
    for case in [*dict.fromkeys(r["condition"] for r in trials), "all"]:
        rows = [r for r in trials if r["condition"] == case or case == "all"]
        item = dict(condition=case, n=len(rows))
        for label in ("before", "after"):
            item[label + "_success"] = sum(r[label + "_success"] for r in rows)
            item[label + "_fp"] = sum(bool(r[label + "_false_id"]) for r in rows)
            item[label + "_mean_snr_db"] = np.mean([r["snr_db"] for r in rows])
        summary.append(item)
        print(item, flush=True)
    save_table(out / "summary.csv", summary)


if __name__ == "__main__":
    main()
