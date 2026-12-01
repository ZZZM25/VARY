import { $, $$, el, esc, api, toast, fmtTime, fmtSpan, fmtBytes, bytesParts, fmtInt, fmtMs, short, localMidnight, fmtDay } from "./util.js";
import { Brush } from "./brush.js";

const openEnd = (r, b) => r && [r[0], r[1] >= b.max ? 1e6 : r[1]];
const rangeText = (r, b, unit) => (r[1] >= b.max ? `≥ ${r[0]} ${unit}` : `${r[0]}–${r[1]} ${unit}`);

function stepsHtml(res) {
  return res.verify.steps.map((s, k) => `
    <div class="step ${s.ok ? "" : "fail"}">
      <div class="no">${k + 1}</div>
      <div><div class="tt">${esc(s.title)}</div><div class="mm">${esc(s.msg)}</div></div>
      <div class="ms">${fmtMs(s.ms)} ms</div>
    </div>`).join("");
}

export function verdictHtml(res) {
  const v = res.verify;
  const fail = v.steps.find((s) => !s.ok);
  return v.ok
    ? `<div class="verdict ok"><span class="ic">✓</span><div><div class="l1">Sound and complete</div><div class="l2">verified against version ${res.version} on chain</div></div></div>`
    : `<div class="verdict bad"><span class="ic">✕</span><div><div class="l1">Answer rejected</div><div class="l2">${esc(v.diagnosis || fail?.msg || "")}</div></div></div>`;
}

export class ClientScreen {
  constructor(app) {
    this.app = app;
    this.Q = { on: { S: true, T: true, A: true, F: false }, S: null, T: null, A: null, F: { length: null, duration: null } };
    this.last = null;
    this.busy = false;
    for (const k of ["S", "T", "A", "F"]) {
      $(`#on${k}`).addEventListener("change", (e) => {
        this.Q.on[k] = e.target.checked;
        $(`#pred${k}`).classList.toggle("off", !e.target.checked);
        this.updateShape();
      });
    }
    $("#drawBtn").addEventListener("click", () => app.map.startDraw());
    $("#runBtn").addEventListener("click", () => this.run());
    $("#lookupBtn").addEventListener("click", () => this.lookup());
    $("#lookupId").addEventListener("keydown", (e) => e.key === "Enter" && this.lookup());
    this.bT = new Brush($("#brushT"), { min: 0, max: 1, step: 900, onChange: (a, b) => this.setT([a, b], false) });
    this.bA = new Brush($("#brushA"), { min: 0, max: 80, step: 0.5, onChange: (a, b) => this.setA([a, b], false) });
    this.bL = new Brush($("#brushL"), { min: 0, max: 50, step: 0.5, plain: true, onChange: (a, b) => this.setF("length", [a, b]) });
    this.bD = new Brush($("#brushD"), { min: 0, max: 120, step: 1, plain: true, onChange: (a, b) => this.setF("duration", [a, b]) });
  }

  update(meta) {
    if (!this.meta || this.meta.name !== meta.name) return;
    this.meta = meta;
    this.bT.setData({ hist: meta.timeline.loaded, hist2: meta.timeline.pending });
    this.bA.setData({ hist: meta.speed_hist.slice(0, 80) });
  }

  init(meta) {
    this.meta = meta;
    const tline = meta.timeline;
    const tmax = tline.t0 + tline.loaded.length * tline.step;
    const ticks = [];
    if (tmax - tline.t0 <= 14 * 86400) {
      for (let d = localMidnight(tline.t0) + 86400; d < tmax; d += 86400) ticks.push({ v: d, label: fmtDay(d), dash: true });
    } else if (tmax - tline.t0 <= 92 * 86400) {
      for (let d = localMidnight(tline.t0) + 7 * 86400; d < tmax; d += 7 * 86400) ticks.push({ v: d, label: fmtDay(d), dash: true });
    } else {
      const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
      const d0 = new Date((tline.t0 + meta.tz * 3600) * 1000);
      let y = d0.getUTCFullYear(), m = d0.getUTCMonth() + 1;
      const every = tmax - tline.t0 > 400 * 86400 ? 6 : 2;
      for (;;) {
        if (m > 11) { m = 0; y++; }
        const t = Date.UTC(y, m, 1) / 1000 - meta.tz * 3600;
        if (t >= tmax) break;
        ticks.push({ v: t, label: m % every === 0 ? `${MON[m]} ${String(y).slice(2)}` : "", dash: true });
        m++;
      }
    }
    this.bT.setData({ min: tline.t0, max: tmax, hist: tline.loaded, hist2: tline.pending, ticks });
    const at = [0, 20, 40, 60].map((v) => ({ v, label: String(v) })).concat(meta.bounds.filter((b) => b < 80).map((b) => ({ v: b, strong: true, full: true, dash: true })));
    this.bA.setData({ min: 0, max: 80, hist: meta.speed_hist.slice(0, 80), ticks: at });
    this.bL.setData({ min: 0, max: Math.min(60, meta.length_max) });
    this.bD.setData({ min: 0, max: Math.min(180, meta.duration_max) });
    const pc = $("#presetChips");
    pc.innerHTML = "";
    meta.presets.forEach((p) => {
      const c = el(`<button class="chip">${esc(p.name.replace(" · ", " "))}</button>`);
      c.addEventListener("click", () => this.setS(p.rect, true));
      pc.appendChild(c);
    });
    const tc = $("#tChips");
    tc.innerHTML = "";
    for (const [nm, h1, h2] of [["7–9 am", 7, 9], ["5–7 pm", 17, 19], ["Whole day", 0, 24], ["All data", null, null]]) {
      const c = el(`<button class="chip">${nm}</button>`);
      c.addEventListener("click", () => {
        if (h1 === null) return this.setT([this.meta.t_min, this.meta.t_loaded], true);
        const day = localMidnight(this.Q.T ? this.Q.T[0] : meta.t_min);
        this.setT([day + h1 * 3600, day + h2 * 3600], true);
      });
      tc.appendChild(c);
    }
    this.setS(meta.presets[1].rect, true);
    if (meta.name === "xian") {
      const d2 = localMidnight(meta.t_min) + 86400;
      this.setT([d2 + 7 * 3600, d2 + 9 * 3600], true);
    } else this.setT(meta.default_T, true);
    this.setA([30, 45], true);
    this.setF("length", [2, Math.min(60, meta.length_max)]);
    this.setF("duration", [5, Math.min(180, meta.duration_max)]);
    this.updateShape();
  }

