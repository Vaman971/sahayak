# 0003: Silero VAD owns turns; Sarvam streaming adapters

- Status: accepted, pending Silero eval numbers
- Date: 2026-12-26

## Context
On 5 hand-labelled clips, the energy VAD at -35 dBFS returned one segment per clip
(4 to 11 labelled). At -30 dBFS quiet clips improved, but knocks and noise stayed
merged and soft-speech recall fell to 0.786. Loudness cannot separate a knock from a voice.

## Decision
- Silero (ONNX, CPU) scores frames; our segmenter decides turn start and end.
- Saaras v4 runs with manual endpointing, so only one VAD decides.
- One Bulbul socket per reply; barge-in closes it, as the API has no cancel message.
- Browser echo cancellation is on; noise suppression and gain control stay off.
  This revises ADR 0002, because the agent's voice is speech and Silero would detect it.

## Alternatives considered
- Saaras server-side VAD: simpler, but barge-in would wait on a network round trip.
- Sarvam SDK: less code, but raw sockets let us send binary PCM and test on a mock server.

## Consequences
- Easier: knocks should no longer interrupt the agent. Evidence:

    | clip     | P     | R     | F1    | det | lab | FS | miss | FS/min | start | end   | us/fr |
    |----------|-------|-------|-------|-----|-----|----|------|--------|-------|-------|-------|
    | 01-quite | 0.994 | 0.963 | 0.978 | 6   | 6   | 0  | 0    | 0.0    | 70.0  | 500.0 | 88.6  |
    | 02-knocks | 0.975 | 0.898 | 0.935 | 4   | 4   | 0  | 0    | 0.0    | 50.0  | 700.0 | 79.3  |
    | 03-noise | 0.941 | 0.954 | 0.947 | 5   | 5   | 0  | 0    | 0.0    | 20    | 460   | 103.5 |
    | 04-soft | 0.985 | 0.923 | 0.953 | 4   | 5   | 0  | 0    | 0.0    | 40    | 560   | 120.8 |
    | 05-pauses | 0.929 | 0.966 | 0.948 | 10  | 11  | 0  | 0    | 0.0    | 40    | 600   | 79.0  |

- Harder: background human speech (TV, friends) is still speech to Silero.
- Harder: opening a socket per turn adds connection time to each reply.