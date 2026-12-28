// Connects the call to the page.
import { loudness } from "./audio.js";
import { startCall } from "./call.js";
import { interrupted, newConversation, say } from "./chat.js";
import { $, log } from "./dom.js";
import { setLevel, setOrb } from "./orb.js";
import { callEnded, clearTrip, currentCard, updateTrip } from "./trip/view.js";

const LABELS = {
  idle: "Tap the mic to start",
  connecting: "Connecting…",
  listening: "Listening",
  user_speaking: "I'm hearing you",
  thinking: "Thinking…",
  speaking: "Speaking",
};

let call = null;
let state = "idle";
let turn = 0; // the turn the agent is answering
let finished = false; // the server sent its summary, so a rough close is not an error
let notice = ""; // why the server ended or refused the call

function setState(next) {
  state = next;
  setOrb(next);
  $("state").textContent = LABELS[next] ?? next;
}

function setButton(live) {
  $("call-label").textContent = live ? "End call" : "Start talking";
  $("dock-note").textContent = live ? "Interrupt anytime!" : "Speak in any language you like";
  $("call").classList.toggle("live", live);
  $("call").disabled = false;
  $("new-trip").disabled = live; // the server holds the card during a call
}

const handlers = {
  ready(msg) {
    log(`ready call_id=${msg.call_id}`);
    setState("listening");
    setButton(true);
  },
  state(msg) {
    turn = msg.turn_id;
    setState(msg.state);
  },
  language(msg) {
    $("language").hidden = false;
    $("language").textContent = msg.name;
  },
  transcript(msg) {
    say("you", msg.turn_id, msg.text);
    log(`you[${msg.turn_id}]: ${msg.text}`);
  },
  agent_text(msg) {
    say("agent", msg.turn_id, msg.text);
    log(`agent[${msg.turn_id}]: ${msg.text}`);
  },
  clear() {
    interrupted(turn);
    log("— barge-in: playback cleared");
  },
  plan(msg) {
    updateTrip(msg);
    const { trip, days, sources } = msg.card;
    const count = days.map((d) => d.activities.length).join("/") || "-";
    const spend = msg.spend.days.map((d) => d.total).join("/") || "-";
    log(`trip ${msg.status}: ${trip.destination || "-"}, ${trip.num_days} days, budget ${trip.budget_inr} ${trip.budget_scope}, activities ${count}, spend ${spend}, ${sources.length} sources`);
  },
  latency: (m) => log(`latency[${m.turn_id}] asr ${m.asr_ms} · llm ${m.llm_ms} · tts ${m.tts_ms} · total ${m.total_ms} ms (+${m.endpoint_ms} endpoint)`),
  summary(msg) {
    finished = true;
    log(JSON.stringify(msg));
  },
  error(msg) {
    notice = msg.message;
    log(`error ${msg.code}: ${msg.message}`);
  },
};

function ended(message) {
  call = null;
  setState("idle");
  setButton(false);
  $("language").hidden = true;
  callEnded();
  if (message) $("state").textContent = message;
  notice = "";
}

async function start() {
  $("call").disabled = true;
  setState("connecting");
  finished = false;
  newConversation();
  try {
    call = await startCall({
      mode: $("mode").value,
      card: currentCard(),
      echoCancellation: $("dsp").checked,
      on: {
        message: (msg) => (handlers[msg.type] ?? ((m) => log(JSON.stringify(m))))(msg),
        heard: (buffer) => ["listening", "user_speaking"].includes(state) && setLevel(loudness(buffer)),
        spoken: (buffer) => state === "speaking" && setLevel(loudness(buffer)),
        stats: (name, value) => ($(name).textContent = value),
        end(code) {
          log(`ws closed code=${code}`);
          const lost = code === 1006 && !finished ? "The connection was lost. Please try again" : "";
          ended(notice || lost);
        },
      },
    });
  } catch (err) {
    log(`error: ${err}`);
    ended(err.name === "NotAllowedError"
      ? "Please allow the microphone, then try again"
      : "Could not start the call. Please try again");
  }
}

$("call").onclick = () => {
  if (!call) return start();
  $("call").disabled = true;
  call.stop();
};
$("new-trip").onclick = clearTrip;
$("dsp").checked = true; // the agent speaks: cancel its echo by default
setOrb("idle");
