export const font = (px, weight = "") => `${weight} ${px}px Inter, sans-serif`.trim();

export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];

export function el(html) {
  const t = document.createElement("template");
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}

export const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

export const sym = (s) => esc(s).replace(/root_([ST])/g, "<em>root</em><sub>$1</sub>").replace(/R_t/g, "<em>R</em><sub>t</sub>").replace(/\bn = /g, "<em>n</em> = ");
export const RT = sym("R_t"), ROOT_S = sym("root_S"), ROOT_T = sym("root_T");

let TZ = 8;
export const setTz = (h) => (TZ = h);
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function parts(t) {
  const d = new Date((t + TZ * 3600) * 1000);
  return { y: d.getUTCFullYear(), mo: d.getUTCMonth(), d: d.getUTCDate(), h: d.getUTCHours(), mi: d.getUTCMinutes(), wd: d.getUTCDay() };
}
const p2 = (n) => String(n).padStart(2, "0");
export function fmtTime(t, withYear = false) {
  const p = parts(t);
  return `${MON[p.mo]} ${p.d}${withYear ? " " + p.y : ""} ${p2(p.h)}:${p2(p.mi)}`;
}
export function fmtDay(t) {
  const p = parts(t);
  return `${MON[p.mo]} ${p.d}`;
}
export function fmtRange(a, b) {
  return fmtDay(a) === fmtDay(b) ? `${fmtTime(a)}–${fmtTime(b).split(" ")[2]}` : `${fmtTime(a)} – ${fmtTime(b)}`;
}
export function localMidnight(t) {
  return Math.floor((t + TZ * 3600) / 86400) * 86400 - TZ * 3600;
}
export function fmtSpan(s) {
  if (s < 3600) return `${Math.round(s / 60)} min`;
  if (s < 86400 * 2) return `${+(s / 3600).toFixed(s % 3600 ? 1 : 0)} h`;
  return `${+(s / 86400).toFixed(1)} days`;
}
export function fmtBytes(b) {
  if (b < 1024) return `${b} B`;
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(b < 10240 ? 1 : 0)} KB`;
  return `${(b / 1024 / 1024).toFixed(2)} MB`;
}
export function bytesParts(b) {
  if (b < 1024) return [String(b), "B"];
  if (b < 1024 * 1024) return [(b / 1024).toFixed(b < 10240 ? 1 : 0), "KB"];
  return [(b / 1024 / 1024).toFixed(2), "MB"];
}
export const fmtInt = (n) => Number(n).toLocaleString("en-US");
export const fmtMs = (ms) => (ms < 10 ? ms.toFixed(1) : Math.round(ms).toLocaleString("en-US"));
export const short = (h, n = 10) => (h ? h.slice(0, n + 2) + "…" : "—");

export function toast(html, kind = "", ms = 3200) {
  const t = el(`<div class="toast ${kind}">${html}</div>`);
  $("#toast").appendChild(t);
  setTimeout(() => {
    t.style.transition = "opacity .4s";
    t.style.opacity = "0";
    setTimeout(() => t.remove(), 450);
  }, ms);
}

export async function api(path, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch(path, opt);
  if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`);
  return r.json();
}

export const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
