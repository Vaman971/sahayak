import numpy as np
from voice_gateway.adapters.vad.silero import silero_vad
from voice_gateway.audio.pcm import float32_to_pcm16


def test_loud_knocks_do_not_start_speech() -> None:
    """The bracelet test: an energy VAD fires on these, Silero must not."""
    x = np.random.default_rng(0).normal(0, 0.003, 16_000 * 4)
    n = np.arange(1_600)
    for k in range(6):
        at = 8_000 + k * 8_000
        x[at : at + 1_600] += 0.5 * np.exp(-n / 160) * np.sin(2 * np.pi * 2_500 * n / 16_000)
    pcm = float32_to_pcm16(x.astype(np.float32))
    vad = silero_vad()
    assert all(vad.process(pcm[i : i + 640]).event is None for i in range(0, len(pcm), 640))
