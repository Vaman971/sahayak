// Renders the trip card. textContent only: model output is never treated as HTML.
const $ = (id) => document.getElementById(id);
const ticked = new Set(); // survives re-renders, so an update never unticks the caller's boxes
let seen = new Set();

function tickbox(text, fresh) {
  const li = document.createElement("li");
  const label = document.createElement("label");
  const box = document.createElement("input");
  const span = document.createElement("span");
  box.type = "checkbox";
  box.checked = ticked.has(text);
  box.onchange = () => (box.checked ? ticked.add(text) : ticked.delete(text));
  span.textContent = text;
  if (fresh) li.className = "fresh";
  label.append(box, span);
  li.append(label);
  return li;
}

export function renderTrip(plan) {
  $("empty").hidden = Boolean(plan.destination);
  $("card").hidden = !plan.destination;
  if (!plan.destination) return;

  const n = plan.days.length;
  $("title").textContent = n ? `${plan.destination}, ${n} ${n === 1 ? "day" : "days"}` : plan.destination;

  const chips = [...plan.preferences];
  if (plan.budget_per_person_inr > 0) {
    chips.unshift(`Budget ₹${plan.budget_per_person_inr.toLocaleString("en-IN")} per person`);
  }
  $("chips").replaceChildren(...chips.map((c) => {
    const s = document.createElement("span");
    s.textContent = c;
    return s;
  }));

  const now = new Set();
  const item = (key, text) => {
    now.add(key + text);
    return tickbox(text, !seen.has(key + text));
  };
  $("days").replaceChildren(...plan.days.map((d) => {
    const li = document.createElement("li");
    const h = document.createElement("h3");
    const ul = document.createElement("ul");
    h.textContent = `Day ${d.day}: ${d.title}`;
    ul.append(...d.activities.map((a) => item(d.day, a)));
    li.append(h, ul);
    return li;
  }));
  $("packing-box").hidden = plan.packing.length === 0;
  $("packing").replaceChildren(...plan.packing.map((p) => item("pack", p)));
  seen = now;
}