  setS(r, fit = false) {
    this.Q.S = r;
    this.app.map.setRect(r, fit);
    const w = (r[2] - r[0]) * 111.32 * Math.cos(((r[1] + r[3]) / 2) * Math.PI / 180), h = (r[3] - r[1]) * 110.57;
    $("#sRead").textContent = `${((r[0] + r[2]) / 2).toFixed(4)}, ${((r[1] + r[3]) / 2).toFixed(4)}`;
    $("#sSize").textContent = `${w.toFixed(1)} × ${h.toFixed(1)} km`;
    if (!this.Q.on.S) {
      $("#onS").checked = true;
      this.Q.on.S = true;
      $("#predS").classList.remove("off");
      this.updateShape();
    }
  }
  setT(t, push) {
    this.Q.T = t;
    if (push) this.bT.set(t[0], t[1], false);
    $("#tRead").textContent = `${fmtTime(t[0])} – ${fmtTime(t[1])}`;
    $("#tLen").textContent = fmtSpan(t[1] - t[0]);
  }
  setA(a, push) {
    this.Q.A = a;
    if (push) this.bA.set(a[0], a[1], false);
    const b = [0, ...this.meta.bounds, 999];
    const J = [];
    for (let j = 0; j < b.length - 1; j++) if (b[j + 1] > a[0] && b[j] <= a[1]) J.push(j);
    $("#aRead").textContent = rangeText(a, this.bA, "km/h");
    $("#aBuckets").textContent = !J.length ? "" : J.length === 1 ? `bucket B${J[0]}` : `buckets B${J[0]}–B${J[J.length - 1]}`;
  }
  setF(k, r) {
    this.Q.F[k] = r;
    if (k === "length") { this.bL.set(r[0], r[1], false); $("#lRead").textContent = rangeText(r, this.bL, "km"); }
    else { this.bD.set(r[0], r[1], false); $("#dRead").textContent = rangeText(r, this.bD, "min"); }
  }

  updateShape() {
    const names = ["S", "T", "A", "F"].filter((k) => this.Q.on[k]);
    const plan = this.Q.on.S ? "RA-tree + TA-tree" : names.length ? "TA-tree" : "TA-tree, full scan";
    $("#shapeLine").innerHTML = `<b>${names.join(" + ") || "no predicate"}</b> · ${plan}`;
  }

  body(extra = {}) {
    const on = this.Q.on;
    const F = { length: openEnd(this.Q.F.length, this.bL), duration: openEnd(this.Q.F.duration, this.bD) };
    return { ds: this.app.ds, S: on.S ? this.Q.S : null, T: on.T ? this.Q.T : null, A: on.A ? openEnd(this.Q.A, this.bA) : null, F: on.F ? F : null, ...extra };
  }

  async run(extra = {}, force = false) {
    if (this.busy && !force) return;
    const no = (this.runNo = (this.runNo || 0) + 1);
    this.busy = true;
    const b = $("#runBtn");
    b.disabled = true;
    b.textContent = "Running…";
    try {
      this.lastBody = this.body(extra);
      const res = await api("/api/query", this.lastBody);
      if (no === this.runNo) this.app.onResult(res);
    } catch (e) {
      if (no === this.runNo) toast(esc(e.message), "bad", 6000);
    } finally {
      if (no === this.runNo) {
        this.busy = false;
        b.disabled = false;
        b.textContent = "Run query";
      }
    }
  }
  lookup() {
    const v = $("#lookupId").value.trim();
    if (!/^\d+$/.test(v)) return toast("Enter a trajectory identifier", "bad");
    this.run({ id: +v, S: null, T: null, A: null, F: null });
  }

