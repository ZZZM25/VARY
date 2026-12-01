import { $, el, esc, api, toast, fmtInt, fmtBytes, font } from "./util.js";
import { verdictHtml } from "./client.js";

const TA_COL = { pruned: "#e5e7eb", certified: "#bfd0f5", opened: "#f3f4f6", match: "#1d4ed8", reject: "#9aa3af" };
const ORDER = ["tamper", "drop", "hide", "forge", "stale"];
const NAME = { tamper: "Tamper", drop: "Drop", hide: "Hide", forge: "Forge", stale: "Stale" };
const SHORT = {
  tamper: "shift a timestamp of a returned trajectory",
  drop: "remove a result",
  hide: "skip the blocks of a result by forging their intervals",
  forge: "change an attribute in a TA-tree leaf",
  stale: "answer from the previous version",
};

export class SPScreen {
  constructor(app) {
    this.app = app;
    this.armed = new Set(["drop"]);
    this.cv = $("#taCanvas");
    new ResizeObserver(() => this.drawTA()).observe(this.cv);
    app.map.onEdge = (eid) => this.showRecord(eid);
    $("#atkRun").addEventListener("click", () => this.runAttack());
    $("#spPrune").addEventListener("change", (e) => this.setPrune(e.target.checked));
    $("#spOverwrite").addEventListener("click", async () => {
      const r = await api("/api/chain/sp_overwrite", { ds: app.ds });
      toast(r.reverted ? `The contract rejected publish() from the SP${r.reason ? `, as ${esc(r.reason)}` : ""}.` : "The contract accepted publish() from the SP.", r.reverted ? "" : "bad", 5000);
      app.refresh();
    });
    const host = $("#attackList");
    ORDER.forEach((key) => {
      const row = el(`<label class="atk-row ${this.armed.has(key) ? "on" : ""}"><input type="checkbox" ${this.armed.has(key) ? "checked" : ""}>
          <div><span class="nm">${NAME[key]}</span> <span class="ex">${SHORT[key]}</span></div></label>`);
      row.querySelector("input").addEventListener("change", (e) => {
        e.target.checked ? this.armed.add(key) : this.armed.delete(key);
        row.classList.toggle("on", e.target.checked);
      });
      host.appendChild(row);
    });
    this.render(null);
  }

  render(res) {
    this.res = res;
    this.app.map.setSkState(res ? res.sk_viz : {});
    this.app.map.setEdgeSel(null);
    $("#attackReport").innerHTML = "";
    const ra = res && res.verify.steps.find((s) => s.key === "ra");
    if (res && ra) {
      const sk = Object.values(res.sk_viz || {});
      $("#spMapSub").textContent = `${sk.filter((x) => x === "opened").length} skeleton nodes opened and ${sk.filter((x) => x === "pruned").length} pruned, with ${fmtInt(res.plan.in.length)} road segments inside S and ${fmtInt(res.plan.cross.length)} crossing it`;
    } else {
      $("#spMapSub").textContent = res ? "the client's last query has no spatial range and thus does not touch the RA-tree" : "";
    }
    $("#recSub").textContent = "click a highlighted road segment";
    $("#recBody").innerHTML = `<div class="empty">Click a highlighted road segment on the map to see what the VO reveals of its record.</div>`;
    if (res && typeof res.prune === "boolean") $("#spPrune").checked = res.prune;
    this.renderCompare(res);
    this.drawTA();
  }

  async setPrune(on) {
    const sw = $("#spPrune");
    sw.disabled = true;
    try {
      await api("/api/config", { ds: this.app.ds, prune: on });
      const body = this.app.client.lastBody;
      const res = body && await api("/api/query", body);
      if (res && body.ds === this.app.ds) this.app.onResult(res);
    } catch (e) {
      toast(esc(e.message), "bad", 6000);
    } finally {
      sw.disabled = false;
    }
  }

  renderCompare(res) {
    const box = $("#spCompare");
    const c = res && res.compare;
    if (!res || !res.q.S || !c || (!c.on && !c.off)) {
      box.style.display = "none";
      return;
    }
    const row = (k, label) => {
      const s = c[k];
      const cells = s ? `<td>${fmtBytes(s.vo)}</td><td>${s.verify_ms.toFixed(0)} ms</td><td>${fmtInt(s.blocks_opened || 0)}</td>`
        : `<td colspan="3" class="muted">turn the switch to compare</td>`;
      return `<tr class="${(k === "on") === !!res.prune ? "cur" : ""}"><td>${label}</td>${cells}</tr>`;
    };
    box.innerHTML = `<div class="cap">The same answer with and without skipping by identifier intervals</div>
      <table><tr><th></th><th>VO</th><th>Verification</th><th>Blocks opened</th></tr>
      ${row("on", "Skipping on")}${row("off", "Skipping off")}</table>`;
    box.style.display = "";
  }

