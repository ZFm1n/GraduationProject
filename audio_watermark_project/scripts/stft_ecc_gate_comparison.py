"""Compare two-bit BCH decoder gates on archived positive and control WAVs."""
import argparse
import csv
import hashlib
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.watermark.stft_spread import extract_file

VARIANTS = (
    ("baseline", 13, 6),
    ("sync12", 12, 6),
    ("weak14", 13, 14),
    ("both", 12, 14),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    independent = ROOT / "results/independent"
    with (args.archive / "trials.csv").open(encoding="utf-8-sig", newline="") as stream:
        records = [r for r in csv.DictReader(stream) if r["variant"] == "matched_ecc"]
    if len({(r["clip"], r["kind"], r["condition"]) for r in records}) != 84 or len(records) != 84:
        raise ValueError("Expected the complete 84-file BCH experiment")
    args.output.mkdir(parents=True, exist_ok=True)
    columns = ["clip", "kind", "condition", "expected", "actual", "method", "variant",
               "sync_required_for_two_errors", "weak_symbols", "ms", "embedded_snr_db",
               "file_sha256"]
    with (args.output / "trials.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        for index, row in enumerate(records):
            clip, kind, case = row["clip"], row["kind"], row["condition"]
            if kind == "positive":
                audio = args.archive / f"clip{clip}" / "ecc" / ("marked.wav" if case == "clean" else f"{case}.wav")
            else:
                audio = independent / f"clip{clip}" / ("original.wav" if case == "clean" else f"negative_{case}.wav")
            digest = hashlib.sha256(audio.read_bytes()).hexdigest()
            # Rotate variant order to distribute warm-cache effects.
            offset = index % len(VARIANTS)
            for name, sync, count in VARIANTS[offset:] + VARIANTS[:offset]:
                start = perf_counter()
                result = extract_file(audio, ecc=True, max_errors=2,
                                      weak_symbols=count, full_correction_sync=sync)
                elapsed = (perf_counter() - start) * 1000
                actual = result.copyright_id or ""
                if name == "baseline" and actual != row["actual"]:
                    raise ValueError(f"Baseline differs from archived result for {audio}")
                writer.writerow([clip, kind, case, row["expected"], actual, result.method,
                                 name, sync, count, round(elapsed, 3),
                                 row["matched_snr_db"] if kind == "positive" else "", digest])
            stream.flush()
            if index % 14 == 13:
                print(f"{index + 1}/84", flush=True)


if __name__ == "__main__":
    main()