  show(res) {
    this.last = res;
    const m = this.app.map;
    m.setPlan(res.plan);
    m.setResults(res.results, res.q.T);
    if (res.q.S) m.setRect(res.q.S);
    const v = res.verify, mt = res.metrics, vo = mt.vo, tot = Math.max(1, vo.total);
    const [vb, vu] = bytesParts(vo.total);
    const chain = v.steps.find((s) => s.key === "chain");
    const ta = v.steps.find((s) => s.key === "ta");
    const ra = v.steps.find((s) => s.key === "ra");
    const rootRow = (name, rec, onchain, ok) => `<tr><td>${name}</td><td class="hash">${rec ? short(rec, 8) : "—"}</td><td class="hash">${short(onchain, 8)}</td><td>${ok ? '<span class="ok-t">=</span>' : '<span class="bad-t">≠</span>'}</td></tr>`;
    $("#verBody").innerHTML = `
      ${verdictHtml(res)}
      <div class="cells" style="margin:10px 0 12px">
        <div><div class="v">${fmtInt(mt.results)}</div><div class="k">${mt.results === 1 ? "result" : "results"}</div></div>
        <div><div class="v">${vb}<small>${vu}</small></div><div class="k">VO size</div></div>
        <div><div class="v">${fmtMs(v.ms)}<small>ms</small></div><div class="k">verification time</div></div>
      </div>
      <div class="label">Checks</div>
      <div class="checks">${stepsHtml(res)}</div>
      <div>
      <div class="label" style="margin-top:12px">Roots</div>
      <table class="table" style="margin-top:4px"><thead><tr><th></th><th>recomputed</th><th>on chain</th><th></th></tr></thead><tbody>
        ${ra ? rootRow("root<sub>S</sub>", ra.root, chain.detail.rootS, ra.ok) : ""}
        ${rootRow("root<sub>T</sub>", ta.root, chain.detail.rootT, ta.ok)}
      </tbody></table>
      <div class="label" style="margin-top:12px">VO composition</div>
      <div class="bar1" style="margin:6px 0"><i style="width:${(100 * vo.S) / tot}%;background:#1d4ed8"></i><i style="width:${(100 * vo.T) / tot}%;background:#93b0ee"></i><i style="width:${(100 * vo.L) / tot}%;background:#c3c8d0"></i></div>
      <div class="small muted"><span class="sw" style="background:#1d4ed8"></span>RA-tree ${fmtBytes(vo.S)} · <span class="sw" style="background:#93b0ee"></span>TA-tree ${fmtBytes(vo.T)} · <span style="white-space:nowrap"><span class="sw" style="background:#c3c8d0"></span>opened traversals ${fmtBytes(vo.L)}</span></div>
      </div>`;
    const listed = Math.min(500, res.results.length), drawn = res.results.length - res.truncated;
    const rows = res.results.slice(0, listed).map((r) => `
      <tr class="click ${r.status === "ok" ? "" : "bad"}" data-id="${r.id}">
        <td class="mono">${r.id}</td><td>${fmtTime(r.t[0])}</td><td>${fmtTime(r.t[1]).split(" ")[2]}</td><td class="num">${r.speed}</td><td class="num">${r.length}</td>
        <td>${r.rule || ""}</td><td>${r.status === "ok" ? '<span class="ok-t">✓</span>' : '<span class="tag bad">' + (r.status === "bad" ? "digest mismatch" : "unsound") + "</span>"}</td></tr>`).join("");
    const miss = (res.missing || []).map((i) => `<tr class="bad"><td class="mono">${i}</td><td colspan="5">satisfies the query but is missing from the answer</td><td><span class="tag bad">missing</span></td></tr>`).join("");
    $("#resCount").textContent = `${fmtInt(mt.results)} verified` + (res.results.length > listed ? ` · the first ${fmtInt(listed)} are listed` : "")
      + (res.truncated ? ` and the first ${fmtInt(drawn)} are drawn` : "");
    $("#resBody").innerHTML = res.results.length || miss
      ? `<table class="table"><thead><tr><th>trajectory</th><th>start</th><th>end</th><th class="num">km/h</th><th class="num">km</th><th>decided by</th><th></th></tr></thead><tbody>${miss}${rows}</tbody></table>`
      : `<div class="empty">No trajectory satisfies the query.</div>`;
    $$("#resBody tr.click").forEach((tr) =>
      tr.addEventListener("click", () => {
        $$("#resBody tr.sel").forEach((x) => x.classList.remove("sel"));
        tr.classList.add("sel");
        m.select(+tr.dataset.id);
      })
    );
  }

  popup(id, ll) {
    const r = this.last?.results.find((x) => x.id === id);
    if (!r) return;
    this.app.map.select(id);
    this.app.map.popup(ll, `<b>Trajectory ${id}</b><br><span class="muted">${fmtTime(r.t[0])} – ${fmtTime(r.t[1])}</span><br>${r.speed} km/h · ${r.length} km · ${Math.round(r.duration)} min`);
  }
}
