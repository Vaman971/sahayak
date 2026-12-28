import { clearTrip, currentCard, renderTrip } from "./trip.js";

// "make client" serves the page on 5173; in production page and gateway share one origin.
const WS_URL = location.port === "5173"
  ? "ws://localhost:8000/v1/calls/ws"
  : `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/v1/calls/ws`;
const SAMPLE_RATE = 16000;
const FRAME_MS = 20;
const FRAME_SAMPLES = (SAMPLE_RATE * FRAME_MS) / 1000;
const LABELS = {
  idle: "Tap to start talking",
  connecting: "Connecting…",
  listening: "Listening…",
  user_speaking: "Sun raha hoon…",
  thinking: "Soch raha hoon…",
  speaking: "Speaking. Interrupt anytime!",
};

const $ = (id) => document.getElementById(id);
const log = (m) => {
  $("log").textContent += `${new Date().toISOString().slice(11, 23)} ${m}\n`;
  $("log").scrollTop = 1e9;
};

let ctx, ws, stream, pingTimer, gapTimer;
let state = "idle";
let lastCapture = 0;
let maxGap = 0;
let notice = ""; // why the server ended or refused the call

function setState(s) {
  state = s;
  $("orb").dataset.state = s;
  $("state").textContent = LABELS[s] ?? s;
  if (s === "idle" || s === "thinking") $("orb").style.setProperty("--level", 0);
}

function setButton(live) {
  $("call").textContent = live ? "End call" : "Start talking";
  $("call").classList.toggle("live", live);
  $("call").disabled = false;
  $("new-trip").disabled = live; // the server holds the card during a call
}

function pulse(buf) {
  const s = new Int16Array(buf);
  let sum = 0;
  for (let i = 0; i < s.length; i++) sum += (s[i] / 32768) ** 2;
  const db = 10 * Math.log10(sum / s.length + 1e-12);
  $("orb").style.setProperty("--level", Math.min(1, Math.max(0, (db + 50) / 40)).toFixed(2));
}

const bubbles = new Map(); // one bubble per speaker and turn; clauses append to it
function say(who, turn, text) {
  $("hint")?.remove();
  const key = `${who}${turn}`;
  let p = bubbles.get(key);
  if (!p) {
    p = document.createElement("p");
    p.className = `bubble ${who}`;
    bubbles.set(key, p);
    $("chat").append(p);
  }
  p.textContent += (p.textContent ? " " : "") + text;
  $("chat").scrollTop = 1e9;
  log(`${who}[${turn}]: ${text}`);
}

async function start() {
  $("call").disabled = true;
  setState("connecting");
  bubbles.clear(); // turn numbers restart with every call
  const dsp = $("dsp").checked;
  ctx = new AudioContext({ sampleRate: SAMPLE_RATE });
  await ctx.audioWorklet.addModule("./capture-worklet.js");
  await ctx.audioWorklet.addModule("./player-worklet.js");
  stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: dsp, noiseSuppression: false, autoGainControl: false },
  });
  log(`AudioContext=${ctx.sampleRate} Hz, echoCancellation=${dsp}`);

  const mic = ctx.createMediaStreamSource(stream);
  const capture = new AudioWorkletNode(ctx, "capture", {
    processorOptions: { frameSamples: FRAME_SAMPLES },
  });
  const mute = ctx.createGain();
  mute.gain.value = 0;
  mic.connect(capture).connect(mute).connect(ctx.destination);

  const player = new AudioWorkletNode(ctx, "player");
  player.connect(ctx.destination);
  player.port.onmessage = ({ data }) => {
    $("underruns").textContent = data.underruns;
    $("buf").textContent = data.bufferMs.toFixed(0);
    $("minbuf").textContent = data.minBufferMs === null ? "–" : data.minBufferMs.toFixed(0);
  };

  ws = new WebSocket(WS_URL);
  ws.binaryType = "arraybuffer";
  ws.onopen = () => ws.send(JSON.stringify({
    type: "start", sample_rate: SAMPLE_RATE, encoding: "pcm_s16le", frame_ms: FRAME_MS,
    mode: $("mode").value,
    card: currentCard(),
  }));

  let speakingTurn = 0;
  const handlers = {
    ready(msg) {
      log(`ready call_id=${msg.call_id}`);
      setState("listening");
      setButton(true);
      capture.port.onmessage = ({ data }) => {
        const now = performance.now();
        if (lastCapture) maxGap = Math.max(maxGap, now - lastCapture);
        lastCapture = now;
        if (state === "listening" || state === "user_speaking") pulse(data);
        if (ws?.readyState === WebSocket.OPEN) ws.send(data);
      };
      pingTimer = setInterval(() => {
        ws.send(JSON.stringify({ type: "ping", t: performance.now() }));
      }, 2000);
      gapTimer = setInterval(() => {
        $("capgap").textContent = maxGap.toFixed(1);
        maxGap = 0;
      }, 1000);
    },
    pong: (msg) => ($("rtt").textContent = (performance.now() - msg.t).toFixed(1)),
    clear() {
      player.port.postMessage("clear");
      bubbles.get(`agent${speakingTurn}`)?.classList.add("cut");
      log("— barge-in: playback cleared");
    },
    state: (msg) => setState(msg.state),
    transcript: (msg) => say("you", msg.turn_id, msg.text),
    agent_text(msg) {
      speakingTurn = msg.turn_id;
      say("agent", msg.turn_id, msg.text);
    },
    error(msg) {
      notice = msg.message;
      log(`error ${msg.code}: ${msg.message}`);
    },
    plan(msg) {
      renderTrip(msg.card, msg.status);
      const { trip, days, sources } = msg.card;
      log(`trip ${msg.status}: ${trip.destination || "-"}, ${trip.num_days} days, budget ${trip.budget_inr} ${trip.budget_scope}, activities ${days.map((d) => d.activities.length).join("/") || "-"}, ${sources.length} sources`);
    },
    latency: (msg) => log(`latency[${msg.turn_id}] asr ${msg.asr_ms} · llm ${msg.llm_ms} · tts ${msg.tts_ms} · total ${msg.total_ms} ms (+${msg.endpoint_ms} endpoint)`),
  };
  ws.onmessage = ({ data }) => {
    if (typeof data !== "string") {
      if (state === "speaking") pulse(data);
      player.port.postMessage(data, [data]);
      return;
    }
    const msg = JSON.parse(data);
    (handlers[msg.type] ?? (() => log(data)))(msg);
  };
  ws.onclose = (e) => {
    log(`ws closed code=${e.code}`);
    cleanup();
  };
}

function cleanup() {
  clearInterval(pingTimer);
  clearInterval(gapTimer);
  lastCapture = 0;
  maxGap = 0;
  stream?.getTracks().forEach((t) => t.stop());
  if (ctx && ctx.state !== "closed") ctx.close();
  ws = undefined;
  setState("idle");
  setButton(false);
  if (notice) $("state").textContent = notice;
  notice = "";
}

$("call").onclick = () => {
  if (ws) {
    $("call").disabled = true;
    ws.send(JSON.stringify({ type: "stop" }));
    return;
  }
  start().catch((err) => {
    log(`error: ${err}`);
    cleanup();
    $("state").textContent = err.name === "NotAllowedError"
      ? "Please allow the microphone, then try again"
      : "Could not start the call. Please try again";
  });
};
$("dsp").checked = true; // the agent speaks: cancel its echo by default
$("new-trip").onclick = clearTrip;
renderTrip(currentCard()); // bring back the trip from the last visit