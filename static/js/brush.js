import { clamp, font } from "./util.js";

export class Brush {
  constructor(host, { min, max, step = 1, hist = null, hist2 = null, ticks = [], format = (v) => v, onChange = () => {}, plain = false }) {
    Object.assign(this, { host, min, max, step, hist, hist2, ticks, format, onChange });
    host.innerHTML = `<canvas></canvas><div class="sel"></div><div class="h l"></div><div class="h r"></div>`;
    this.cv = host.querySelector("canvas");
    this.sel = host.querySelector(".sel");
    this.hl = host.querySelector(".h.l");
    this.hr = host.querySelector(".h.r");
    this.plain = plain;
    this.lo = min;
    this.hi = max;
    this._drag(this.hl, (v) => this.set(Math.min(v, this.hi - step), this.hi));
    this._drag(this.hr, (v) => this.set(this.lo, Math.max(v, this.lo + step)));
    this._dragSel();
    host.addEventListener("dblclick", () => this.set(this.min, this.max, true));
    new ResizeObserver(() => this.draw()).observe(host);
  }
  setData({ min, max, hist, hist2, ticks }) {
    if (min !== undefined) this.min = min;
    if (max !== undefined) this.max = max;
    if (hist !== undefined) this.hist = hist;
    if (hist2 !== undefined) this.hist2 = hist2;
    if (ticks !== undefined) this.ticks = ticks;
    this.set(clamp(this.lo, this.min, this.max), clamp(this.hi, this.min, this.max), false);
    this.draw();
  }
  set(lo, hi, fire = true) {
    const s = this.step;
    lo = clamp(Math.round(lo / s) * s, this.min, this.max);
    hi = clamp(Math.round(hi / s) * s, this.min, this.max);
    if (hi <= lo) hi = Math.min(this.max, lo + s);
    this.lo = lo;
    this.hi = hi;
    this.place();
    if (fire) this.onChange(lo, hi);
  }
  x(v) { return ((v - this.min) / (this.max - this.min)) * this.host.clientWidth; }
  v(x) { return this.min + (x / this.host.clientWidth) * (this.max - this.min); }
  place() {
    const a = this.x(this.lo), b = this.x(this.hi);
    this.sel.style.left = a + "px";
    this.sel.style.width = Math.max(2, b - a) + "px";
    this.hl.style.left = a + "px";
    this.hr.style.left = b + "px";
  }
  _drag(h, fn) {
    h.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      e.stopPropagation();
      h.setPointerCapture(e.pointerId);
      const r = this.host.getBoundingClientRect();
      const mv = (ev) => fn(this.v(ev.clientX - r.left));
      const up = () => { h.removeEventListener("pointermove", mv); h.removeEventListener("pointerup", up); };
      h.addEventListener("pointermove", mv);
      h.addEventListener("pointerup", up);
    });
  }
  _dragSel() {
    this.sel.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      this.sel.setPointerCapture(e.pointerId);
      const x0 = e.clientX, lo0 = this.lo, hi0 = this.hi, w = hi0 - lo0;
      const mv = (ev) => {
        let d = this.v(ev.clientX - x0 + this.x(this.min)) - this.min;
        let lo = clamp(lo0 + d, this.min, this.max - w);
        this.set(lo, lo + w);
      };
      const up = () => { this.sel.removeEventListener("pointermove", mv); this.sel.removeEventListener("pointerup", up); };
      this.sel.addEventListener("pointermove", mv);
      this.sel.addEventListener("pointerup", up);
    });
    this.cv.addEventListener("pointerdown", (e) => {
      const r = this.host.getBoundingClientRect();
      const v = this.v(e.clientX - r.left);
      if (Math.abs(v - this.lo) < Math.abs(v - this.hi)) this.set(v, this.hi);
      else this.set(this.lo, v);
    });
  }
  draw() {
    const W = this.host.clientWidth, Hh = this.host.clientHeight;
    if (!W) return;
    const dpr = window.devicePixelRatio || 1;
    this.cv.width = W * dpr;
    this.cv.height = Hh * dpr;
    const g = this.cv.getContext("2d");
    g.scale(dpr, dpr);
    g.clearRect(0, 0, W, Hh);
    const c = getComputedStyle(this.host).getPropertyValue("--c").trim() || "#22d3ee";
    const col = getComputedStyle(document.documentElement).getPropertyValue(c.replace(/var\((--[\w-]+)\)/, "$1")).trim() || c;
    const base = this.plain ? Hh / 2 : Hh - 14;
    if (this.plain) {
      g.fillStyle = "#e5e7eb";
      g.fillRect(0, base - 2, W, 4);
    }
    if (this.hist && !this.plain) {
      const n = this.hist.length;
      const tot = this.hist.map((v, i) => v + (this.hist2 ? this.hist2[i] : 0));
      const mx = Math.max(1, ...tot);
      const bw = W / n;
      for (let i = 0; i < n; i++) {
        const h1 = (this.hist[i] / mx) * (base - 4);
        const h2 = this.hist2 ? (this.hist2[i] / mx) * (base - 4) : 0;
        const x = i * bw;
        g.fillStyle = "rgba(156,163,175,.35)";
        if (h2) g.fillRect(x + 0.5, base - h1 - h2, Math.max(1, bw - 1), h2);
        g.fillStyle = col;
        g.globalAlpha = 0.45;
        g.fillRect(x + 0.5, base - h1, Math.max(1, bw - 1), h1);
        g.globalAlpha = 1;
      }
      g.fillStyle = "rgba(107,114,128,.35)";
      g.fillRect(0, base, W, 1);
    }
    g.font = font(10);
    g.textBaseline = "top";
    for (const t of this.ticks) {
      const x = this.x(t.v);
      g.strokeStyle = t.strong ? "rgba(31,41,55,.45)" : "rgba(107,114,128,.45)";
      g.setLineDash(t.dash ? [2, 2] : []);
      g.beginPath();
      g.moveTo(x + 0.5, t.full ? 0 : base - 6);
      g.lineTo(x + 0.5, base + 3);
      g.stroke();
      g.setLineDash([]);
      if (t.label && !this.plain) {
        g.fillStyle = "#8a94a3";
        const w = g.measureText(t.label).width;
        g.fillText(t.label, clamp(x - w / 2, 0, W - w), base + 3);
      }
    }
    this.place();
  }
}
