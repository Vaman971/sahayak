import wave
from pathlib import Path

from voice_gateway.audio.format import PCM16_16K_MONO, AudioFormat

Segment = tuple[int, int]  # [start, end) in frame indices, you know what i mean :p


def load_audacity_lables(path: Path) -> list[tuple[float, float]]:
    """Reads Audio label expects: 'start<TAB>end<TAB>text' per line, in seconds."""
    regions: list[tuple[float, float]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split("\t")

        if len(parts) < 2 or parts[0].startswith("\\"):  # '\' lines are spectral data
            continue
        start, end = float(parts[0]), float(parts[1])
        if end > start:  # points labels (start = end) are ignored
            regions.append((start, end))

    return sorted(regions)


def to_frame_segments(regions: list[tuple[float, float]], frame_ms: int = 20) -> list[Segment]:
    fs = frame_ms / 1000  # cuz its in ms
    return [(round(s / fs), round(e / fs)) for s, e in regions]


def to_frame_mask(segments: list[Segment], n_frames: int) -> list[bool]:
    mask = [False] * n_frames
    for s, e in segments:
        for i in range(max(0, s), min(n_frames, e)):
            mask[i] = True

    return mask


def read_wav_frames(path: Path, fmt: AudioFormat = PCM16_16K_MONO) -> list[bytes]:
    with wave.open(str(path), "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (
            fmt.sample_rate,
            fmt.channels,
            fmt.sample_width,
        ):
            raise ValueError(f"{path.name}: expected 16Khz mono 16-bit PCM")

        data = w.readframes(w.getnframes())
    n = len(data) // fmt.frame_bytes
    return [data[i * fmt.frame_bytes : (i + 1) * fmt.frame_bytes] for i in range(n)]
