import argparse
import json
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from voice_gateway.adapters.vad.energy import energy_vad
from voice_gateway.adapters.vad.segmenter import SegmenterConfig, SegmentingVAD
from voice_gateway.adapters.vad.silero import silero_vad
from voice_gateway.ports.vad import VadEvent

from sahayak_evals.labels import (
    Segment,
    load_audacity_lables,
    read_wav_frames,
    to_frame_mask,
    to_frame_segments,
)
from sahayak_evals.metrics import frame_prf, segment_report

RESULTS_DIR = Path("evals/results/vad")


def build_vad(args: argparse.Namespace) -> SegmentingVAD:
    if args.classifier == "silero":
        return silero_vad(
            SegmenterConfig(
                on_threshold=args.on, off_threshold=args.on - 0.15, end_frames=args.end_frames
            )
        )
    return energy_vad(args.threshold, SegmenterConfig(end_frames=args.end_frames))


def run_clip(wav: Path, args: argparse.Namespace) -> dict[str, object]:
    frames = read_wav_frames(wav)
    vad = build_vad(args)
    scores: list[float] = []
    detected: list[Segment] = []
    start: int | None = None

    t0 = time.perf_counter()
    for i, frame in enumerate(frames):
        r = vad.process(frame)
        scores.append(vad.last_score)
        if r.event is VadEvent.SPEECH_START:
            start = i
        elif r.event is VadEvent.SPEECH_END and start is not None:
            detected.append((start, i))
            start = None

    cpu_us = (
        (time.perf_counter() - t0) / max(len(frames), 1) * 1e6
    )  # measuring cpu speed, for a 20ms frame it should be around 10-50 micro sec.

    # if the file ends, while speaker was mid-sentence
    if start is not None:
        detected.append((start, len(frames)))

    truth = to_frame_segments(load_audacity_lables(wav.with_suffix(".labels.txt")))
    truth_mask = to_frame_mask(truth, len(frames))
    minutes = len(frames) * 0.02 / 60

    frame_metrics = frame_prf([s >= vad.config.on_threshold for s in scores], truth_mask)
    seg = segment_report(detected, truth)

    return {
        "clip": wav.stem,
        "seconds": round(len(frames) * 0.02, 1),
        "frame": asdict(frame_metrics),
        "segments": asdict(seg),
        "false_starts_per_min": round(seg.false_starts / minutes, 2) if minutes else 0.0,
        "cpu_us_per_frame": round(cpu_us, 1),
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Evaluate a VAD agaist hand-labelled clips")
    p.add_argument("data_dir", type=Path)
    p.add_argument("--classifier", default="energy", choices=["energy", "silero"])
    p.add_argument("--on", type=float, default=0.5, help="silero start threshold")
    p.add_argument("--threshold", type=float, default=-35.0)
    p.add_argument("--end-frames", type=int, default=25)
    p.add_argument("--name", default=None, help="label for this run in the results file")
    p.add_argument("--min-f1", type=float, default=0.0, help="fail if any clip scores lower")
    p.add_argument("--max-false-starts", type=int, default=10**6, help="allowed per clip")
    args = p.parse_args()

    wavs = sorted(w for w in args.data_dir.glob("*.wav") if w.with_suffix(".labels.txt").exists())
    if not wavs:
        raise SystemExit(f"no labelled clips in {args.data_dir}")

    rows = [run_clip(w, args) for w in wavs]
    header = (
        f"{'clip':<12}{'P':>7}{'R':>7}{'F1':>7}{'det':>5}{'lab':>5}{'FS':>4}"
        f"{'miss':>6}{'FS/min':>8}{'start':>8}{'end':>8}{'us/fr':>8}"
    )
    print(header)
    print("-" * len(header))

    failures: list[str] = []
    for r in rows:
        f, s = r["frame"], r["segments"]
        assert isinstance(f, dict) and isinstance(s, dict)
        if f["f1"] < args.min_f1 or s["false_starts"] > args.max_false_starts:
            failures.append(str(r["clip"]))
        print(
            f"{r['clip']!s:<12}{f['precision']:>7}{f['recall']:>7}{f['f1']:>7}"
            f"{s['detected']:>5}{s['labelled']:>5}{s['false_starts']:>4}{s['missed']:>6}"
            f"{r['false_starts_per_min']!s:>8}{s['start_delay_ms']!s:>8}{s['end_delay_ms']!s:>8}"
            f"{r['cpu_us_per_frame']!s:>8}"
        )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%MSZ")
    name = args.name or f"{args.classifier}{args.threshold:+.0f}-end{args.end_frames}"
    out = RESULTS_DIR / f"{stamp}-{name}.json"
    out.write_text(
        json.dumps(
            {"config": vars(args) | {"data_dir": str(args.data_dir)}, "clips": rows}, indent=2
        )
    )
    print(f"\nsaved {out}")
    if failures:
        raise SystemExit(f"VAD regression on: {', '.join(failures)}")  # exit code 1 fails CI


if __name__ == "__main__":
    main()
