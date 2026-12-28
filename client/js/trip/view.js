// The trip card: a summary, one tab per day, and a packing tab.
import { $, el } from "../dom.js";
import { cost, dayTotal, renderSpend, rupees } from "./spend.js";
import { load, save } from "./store.js";

const SCOPES = {
  per_person_per_day: "per person per day",
  per_person_total: "per person",
  group_total: "for the group",
};
const STATUS = {
  writing: ({ destination }) => `Finding real places in ${destination}…`,
  failed: () => "The plan could not update. Ask for it again to retry.",
  stopped: () => "The call ended before this plan was ready.",
};

const ticked = new Set(); // survives re-renders, so an update never unticks the caller's boxes
let seen = new Set(); // items already shown, so only new ones light up
let current = load(); // { card, spend }
let status = "ready";
let tab = 0;

export const currentCard = () => current?.card ?? null;

function link(text, url, label) {
  return el("a", { text, href: url, target: "_blank", rel: "noopener noreferrer", "aria-label": label });
}

function tickbox(name) {
  const box = el("input", { type: "checkbox" });
  box.checked = ticked.has(name);
  box.onchange = () => (box.checked ? ticked.add(name) : ticked.delete(name));
  return el("label", {}, box, el("span", { text: name }));
}

function lightUp(key, node) {
  if (!seen.has(key)) node.classList.add("fresh");
  seen.add(key);
  return node;
}

function stop(day, a) {
  const li = el("li", { "data-time": a.time },
    el("p", { className: "when", text: a.time }),
    el("div", { className: "row" }, tickbox(a.name), cost(a.cost_inr, a.cost_quoted)));
  const source = current.card.sources[a.source - 1];
  const tip = el("p", { className: "tip", text: a.tip });
  if (source && /^https?:\/\//.test(source.url)) {
    tip.append(a.tip ? " " : "", link("Source", source.url, `Source for ${a.name}: ${source.title}`));
  }
  if (tip.childNodes.length) li.append(tip);
  return lightUp(`${day}${a.name}`, li);
}

function dayPanel(d, spend) {
  const extra = (name, inr) => el("li", { className: "row" }, el("span", { text: name }), cost(inr));
  return [
    el("h3", { text: d.area }),
    el("p", { className: "day-total", text: dayTotal(spend) }),
    el("ul", { className: "stops" }, ...d.activities.map((a) => stop(d.day, a))),
    el("ul", { className: "extras" },
      extra("Other meals and snacks", d.food_inr), extra("Getting around", d.local_travel_inr)),
    el("p", { className: "fine", text: "~ marks our rough estimate. Other prices come from the linked page." }),
  ];
}

function packingPanel(items) {
  return [
    el("h3", { text: "Pack this" }),
    el("ul", { className: "packing" }, ...items.map((name) => {
      const shop = `https://www.amazon.in/s?k=${encodeURIComponent(name)}`;
      return lightUp(`pack${name}`,
        el("li", { className: "row" }, tickbox(name), link("Shop", shop, `Shop for ${name}`)));
    })),
  ];
}

function select(index, focus = false) {
  const { card, spend } = current;
  const names = card.days.map((d) => `Day ${d.day}`);
  if (card.packing.length) names.push("Packing");
  tab = Math.max(0, Math.min(index, names.length - 1));

  const strip = $("tabs");
  const left = strip.scrollLeft;
  strip.hidden = names.length === 0;
  strip.replaceChildren(...names.map((text, i) => {
    const button = el("button", {
      text, id: `tab-${i}`, role: "tab", "aria-controls": "panel",
      "aria-selected": i === tab, tabindex: i === tab ? 0 : -1,
    });
    button.onclick = () => select(i);
    return button;
  }));
  strip.scrollLeft = left;
  const chosen = strip.children[tab];
  if (focus) chosen?.focus();
  if (chosen) { // bring a half-hidden tab into view without moving the page
    const over = chosen.offsetLeft + chosen.offsetWidth - strip.offsetLeft - strip.clientWidth;
    const under = chosen.offsetLeft - strip.offsetLeft;
    if (over > strip.scrollLeft) strip.scrollLeft = over + 12;
    else if (under < strip.scrollLeft) strip.scrollLeft = under - 12;
  }

  const panel = $("panel");
  panel.scrollTop = 0;
  panel.classList.toggle("old", status === "writing" && names.length > 0);
  if (names.length) panel.setAttribute("aria-labelledby", `tab-${tab}`);
  else panel.removeAttribute("aria-labelledby");
  if (tab < card.days.length) panel.replaceChildren(...dayPanel(card.days[tab], spend.days[tab]));
  else if (names.length) panel.replaceChildren(...packingPanel(card.packing));
  else {
    const ghosts = status === "writing" ? 6 : 0;
    panel.replaceChildren(...Array.from({ length: ghosts }, () => el("div", { className: "ghost" })));
  }
}

function render() {
  const trip = current?.card.trip;
  const has = Boolean(trip?.destination);
  $("empty").hidden = has;
  $("card").hidden = !has;
  if (!has) return;

  const n = trip.num_days;
  $("title").textContent = n ? `${trip.destination}, ${n} ${n === 1 ? "day" : "days"}` : trip.destination;
  $("status").textContent = STATUS[status]?.(trip) ?? "";
  $("status").dataset.status = status;

  const chips = [...trip.preferences];
  if (trip.budget_inr > 0) {
    chips.unshift(`Budget ${rupees(trip.budget_inr)} ${SCOPES[trip.budget_scope] ?? ""}`.trim());
  }
  if (trip.travellers > 0) {
    chips.unshift(`${trip.travellers} ${trip.travellers === 1 ? "traveller" : "travellers"}`);
  }
  $("chips").replaceChildren(...chips.map((text) => el("span", { text })));
  renderSpend(current.spend);
  select(tab);
}

export function updateTrip({ card, spend, status: next }) {
  if (card.trip.destination !== current?.card.trip.destination) tab = 0;
  current = { card, spend };
  status = next;
  save(current);
  render();
}

export function callEnded() {
  if (status !== "writing") return;
  status = "stopped"; // nothing is being written any more
  render();
}

export function clearTrip() {
  ticked.clear();
  seen = new Set();
  tab = 0;
  current = null;
  save(null);
  render();
}

$("tabs").onkeydown = (e) => {
  const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
  if (!step) return;
  e.preventDefault();
  const count = $("tabs").children.length;
  select((tab + step + count) % count, true);
};

render(); // bring back the trip from the last visit
