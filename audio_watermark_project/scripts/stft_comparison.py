"""Compare three decoders on the archived independent panel."""
import argparse
import csv
import json
import sys
from pathlib import Path
from time import perf_counter

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.audio import read_wav, write_wav
from src.video import extract_audio, get_tool_version, run_ffmpeg
from src.watermark import cross_frame


def transform(path, case, noise):
    target = path.with_name(f"{case}.wav")
    if case == "clean":
        return path
    if case in ("mp3", "aac"):
        codec, bitrate, suffix = ("libmp3lame", "128k", ".mp3") if case == "mp3" else ("aac", "96k", ".m4a")
        encoded = target.with_suffix(suffix)
        run_ffmpeg(["-i", path, "-c:a", codec, "-b:a", bitrate, encoded])
        return extract_audio(encoded, target, sample_rate=16000, channels=1)
    if case in ("slow", "fast"):
        speed = "0.95" if case == "slow" else "1.05"
        run_ffmpeg(["-i", path, "-af", f"atempo={speed}", target])
    else:
        x = read_wav(path, always_2d=False)[0]
        write_wav(target, x[2193:50193] if case == "crop" else x + noise, 16000)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("algorithm", choices=["old", "wavmark", "stft"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--device", default="cpu", choices=["cpu", "cuda"])
    args = parser.parse_args()
    runtime = {"device": "cpu", "ffmpeg": str(get_tool_version())}
    if args.algorithm == "wavmark":
        import torch
        from src.watermark import WavMarkBaseline

        torch.set_num_threads(4)
        torch.manual_seed(27)
        np.random.seed(27)
        runtime.update(device=args.device, torch=str(torch.__version__), threads=torch.get_num_threads())
        if args.device == "cuda":
            runtime["gpu"] = torch.cuda.get_device_name()
        model = WavMarkBaseline(device=args.device)
        model.load()
        embed, detect = model.embed_file, model.extract_file
    elif args.algorithm == "stft":
        from src.watermark import stft_spread

        embed, detect = stft_spread.embed_file, stft_spread.extract_file
    else:
        embed, detect = cross_frame.embed_file, cross_frame.extract_file

    output = args.output / args.algorithm
    output.mkdir(parents=True, exist_ok=True)
    archive = ROOT / "results/independent"
    with (archive / "trials.csv").open(encoding="utf-8-sig", newline="") as source:
        trials = list(csv.DictReader(source))
    with (output / "trials.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["clip", "kind", "condition", "expected",
                                                   "actual", "detected", "ms", "snr_db"])
        writer.writeheader()
        (output / "runtime.json").write_text(json.dumps(runtime, indent=2), encoding="utf-8")
        for clip in range(6):
            folder = archive / f"clip{clip}"
            source = folder / "original.wav"
            x = read_wav(source, always_2d=False)[0].astype(float)
            work = output / f"clip{clip}"
            work.mkdir(exist_ok=True)
            marked = work / "marked.wav"
            if args.algorithm == "old":
                marked = folder / "marked.wav"
            else:
                embed(source, marked, f"MUSIC{810 + clip}")
            y = read_wav(marked, always_2d=False)[0].astype(float)
            snr = 20 * np.log10(np.linalg.norm(x) / np.linalg.norm(x - y))
            noise = np.random.default_rng(100 + clip).normal(size=len(x))
            noise *= np.linalg.norm(x) / np.linalg.norm(noise) / 10**0.5
            for trial in (r for r in trials if int(r["clip"]) == clip):
                kind, case = trial["kind"], trial["condition"]
                if kind == "negative" or args.algorithm == "old":
                    path = (source if kind == "negative" else marked) if case == "clean" else folder / f"{kind}_{case}.wav"
                else:
                    path = transform(marked, case, noise)
                start = perf_counter()
                result = detect(path)
                elapsed = (perf_counter() - start) * 1000
                identifier = result.copyright_id or ""
                if args.algorithm == "old":
                    assert identifier == trial["actual"], path
                writer.writerow(dict(clip=clip, kind=kind, condition=case, expected=trial["expected"],
                                     actual=identifier, detected=int(getattr(result, "detected", bool(identifier))),
                                     ms=round(elapsed, 3), snr_db=round(snr, 3) if kind == "positive" else ""))
                stream.flush()
            print(args.algorithm, clip, flush=True)


if __name__ == "__main__":
    main()
