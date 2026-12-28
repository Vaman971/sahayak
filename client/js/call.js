// One voice call: the socket and its messages. The page listens through `on`.
import { FRAME_MS, SAMPLE_RATE, openAudio } from "./audio.js";

// "make client" serves the page on 5173; in production page and gateway share one origin.
const WS_URL = location.port === "5173"
  ? "ws://localhost:8000/v1/calls/ws"
  : `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/v1/calls/ws`;

/**
 * `on.message(msg)` gets every JSON message, `on.heard(buffer)` and `on.spoken(buffer)` the audio
 * of each side, `on.stats(name, value)` the numbers for Call details, `on.end(code)` the end.
 */
export async function startCall({ mode, card, echoCancellation, on }) {
  const audio = await openAudio({
    echoCancellation,
    onStats: (s) => {
      on.stats("underruns", s.underruns);
      on.stats("buf", s.bufferMs.toFixed(0));
      on.stats("minbuf", s.minBufferMs === null ? "–" : s.minBufferMs.toFixed(0));
    },
  });
  const ws = new WebSocket(WS_URL);
  ws.binaryType = "arraybuffer";
  const send = (msg) => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify(msg));
  const timers = [];
  let lastFrame = 0;
  let maxGap = 0;

  function ready() {
    audio.onFrame((buffer) => {
      const now = performance.now();
      if (lastFrame) maxGap = Math.max(maxGap, now - lastFrame);
      lastFrame = now;
      on.heard(buffer);
      if (ws.readyState === WebSocket.OPEN) ws.send(buffer);
    });
    timers.push(
      setInterval(() => send({ type: "ping", t: performance.now() }), 2000),
      setInterval(() => {
        on.stats("capgap", maxGap.toFixed(1));
        maxGap = 0;
      }, 1000),
    );
  }

  ws.onopen = () => send({
    type: "start", sample_rate: SAMPLE_RATE, encoding: "pcm_s16le", frame_ms: FRAME_MS, mode, card,
  });
  ws.onmessage = ({ data }) => {
    if (typeof data !== "string") {
      on.spoken(data);
      audio.play(data);
      return;
    }
    const msg = JSON.parse(data);
    if (msg.type === "pong") return on.stats("rtt", (performance.now() - msg.t).toFixed(1));
    if (msg.type === "ready") ready();
    if (msg.type === "clear") audio.clear();
    on.message(msg);
  };
  ws.onclose = ({ code }) => {
    timers.forEach(clearInterval);
    audio.close();
    on.end(code);
  };

  return { stop: () => send({ type: "stop" }) };
}
