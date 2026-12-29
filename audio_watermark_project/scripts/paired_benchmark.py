"""Paired benchmark of unchanged stage 2/3 detectors on local audio clips."""
import csv
import hashlib
import os
import random
import sys
from itertools import groupby
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.audio import read_wav, write_wav
from src.video import run_ffmpeg
from src.watermark import WavMarkBaseline, cross_frame

RATE = 16000
MEDIA = Path(os.environ.get("WINDIR", "C:/Windows")) / "Media"
SOURCES = {
    "example": ROOT / "tests/assets/wavmark_example.wav",
    "Alarm01": MEDIA / "Alarm01.wav",
    "Alarm05": MEDIA / "Alarm05.wav",
    "Ring03": MEDIA / "Ring03.wav",
}
OUT = ROOT / "results/paired_benchmark"
CASES = ("clean", "mp3_128k", "tempo_095", "tempo_105", "crop_3s", "mix_10dB")


def signal(path):
    return read_wav(path, always_2d=False)[0].astype(float)


def prepare(source, path):
    run_ffmpeg(["-i", source, "-t", "4", "-ar", str(RATE), "-ac", "1", path])
    audio = signal(path)
    if len(audio) != 4 * RATE or np.max(np.abs(audio)) == 0:
        raise ValueError(f"Expected four seconds of non-silent audio: {source}")
    write_wav(path, 0.65 * audio / np.max(np.abs(audio)), RATE)
    return signal(path)


def transform(path, case, added):
    if case == "clean":
        return path
    target = path.with_name(f"{path.stem}_{case}.wav")
    if case == "mp3_128k":
        mp3 = target.with_suffix(".mp3")
        run_ffmpeg(["-i", path, "-c:a", "libmp3lame", "-b:a", "128k", mp3])
        run_ffmpeg(["-i", mp3, target])
    elif case.startswith("tempo"):
        factor = {"tempo_095": "0.95", "tempo_105": "1.05"}[case]
        run_ffmpeg(["-i", path, "-af", f"atempo={factor}", target])
    else:
        audio = signal(path)
        processed = audio[2193:2193 + 3 * RATE] if case == "crop_3s" else audio + added
        write_wav(target, processed, RATE)
    return target


def save_table(name, rows):
    with (OUT / name).open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    random.seed(27)
    np.random.seed(27)
    torch.manual_seed(27)
    torch.set_num_threads(4)
    model = WavMarkBaseline(device="cpu")
    OUT.mkdir(parents=True, exist_ok=True)
    background_path = MEDIA / "Ring08.wav"
    background = prepare(background_path, OUT / "background.wav")
    manifest = []
    for key, path in {**SOURCES, "mix_background": background_path}.items():
        manifest.append(dict(source=key, filename=path.name,
                             sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    save_table("sources.csv", manifest)
    trials, quality = [], []
    for index, (name, source) in enumerate(SOURCES.items()):
        folder = OUT / name
        folder.mkdir(exist_ok=True)
        control = folder / "control.wav"
        x = prepare(source, control)
        identifier = f"MUSIC{index + 1:03}"
        added = background * (np.linalg.norm(x) / np.linalg.norm(background) / 10**0.5)
        controls = {case: transform(control, case, added) for case in CASES}
        for algorithm, detector in [("cross_frame", cross_frame), ("wavmark", model)]:
            marked = folder / f"{algorithm}.wav"
            detector.embed_file(control, marked, identifier)
            error = np.linalg.norm(x - signal(marked))
            snr = 20 * np.log10(np.linalg.norm(x) / error) if error else np.inf
            quality.append(dict(source=name, algorithm=algorithm, snr_db=snr))
            extract = cross_frame.extract_fixed_file if algorithm == "cross_frame" else detector.extract_file
            for case in CASES:
                positive = extract(transform(marked, case, added))
                negative = extract(controls[case])
                fp = negative.detected if algorithm == "wavmark" else negative.copyright_id is not None
                trials.append(dict(source=name, algorithm=algorithm, condition=case,
                                   expected=identifier, recovered=positive.copyright_id or "",
                                   positive_status=getattr(positive, "status", "") or
                                   ("extracted" if positive.copyright_id else "not_detected"),
                                   success=int(positive.copyright_id == identifier),
                                   false_detection=int(fp), false_id=negative.copyright_id or ""))
                save_table("trials.csv", trials)
                print(name, algorithm, case, trials[-1]["success"], flush=True)
        save_table("quality.csv", quality)
    groups = sorted(trials, key=lambda r: (r["condition"], r["algorithm"]))
    summary = []
    for (case, algorithm), items in groupby(groups, key=lambda r: (r["condition"], r["algorithm"])):
        rows = list(items)
        summary.append(dict(condition=case, algorithm=algorithm, n=len(rows),
                            recovered=sum(r["success"] for r in rows),
                            false_detections=sum(r["false_detection"] for r in rows)))
    save_table("summary.csv", summary)


if __name__ == "__main__":
    main()
