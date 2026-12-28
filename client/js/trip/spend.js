// Money on the card. The gateway adds up the totals; this only shows them.
import { $, el } from "../dom.js";

export const rupees = (n) => `₹${n.toLocaleString("en-IN")}`;

/** A price from a web page is plain. "~" marks our own estimate. */
export function cost(inr, quoted = false) {
  if (inr === 0) return el("span", { className: "cost guess", text: "Free" });
  return quoted
    ? el("span", { className: "cost", text: rupees(inr), title: "Price from the linked page" })
    : el("span", { className: "cost guess", text: `~${rupees(inr)}`, title: "Our rough estimate" });
}

export function renderSpend({ total, budget }) {
  $("spend").hidden = total === 0;
  $("spend-total").textContent = `~${rupees(total)}`;
  $("spend-budget").textContent = budget ? `of ${rupees(budget)} per person` : "per person";
  const bar = $("spend-bar");
  bar.hidden = budget === 0;
  bar.classList.toggle("over", total > budget);
  bar.setAttribute("aria-label", `About ${Math.round((total / budget) * 100)}% of the budget`);
  bar.firstElementChild.style.width = `${Math.min(100, (total / budget) * 100)}%`;
}

export function dayTotal({ total, target }) {
  const wanted = target ? `, you wanted about ${rupees(target)}` : "";
  return `About ${rupees(total)} per person${wanted}`;
}