  drawTA() {
    const cv = this.cv;
    const W = cv.clientWidth, H = cv.clientHeight;
    if (!W || !H) return;
    const dpr = window.devicePixelRatio || 1;
    cv.width = W * dpr;
    cv.height = H * dpr;
    const g = cv.getContext("2d");
    g.scale(dpr, dpr);
    g.clearRect(0, 0, W, H);
    const res = this.res, pad = 14;
    if (!res || !res.ta_viz || !res.ta_viz.length) {
      $("#taCaption").textContent = "";
      return;
    }
    const n = res.n;
    const c = { pruned: 0, certified: 0, opened: 0, match: 0, reject: 0, ...res.ta_counts };
    $("#taCaption").textContent = `the VO holds ${fmtInt(c.pruned + c.certified)} summaries and ${fmtInt(c.match + c.reject)} of the ${fmtInt(n)} leaves`;
    const levels = Math.floor(Math.log2(n)) + 1;
    const rh = (H - 24) / levels;
    const x = (i) => pad + (i / n) * (W - 2 * pad);
    let off = 0;
    g.strokeStyle = "#d4d8df";
    g.lineWidth = 1;
    for (let h = levels - 1; h >= 0; h--) {
      if ((n >> h) & 1) {
        const x0 = x(off), x1 = x(off + (1 << h)), top = 6 + (levels - 1 - h) * rh;
        g.beginPath();
        g.moveTo(x0, H - 18);
        g.lineTo((x0 + x1) / 2, top);
        g.lineTo(x1, H - 18);
        g.stroke();
        off += 1 << h;
      }
    }
    const order = { opened: 0, pruned: 1, certified: 2, reject: 3, match: 4 };
    for (const [h, lo, hi, st] of [...res.ta_viz].sort((a, b) => order[a[3]] - order[b[3]])) {
      const y = 6 + (levels - 1 - h) * rh;
      const x0 = x(lo), w = Math.max(1.2, x(hi + 1) - x0 - (hi > lo ? 1 : 0));
      g.fillStyle = TA_COL[st];
      g.fillRect(x0, y, w, Math.max(2, rh - 2));
      if (st === "opened") {
        g.strokeStyle = "#9aa3af";
        g.strokeRect(x0 + 0.5, y + 0.5, Math.max(0, w - 1), Math.max(1, rh - 3));
      }
    }
    g.fillStyle = "#8a94a3";
    g.font = font(10);
    g.fillText("id 0", pad, H - 5);
    const lbl = `id ${fmtInt(n - 1)} (arrival order)`;
    g.fillText(lbl, W - pad - g.measureText(lbl).width, H - 5);
  }

  async showRecord(eid) {
    const r = await api(`/api/record?ds=${this.app.ds}&eid=${eid}`);
    this.app.map.setEdgeSel(eid);
    $("#recSub").textContent = `edge ${r.eid} · ${fmtInt(r.traversals)} traversals · ${r.relevant ? (r.kind === "in" ? "inside S" : "crossing S") : "not relevant"}`;
    const rows = r.buckets.map((b) => {
      const cls = b.state === "empty" ? "empty" : b.state === "digest" ? "digest" : "";
      const skippedNote = "inside A but skipped as a whole, since its identifier interval misses Rt";
      const blocks = b.blocks.map((x) => `<div class="blk ${x.k === "open" ? "open" : ""} ${x.state}" title="${x.k === "open" ? "open block" : "block " + x.k}: identifiers ${x.lo}–${x.hi}, ${x.state}"></div>`).join("");
      const note = b.state === "empty" ? "empty" : b.state === "digest" ? "outside A, covered by the bucket-tree digests"
        : b.state === "chain-skipped" ? skippedNote : "";
      return `<div class="bucket ${cls}">
          <div class="lab"><b>B${b.j}</b><span class="rng">${b.lo}–${b.hi} km/h</span></div>
          <div class="blocks">${blocks}${note ? `<span class="note">${note}</span>` : ""}</div></div>`;
    }).join("");
    $("#recBody").innerHTML = `
      <div class="legend-sq" style="margin-bottom:6px"><span><i style="background:#1d4ed8"></i>opened</span><span><i style="background:#c3c8d0"></i>skipped (interval misses R<sub>t</sub>)</span><span><i style="background:#eef0f3"></i>not in the VO</span></div>
      ${rows}
      <p class="note" style="margin-top:8px">One row per attribute bucket. A row holds blocks of β = ${r.beta} identifiers in arrival order, and the round block is the open one. The record stores no timestamps.</p>`;
  }

  async runAttack() {
    const body = this.app.client.lastBody;
    if (!body) return toast("The client has not sent a query yet", "bad");
    const b = $("#atkRun"), label = b.textContent;
    b.disabled = true;
    b.textContent = "Running…";
    try {
      const res = await api("/api/query", { ...body, attacks: [...this.armed] });
      if (body.ds !== this.app.ds) return;
      const atk = res.sp.attacks || [];
      $("#attackReport").innerHTML = `
        <div class="label" style="margin-bottom:6px">The client's verdict</div>
        ${verdictHtml(res)}
        <div class="small muted" style="margin-top:8px">${atk.length ? "What the SP did, hidden from the client: " + atk.map((a) => `<b>${esc(NAME[a.attack] || a.attack)}</b> ${esc(a.detail)}.`).join(" ") : this.armed.size ? "The selected attacks do not apply to this query." + (this.armed.has("stale") ? " Stale requires a second version." : "") : "No attack is selected, and thus the answer is honest."}</div>`;
      this.app.refresh();
    } catch (e) {
      toast(esc(e.message), "bad", 6000);
    } finally {
      b.disabled = false;
      b.textContent = label;
    }
  }
}
