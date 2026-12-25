from pathlib import Path

from sahayak_evals.labels import load_audacity_lables, to_frame_mask, to_frame_segments
from sahayak_evals.metrics import frame_prf, segment_report


def test_load_labels_skips_points_and_spectral_lines(tmp_path: Path) -> None:
    f = tmp_path / "x.labels.txt"
    f.write_text("1.000\t2.000\ts\n3.000\t3.000\tpoint\n\\\t100\t2000\n0.500\t0.800\ts\n")
    assert load_audacity_lables(f) == [(0.5, 0.8), (1.0, 2.0)]


def test_frame_segments_and_mask() -> None:
    segs = to_frame_segments([(0.1, 0.2)])
    assert segs == [(5, 10)]
    assert to_frame_mask(segs, 12) == [False] * 5 + [True] * 5 + [False] * 2


def test_frame_prf() -> None:
    prf = frame_prf([True, True, False, False], [True, False, True, False])
    assert (prf.precision, prf.recall, prf.f1) == (0.5, 0.5, 0.5)


def test_segment_report_counts_false_starts_misses_and_delays() -> None:
    truth = [(10, 50), (100, 150)]
    detected = [(13, 75), (200, 210)]  # late start on first, phantom later, second missed
    r = segment_report(detected, truth)
    assert r.false_starts == 1
    assert r.missed == 1
    assert r.start_delay_ms == 60  # 3 frames late
    assert r.end_delay_ms == 500  # 25 frames of hangover
