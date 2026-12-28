// The rainbow orb: bars inside it and a wave on each side follow the real audio level.
import { $ } from "./dom.js";

const still = matchMedia("(prefers-reduced-motion: reduce)");
const BARS = [0.35, 0.6, 0.45, 0.9, 0.7, 1, 0.55, 0.8, 0.4];
let target = 0; // latest loudness
let level = 0; // what is drawn; follows the target smoothly
let running = false;

function prepare(canvas) {
  const scale = devicePixelRatio || 1;
  const { clientWidth: w, clientHeight: h } = canvas;
  if (canvas.width !== Math.round(w * scale) || canvas.height !== Math.round(h * scale)) {
    canvas.width = Math.round(w * scale);
    canvas.height = Math.round(h * scale);
  }
  const g = canvas.getContext("2d");
  g.setTransform(scale, 0, 0, scale, 0, 0);
  g.clearRect(0, 0, w, h);
  g.lineCap = "round";
  return { g, w, h };
}

function wave({ g, w, h }, t, side) {
  const from = w / 2 + side * 60; // the edge of the ball
  const length = w / 2 - 66;
  if (length < 20) return;
  const size = 5 + level * 34;
  const colour = side < 0 ? "#5bb8d6" : "#f4897b";
  for (const [flip, width, stroke] of [[1, 5, `${colour}55`], [-1, 5, `${colour}55`], [1, 1.8, "#23211d"], [-1, 1.8, colour]]) {
    g.beginPath();
    for (let x = 0; x <= length; x += 2) {
      const p = x / length;
      const fade = Math.sin(Math.PI * p); // flat at both ends
      const y = h / 2 + flip * fade * size * Math.sin(p * 13 - t * 5);
      if (x) g.lineTo(from + side * x, y);
      else g.moveTo(from, y);
    }
    g.lineWidth = width;
    g.strokeStyle = stroke;
    g.stroke();
  }
}

function draw(ms) {
  const t = still.matches ? 0 : ms / 1000;
  level += (target - level) * 0.25;
  target *= 0.94; // fade out when no more audio comes
  $("orb").style.setProperty("--level", level.toFixed(3));

  const waves = prepare($("wave"));
  wave(waves, t, -1);
  wave(waves, t, 1);

  const { g, w, h } = prepare($("bars"));
  g.strokeStyle = "#2d3a5c";
  g.lineWidth = 3;
  BARS.forEach((b, i) => {
    const x = (w / BARS.length) * (i + 0.5);
    const size = 4 + b * (6 + level * 38) * (0.8 + 0.2 * Math.sin(t * 9 + i * 1.7));
    g.beginPath();
    g.moveTo(x, h / 2 - size / 2);
    g.lineTo(x, h / 2 + size / 2);
    g.stroke();
  });
  if (running) requestAnimationFrame(draw);
}

export const setLevel = (value) => (target = value);

export function setOrb(state) {
  $("orb").dataset.state = state;
  const active = state !== "idle";
  if (active && !running) {
    running = true;
    requestAnimationFrame(draw);
  } else if (!active) {
    running = false; // no drawing, and no battery use, between calls
    target = level = 0;
    requestAnimationFrame(draw);
  }
}

addEventListener("resize", () => running || requestAnimationFrame(draw));
