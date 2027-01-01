"""Match per-source PCM SNR and compare STFT with and without DTW."""
import argparse
import csv
import sys
from pathlib import Path
from time import perf_counter

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stft_comparison import transform
from src.audio import read_wav
from src.watermark import stft_spread


def signal(path):
    return read_wav(path, always_2d=False)[0].astype(float)


def snr(x, y):
    return 20 * np.log10(np.linalg.norm(x) / np.linalg.norm(x - y))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ecc", action="store_true", help="compare matched STFT with an ECC payload instead of DTW")
    parser.add_argument("--corrections", type=int, choices=range(5), default=2)
    args = parser.parse_args()
    archive = ROOT / "results/independent"
    with (archive / "trials.csv").open(encoding="utf-8-sig", newline="") as stream:
        trials = list(csv.DictReader(stream))
    if len(trials) != 84:
        raise ValueError("Expected the 84 paired independent trials")
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "trials.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["clip", "kind", "condition", "expected", "variant", "actual",
                         "method", "ms", "old_snr_db", "matched_snr_db"])
        for clip in range(6):
            source = archive / f"clip{clip}"
            folder = args.output / f"clip{clip}"
            folder.mkdir()
            original = source / "original.wav"
            x = signal(original)
            target = snr(x, signal(source / "marked.wav"))
            marked = folder / "marked.wav"
            stft_spread.embed_file(original, marked, f"MUSIC{810 + clip}", target_snr_db=target)
            achieved = snr(x, signal(marked))
            if abs(achieved - target) > 0.05:
                raise ValueError(f"PCM SNR not matched for clip {clip}")
            if args.ecc:
                ecc_dir = folder / "ecc"
                ecc_dir.mkdir()
                ecc_marked = ecc_dir / "marked.wav"
                stft_spread.embed_file(original, ecc_marked, f"MUSIC{810 + clip}",
                                       target_snr_db=target, ecc=True)
                ecc_snr = snr(x, signal(ecc_marked))
                if abs(ecc_snr - target) > 0.05:
                    raise ValueError(f"ECC PCM SNR not matched for clip {clip}")
            noise = np.random.default_rng(100 + clip).normal(size=len(x))
            noise *= np.linalg.norm(x) / np.linalg.norm(noise) / 10**0.5
            for trial in (row for row in trials if int(row["clip"]) == clip):
                case, kind = trial["condition"], trial["kind"]
                if kind == "positive":
                    wav = transform(marked, case, noise)
                else:
                    wav = original if case == "clean" else source / f"negative_{case}.wav"
                variants = [("matched", False), ("matched_ecc" if args.ecc else "matched_dtw", True)]
                for variant, alternate in variants:
                    ecc = args.ecc and alternate
                    dtw = not args.ecc and alternate
                    input_wav = transform(ecc_marked, case, noise) if ecc and kind == "positive" else wav
                    start = perf_counter()
                    result = stft_spread.extract_file(input_wav, dtw=dtw, ecc=ecc, max_errors=args.corrections)
                    elapsed = (perf_counter() - start) * 1000
                    writer.writerow([clip, kind, case, trial["expected"], variant,
                                     result.copyright_id or "", result.method, round(elapsed, 3),
                                     round(target, 4), round(ecc_snr if ecc else achieved, 4)])
                stream.flush()
            print(clip, round(target, 4), round(achieved, 4), flush=True)


if __name__ == "__main__":
    main()
