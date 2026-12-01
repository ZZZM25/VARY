import { $, esc, api, toast, fmtInt, fmtTime, fmtMs, short } from "./util.js";

const AX = { axisLine: { lineStyle: { color: "#c3c8d0" } }, axisLabel: { color: "#5f6b7a", fontSize: 11 }, splitLine: { lineStyle: { color: "#eef0f3" } }, nameTextStyle: { color: "#5f6b7a", fontSize: 11 } };

export class DOScreen {
  constructor(app) {
    this.app = app;
    $("#appendBtn").addEventListener("click", () => this.append());
    this.chart = echarts.init($("#appendChart"));
    new ResizeObserver(() => this.chart.resize()).observe($("#appendChart"));
  }

  async render(meta, ch) {
    const h = ch.history[ch.history.length - 1];
    const p = meta.params;
    $("#dsBody").innerHTML = `
      <div class="label" style="margin-bottom:6px">Trajectories</div>
      <div class="kvs">
        <span class="k">city</span><span class="v">${esc(meta.label)} · ${esc(meta.source)}</span>
        <span class="k">outsourced</span><span class="v">${fmtInt(meta.n)} of ${fmtInt(meta.total)}</span>
        <span class="k">edge traversals</span><span class="v">${fmtInt(meta.traversals)}</span>
        <span class="k">time covered</span><span class="v">${fmtTime(meta.t_min)} – ${fmtTime(meta.t_loaded)}</span>
        <span class="k">road network</span><span class="v">${fmtInt(meta.nodes)} intersections, ${fmtInt(meta.edges)} road segments</span>
      </div>
      <div class="label" style="margin:14px 0 6px">Indexes</div>
      <div class="kvs">
        <span class="k">RA-tree</span><span class="v">${fmtInt(meta.skeleton_nodes)} skeleton nodes (θ = ${p.theta}), K = ${p.K} buckets, blocks of β = ${p.beta}</span>
        <span class="k">bucket boundaries</span><span class="v">${p.bounds_kmh.join(", ")} km/h</span>
        <span class="k">TA-tree</span><span class="v">${fmtInt(meta.n)} leaves in arrival order</span>
        <span class="k">build time</span><span class="v">${(meta.build_ms / 1000).toFixed(1)} s</span>
      </div>
      <div class="label" style="margin:14px 0 6px">Published</div>
      <div class="kvs">
        <span class="k">latest</span><span class="v">version ${h.version}, n = ${fmtInt(h.n)}, block ${h.block}</span>
        <span class="k">root<sub>S</sub></span><span class="v mono">${short(h.rootS, 16)}</span>
        <span class="k">root<sub>T</sub></span><span class="v mono">${short(h.rootT, 16)}</span>
      </div>`;
    const nb = meta.next_batch;
    $("#nextBatch").textContent = nb ? `next: ${fmtInt(nb.count)} trajectories, ${fmtTime(nb.t_from)} – ${fmtTime(nb.t_to)}` : "all data is appended";
    $("#appendBtn").disabled = !meta.can_append;
    const ap = ch.appends || [];
    const r = ap[ap.length - 1];
    if (r) {
      $("#appendOut").innerHTML = `
        <div class="cells">
          <div><div class="v">+${fmtInt(r.count)}</div><div class="k">trajectories (version ${r.tx.version})</div></div>
          <div><div class="v">${fmtInt(r.ta_nodes)}</div><div class="k">TA-tree nodes written</div></div>
          <div><div class="v">${fmtInt(r.sealed_blocks)}</div><div class="k">blocks sealed</div></div>
          <div><div class="v">${fmtInt(r.ra_nodes)}</div><div class="k">nodes rehashed above records</div></div>
          <div><div class="v">${fmtMs(r.ms)}<small>ms</small></div><div class="k">update time</div></div>
          <div><div class="v">${fmtInt(r.tx.gas)}</div><div class="k">gas, block ${r.tx.block}</div></div>
        </div>`;
    } else {
      $("#appendOut").innerHTML = `<div class="empty" style="padding:12px">No batch appended yet.</div>`;
    }
    this.renderChart(ap);
    const b = await api(`/api/batch?ds=${this.app.ds}`);
    this.app.map.setBatch(b.paths);
    $("#doMapSub").textContent = b.from === null ? "no batch appended yet" : `and the ${fmtInt(b.to - b.from)} trajectories of the last batch, with identifiers ${fmtInt(b.from)}–${fmtInt(b.to - 1)}`;
  }

  renderChart(ap) {
    if (!ap.length) {
      this.chart.setOption({ graphic: [{ type: "text", left: "center", top: "middle", style: { text: "Append a batch to see its cost", fill: "#8a94a3", fontSize: 12 } }] }, true);
      return;
    }
    this.chart.setOption({
      grid: { left: 46, right: 46, top: 34, bottom: 22 },
      tooltip: { trigger: "axis" },
      legend: { top: 0, left: "center", textStyle: { color: "#5f6b7a", fontSize: 11 }, itemWidth: 12, itemHeight: 8 },
      xAxis: { type: "category", data: ap.map((a) => "v" + a.tx.version), ...AX },
      yAxis: [{ type: "value", name: "ms", ...AX, splitNumber: 5 }, { type: "value", name: "traj.", ...AX, splitNumber: 5, splitLine: { show: false } }],
      series: [
        { name: "update time", type: "bar", data: ap.map((a) => +a.ms.toFixed(1)), itemStyle: { color: "#1d4ed8" }, barMaxWidth: 22 },
        { name: "trajectories appended", type: "line", yAxisIndex: 1, data: ap.map((a) => a.count), itemStyle: { color: "#6b7280" }, lineStyle: { color: "#6b7280" }, symbolSize: 6 },
      ],
    }, true);
  }

  async append() {
    const b = $("#appendBtn");
    b.disabled = true;
    b.textContent = "Appending…";
    try {
      const r = await api("/api/append", { ds: this.app.ds });
      if (r.done) return toast("All trajectories of this dataset are loaded");
      toast(`Version ${r.tx.version} is published in block ${r.tx.block}`);
      await this.app.refresh();
      this.app.client.run();
    } catch (e) {
      toast(esc(e.message), "bad", 5000);
    } finally {
      b.textContent = "Append next batch";
      b.disabled = !this.app.meta.can_append;
    }
  }
}
