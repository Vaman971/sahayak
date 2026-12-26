from dataclasses import dataclass
from statistics import median

from sahayak_evals.labels import Segment


def overlap(a: Segment, b: Segment) -> bool:
    return a[0] < b[1] and b[0] < a[1]


@dataclass(frozen=True, slots=True)
class PRF:
    precision: float
    recall: float
    f1: float


@dataclass(frozen=True, slots=True)
class SegmentReport:
    detected: int
    labelled: int
    false_starts: int  # detected segments touching no labelled speech
    missed: int  # labelled segments no detection touched
    start_delay_ms: float | None  # median: detection time minus true start
    end_delay_ms: float | None  # median: detection time minus true end


def frame_prf(pred: list[bool], truth: list[bool]) -> PRF:
    tp = sum(p and t for p, t in zip(pred, truth, strict=True))  # true positive
    fp = sum(
        p and not t for p, t in zip(pred, truth, strict=True)
    )  # false positive, You said silence/noise, but the VAD said "speech"
    # (e.g., it got fooled by a table knock or fan).
    fn = sum(
        t and not p for p, t in zip(pred, truth, strict=True)
    )  # false negative, you said speeech, VAD said silence

    precision = tp / (tp + fp) if tp + fp else 0.0  # no. of VAD detected speech/ total speech
    recall = tp / (tp + fn) if tp + fn else 0.0  # out of all the real speech, how many VAD caught.
    f1 = (
        2 * precision * recall / (precision + recall) if precision + recall else 0.0
    )  # harmonic mean balancing both precision and recall
    return PRF(round(precision, 3), round(recall, 3), round(f1, 3))


def segment_report(
    detected: list[Segment], truth: list[Segment], frame_ms: int = 20
) -> SegmentReport:
    false_starts = sum(
        1 for d in detected if not any(overlap(d, t) for t in truth)
    )  # detected segments which dont overlap real speech, (eg. keyboard click)
    missed = 0  # real speeches VAD slept through
    starts: list[float] = []
    ends: list[float] = []
    for t in truth:
        hits = [d for d in detected if overlap(d, t)]
        if not hits:
            missed += 1
            continue
        starts.append((min(h[0] for h in hits) - t[0]) * frame_ms)
        ends.append((max(h[1] for h in hits) - t[1]) * frame_ms)

    return SegmentReport(
        detected=len(detected),
        labelled=len(truth),
        false_starts=false_starts,
        missed=missed,
        start_delay_ms=median(starts) if starts else None,
        end_delay_ms=median(ends) if ends else None,
    )
