"""Run frozen STFT and BCH configurations on fresh audio with paired controls."""
import argparse
import csv
import hashlib
import os
from pathlib import Path
from time import perf_counter

import numpy as np

from stft_comparison import ROOT, transform
from stft_dtw_comparison import signal, snr
from src.audio import write_wav
from src.video import get_tool_version, run_ffmpeg
from src.watermark import cross_frame, stft_spread

CASES = ("clean", "mp3", "aac", "slow", "fast", "crop", "mix")
VARIANTS = (
    ("stft", dict()),
    ("bch", dict(ecc=True, max_errors=2, weak_symbols=6, full_correction_sync=13)),
    ("bch_relaxed", dict(ecc=True, max_errors=2, weak_symbols=14, full_correction_sync=12)),
)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(source, normalized, index):
    run_ffmpeg(["-i", source, "-af", "apad", "-ar", "16000", "-ac", "1", "-t", "8", normalized])
    samples = signal(normalized)
    peak = np.max(np.abs(samples))
    if len(samples) != 128000 or peak == 0:
        raise ValueError(f"Invalid holdout audio: {source}")
    samples *= 0.55 / peak
    if index in (2, 3):
        samples += 0.05 * np.random.default_rng(700 + index).normal(size=len(samples))
    write_wav(normalized, samples, 16000)
    return signal(normalized)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("speech_folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    media = Path(os.environ["WINDIR"]) / "Media"
    sources = [args.speech_folder / f"speech{i}.wav" for i in range(4)]
    sources.extend(media / name for name in ("Ring01.wav", "Ring06.wav", "Alarm03.wav", "Alarm06.wav"))
    used_hashes = set()
    for path in (ROOT / "results/independent/sources.csv", ROOT / "results/paired_benchmark/sources.csv"):
        with path.open(encoding="utf-8-sig", newline="") as file:
            used_hashes.update(row["sha256"] for row in csv.DictReader(file))
    args.output.joinpath("ffmpeg.txt").write_text(get_tool_version(), encoding="utf-8")
    with (args.output / "sources.csv").open("x", encoding="utf-8-sig", newline="") as source_file, \
         (args.output / "trials.csv").open("x", encoding="utf-8-sig", newline="") as trial_file:
        source_rows, trials = csv.writer(source_file), csv.writer(trial_file)
        source_rows.writerow(["clip", "source", "kind", "sha256", "reference_snr_db",
                              "stft_snr_db", "bch_snr_db"])
        trials.writerow(["clip", "kind", "condition", "variant", "expected", "actual",
                         "method", "ms", "test_sha256"])
        for index, source in enumerate(sources):
            digest = sha256(source)
            if digest in used_hashes:
                raise ValueError(f"Duplicate or previously used material: {source}")
            used_hashes.add(digest)
            folder = args.output / f"clip{index}"
            folder.mkdir()
            control = folder / "control.wav"
            x = prepare(source, control, index)
            identifier = f"MUSIC{870 + index}"
            reference = folder / "reference.wav"
            cross_frame.embed_file(control, reference, identifier)
            target = snr(x, signal(reference))
            marked = {}
            measured = {}
            for mode in ("stft", "bch"):
                location = folder / mode
                location.mkdir()
                marked[mode] = location / "marked.wav"
                stft_spread.embed_file(control, marked[mode], identifier,
                                       target_snr_db=target, ecc=mode == "bch")
                measured[mode] = snr(x, signal(marked[mode]))
                if abs(measured[mode] - target) > 0.05:
                    raise ValueError(f"SNR could not be matched for {source}")
            category = ("speech" if index < 2 else "speech_noise") if index < 4 else "system_tone"
            source_rows.writerow([index, source.name, category, digest, target, measured["stft"], measured["bch"]])
            noise = np.random.default_rng(900 + index).normal(size=len(x))
            noise *= np.linalg.norm(x) / np.linalg.norm(noise) / 10**0.5
            for case_index, case in enumerate(CASES):
                for kind in ("positive", "negative"):
                    if kind == "positive":
                        inputs = {mode: transform(wav, case, noise) for mode, wav in marked.items()}
                        expected = identifier
                    else:
                        shared = transform(control, case, noise)
                        inputs = {"stft": shared, "bch": shared}
                        expected = ""
                    offset = (index + case_index + (kind == "negative")) % 3
                    for variant, kwargs in VARIANTS[offset:] + VARIANTS[:offset]:
                        wav = inputs["stft" if variant == "stft" else "bch"]
                        start = perf_counter()
                        result = stft_spread.extract_file(wav, **kwargs)
                        time_ms = (perf_counter() - start) * 1000
                        trials.writerow([index, kind, case, variant, expected, result.copyright_id or "",
                                         result.method, round(time_ms, 3), sha256(wav)])
                trial_file.flush()
            source_file.flush()
            print(f"{index + 1}/{len(sources)}", source.name, flush=True)


if __name__ == "__main__":
    main()
