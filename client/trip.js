// Renders the trip card. textContent only: model and web text is never treated as HTML.
const $ = (id) => document.getElementById(id);
const STORE = "sahayak.card.v3"; // change the number whenever the card's shape changes
const SCOPES = {
  per_person_per_day: "per person per day",
  per_person_total: "per person",
  group_total: "for the group",
};
const rupees = (n) => `₹${n.toLocaleString("en-IN")}`;
const ticked = new Set(); // survives re-renders, so an update never unticks the caller's boxes
let seen = new Set();
let card = null;

try {
  card = JSON.parse(localStorage.getItem(STORE));
} catch { /* storage blocked: the card just lasts until reload */ }

export const currentCard = () => card;

function save() {
  try {
    if (card) localStorage.setItem(STORE, JSON.stringify(card));
    else localStorage.removeItem(STORE);
  } catch { /* same as above */ }
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function link(text, url, label) {
  const a = el("a", "", text);
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  a.setAttribute("aria-label", label);
  return a;
}

function tickbox(name) {
  const label = el("label");
  const box = el("input");
  box.type = "checkbox";
  box.checked = ticked.has(name);
  box.onchange = () => (box.checked ? ticked.add(name) : ticked.delete(name));
  label.append(box, el("span", "", name));
  return label;
}

function activity(a, sources) {
  const li = el("li");
  li.append(tickbox(a.name));
  const notes = el("p", "notes");
  notes.append(el("b", "", a.time));
  if (a.cost_inr > 0) notes.append(` · about ${rupees(a.cost_inr)} per person`);
  if (a.tip) notes.append(` · ${a.tip}`);
  const source = sources[a.source - 1];
  if (source && /^https?:\/\//.test(source.url)) {
    notes.append(" · ", link("source", source.url, `Source for ${a.name}: ${source.title}`));
  }
  li.append(notes);
  return li;
}

function packItem(name) {
  const li = el("li", "pack");
  const shop = `https://www.amazon.in/s?k=${encodeURIComponent(name)}`;
  li.append(tickbox(name), link("shop", shop, `Shop for ${name}`));
  return li;
}

const STATUS = {
  writing: (t) => `Finding real places in ${t.destination}…`,
  failed: () => "The plan could not update. Say “plan phir se banao” to try again.",
};

export function renderTrip(next, status = "ready") {
  card = next;
  save();
  const trip = card?.trip;
  const has = Boolean(trip?.destination);
  $("empty").hidden = has;
  $("card").hidden = !has;
  if (!has) return;

  const n = trip.num_days;
  $("title").textContent = n ? `${trip.destination}, ${n} ${n === 1 ? "day" : "days"}` : trip.destination;
  $("status").textContent = STATUS[status]?.(trip) ?? "";
  $("status").dataset.status = status;
  $("days").classList.toggle("old", status === "writing"); // the plan being replaced

  const chips = [...trip.preferences];
  if (trip.budget_inr > 0) {
    chips.unshift(`Budget ${rupees(trip.budget_inr)} ${SCOPES[trip.budget_scope] ?? ""}`.trim());
  }
  if (trip.travellers > 0) {
    chips.unshift(`${trip.travellers} ${trip.travellers === 1 ? "traveller" : "travellers"}`);
  }
  $("chips").replaceChildren(...chips.map((c) => el("span", "", c)));

  const now = new Set();
  const fresh = (key, li) => {
    now.add(key);
    if (!seen.has(key)) li.classList.add("fresh");
    return li;
  };
  $("days").replaceChildren(...card.days.map((d) => {
    const li = el("li");
    const ul = el("ul");
    ul.append(...d.activities.map((a) => fresh(`${d.day}${a.name}`, activity(a, card.sources))));
    li.append(el("h3", "", `Day ${d.day}: ${d.area}`), ul);
    return li;
  }));
  $("packing-box").hidden = card.packing.length === 0;
  $("packing").replaceChildren(...card.packing.map((p) => fresh(`pack${p}`, packItem(p))));
  seen = now;
}

export function clearTrip() {
  ticked.clear();
  seen = new Set();
  renderTrip(null);
}