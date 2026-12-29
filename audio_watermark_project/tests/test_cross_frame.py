from pathlib import Path

import numpy as np
import pytest

from src.audio import read_wav, write_wav
from src.watermark.cross_frame import FRAME, PACKET, RATE, embed_file, extract_file


@pytest.mark.parametrize("identifier", ["MUSIC000", "MUSIC042", "MUSIC999"])
def test_blind_recovery_and_controls(tmp_path: Path, identifier):
    source = tmp_path / "source.wav"
    marked = tmp_path / "marked.wav"
    clip = tmp_path / "clip.wav"
    audio = np.random.default_rng(35).normal(0, 0.12, FRAME * PACKET * 3)
    write_wav(source, audio, RATE)
    assert extract_file(source).copyright_id is None
    embed_file(source, marked, identifier)
    encoded, _ = read_wav(marked, always_2d=False)
    write_wav(clip, encoded[1237:-831], RATE)
    assert extract_file(clip).copyright_id == identifier
    write_wav(clip, encoded[:FRAME * PACKET - 1], RATE)
    assert extract_file(clip).copyright_id is None
    # Flip one entire payload symbol. Its checksum should reject this packet.
    packet = encoded[:FRAME * PACKET].copy()
    packet[20 * FRAME:21 * FRAME] *= -1
    write_wav(clip, packet, RATE)
    assert extract_file(clip).copyright_id is None
@pytest.mark.parametrize("speed", ["0.97", "1.03"])
def test_adaptive_clock_on_unseen_tone(tmp_path: Path, speed):
    from src.video import run_ffmpeg

    time = np.arange(5 * RATE) / RATE
    tone = 0.24 * np.sin(2 * np.pi * 321 * time) + 0.08 * np.sin(2 * np.pi * 734 * time)
    source = tmp_path / "source.wav"
    marked = tmp_path / "marked.wav"
    changed = tmp_path / "changed.wav"
    write_wav(source, tone, RATE)
    embed_file(source, marked, "MUSIC783")
    for path, expected in [(marked, "MUSIC783"), (source, None)]:
        run_ffmpeg(["-i", path, "-af", f"atempo={speed}", changed])
        assert extract_file(changed).copyright_id == expected
