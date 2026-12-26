from functools import lru_cache
from importlib.resources import files
from typing import Any

import numpy as np
import numpy.typing as npt
import onnxruntime as ort

from voice_gateway.adapters.vad.segmenter import SegmenterConfig, SegmentingVAD
from voice_gateway.audio.pcm import pcm16_to_float32

WINDOW = 512  # samples per inference: 32ms to 16Khz (fixed by the model)
CONTEXT = 64  # samples carried over from the previos window


@lru_cache
def load_silero() -> Any:
    """One shared session per process. It is stateless, so concurrent calls can share it."""
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1  # one tiny model: more threads only add contention
    opts.inter_op_num_threads = 1
    model = files("voice_gateway.models").joinpath("silero_vad.onnx").read_bytes()
    return ort.InferenceSession(model, sess_options=opts, providers=["CPUExecutionProvider"])


class SileroClassifier:
    """Per-call state (RNN memory + leftover audio) around the shared model"""

    def __init__(self) -> None:
        self._session = load_silero()
        self._sr = np.array(16_000, dtype=np.int64)
        self.reset()

    def reset(self) -> None:
        self._state: npt.NDArray[np.float32] = np.zeros((2, 1, 128), dtype=np.float32)
        self._context: npt.NDArray[np.float32] = np.zeros(CONTEXT, dtype=np.float32)
        self._pending: npt.NDArray[np.float32] = np.zeros(0, dtype=np.float32)
        self._last = 0.0

    def score(self, frame: bytes) -> float:
        self._pending = np.concatenate([self._pending, pcm16_to_float32(frame)])
        while self._pending.size >= WINDOW:
            window, self._pending = self._pending[:WINDOW], self._pending[WINDOW:]
            x = np.concatenate([self._context, window])[np.newaxis, :]
            out, self._state = self._session.run(
                None, {"input": x, "state": self._state, "sr": self._sr}
            )
            self._context = window[-CONTEXT:]
            self._last = float(out[0, 0])
        return self._last  # 20ms frame, 32 ms window: hold the score in between


def silero_vad(config: SegmenterConfig | None = None) -> SegmentingVAD:
    return SegmentingVAD(SileroClassifier(), config or SegmenterConfig())
