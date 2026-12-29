"""Generate stage 3 WAV cases, run the blind detector and export its measurements."""
import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.audio import read_wav, write_wav
from src.watermark.cross_frame import RATE, embed_file, extract_file


def main():
    source = ROOT / "tests/assets/wavmark_example.wav"
    out = ROOT / "results/stage3_cross_frame"
    out.mkdir(parents=True, exist_ok=True)
    marked = out / "watermarked.wav"
    identifier = "MUSIC001"
    embed_file(source, marked, identifier)
    original, _ = read_wav(source, always_2d=False)
    encoded, _ = read_wav(marked, always_2d=False)
    snr = 20 * np.log10(np.linalg.norm(original) / np.linalg.norm(original - encoded))
    print(f"Full-file PCM SNR: {snr:.3f} dB")
    rows = []
    for kind, signal in [("marked", encoded), ("control", original)]:
        for start, length in [(0, len(signal)), (2193, 48000), (14829, 48000),
                              (34271, 48000), (67539, 48000), (80123, 48000),
                              (2193, 12000)]:
            clip = signal[start:start + length]
            file = out / f"{kind}_{start}_{length}.wav"
            write_wav(file, clip, RATE)
            result = extract_file(file)
            rows.append([kind, start, len(clip), f"{start / RATE:.6f}", len(clip) / RATE,
                         identifier if kind == "marked" else "", result.copyright_id or "",
                         result.packets])
    with (out / "summary.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["source", "start_sample", "samples", "start_s", "duration_s",
                         "embedded_id", "extracted_id", "valid_packets"])
        writer.writerows(rows)
    for row in rows:
        print(*row, sep=" | ")


if __name__ == "__main__":
    main()
