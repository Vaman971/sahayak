// The conversation: one bubble per speaker and turn. Clauses append to it.
import { $, el } from "./dom.js";

const bubbles = new Map();

function add(node) {
  const chat = $("chat");
  const atEnd = chat.scrollHeight - chat.scrollTop - chat.clientHeight < 60;
  if (node) chat.append(node);
  return () => atEnd && (chat.scrollTop = chat.scrollHeight); // do not pull a reader back down
}

export function newConversation() {
  bubbles.clear(); // turn numbers restart with every call
  if ($("chat").querySelector(".bubble")) add(el("p", { className: "divider", text: "New call" }))();
}

export function say(who, turn, text) {
  $("hint")?.remove();
  const key = `${who}${turn}`;
  let bubble = bubbles.get(key);
  const follow = add(bubble ? null : (bubble = el("p", { className: `bubble ${who}` })));
  bubbles.set(key, bubble);
  bubble.textContent += (bubble.textContent ? " " : "") + text;
  follow();
}

export const interrupted = (turn) => bubbles.get(`agent${turn}`)?.classList.add("cut");
