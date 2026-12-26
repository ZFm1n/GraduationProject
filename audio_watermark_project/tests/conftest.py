"""pytest 公共夹具：生成可重复的确定性测试音频，不使用外部素材。"""

from __future__ import annotations

import numpy as np
import pytest


@pytest.fixture
def mono_tone() -> tuple[np.ndarray, int]:
    """0.20 秒、16 kHz、440 Hz 的单声道 float32 测试音。"""

    sample_rate = 16_000
    frame_count = int(sample_rate * 0.20)
    time_axis = np.arange(frame_count, dtype=np.float64) / sample_rate
    samples = (0.25 * np.sin(2.0 * np.pi * 440.0 * time_axis)).astype(np.float32)
    return samples.reshape(-1, 1), sample_rate
