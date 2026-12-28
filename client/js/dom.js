export const $ = (id) => document.getElementById(id);

/** Text goes in as text, never as HTML: it comes from models and web pages. */
export function el(tag, { className, text, ...attrs } = {}, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

export function log(message) {
  const box = $("log");
  box.textContent += `${new Date().toISOString().slice(11, 23)} ${message}\n`;
  box.scrollTop = box.scrollHeight;
}
