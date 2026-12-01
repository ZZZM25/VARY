import { $, esc, sym, ROOT_S, ROOT_T, api, toast, fmtInt, fmtTime, fmtRange, fmtMs, short } from "./util.js";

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
        <span class="k">Dataset</span><span class="v">${esc(meta.label)} · ${esc(meta.source)}</span>
        <span class="k">Outsourced</span><span class="v">${fmtInt(meta.n)} of ${fmtInt(meta.total)} trajectories</span>
        <span class="k">Traversals</span><span class="v">${fmtInt(meta.traversals)}</span>
        <span class="k">Period</span><span class="v">${fmtTime(meta.t_min)} – ${fmtTime(meta.t_loaded)}</span>
        <span class="k">Road network</span><span class="v">${fmtInt(meta.nodes)} intersections, ${fmtInt(meta.edges)} road segments</span>
      </div>
      <div class="label" style="margin:14px 0 6px">ADS<span style="text-transform:none">s</span></div>
      <div class="kvs">
        <span class="k">RA-tree</span><span class="v">${fmtInt(meta.skeleton_nodes)} skeleton nodes (θ = ${p.theta}) · K&nbsp;=&nbsp;${p.K}&nbsp;buckets · blocks of β&nbsp;=&nbsp;${p.beta}</span>
        <span class="k">Bucket boundaries</span><span class="v">${p.bounds_kmh.join(", ")}&nbsp;km/h</span>
        <span class="k">TA-tree</span><span class="v">${fmtInt(meta.n)} leaves in arrival order</span>
      </div>
      <div class="label" style="margin:14px 0 6px">Published version</div>
      <div class="kvs">
        <span class="k">Latest</span><span class="v">${sym(`Version ${h.version} · n = ${fmtInt(h.n)} · block ${h.block}`)}</span>
        <span class="k">${ROOT_S}</span><span class="v mono">${short(h.rootS, 16)}</span>
        <span class="k">${ROOT_T}</span><span class="v mono">${short(h.rootT, 16)}</span>
      </div>`;
    const nb = meta.next_batch;
    $("#nextBatch").innerHTML = nb ? `Next batch: ${fmtInt(nb.count)} trajectories · <span style="white-space:nowrap">${fmtRange(nb.t_from, nb.t_to)}</span>` : "All batches appended";
    $("#appendBtn").disabled = !meta.can_append;
    const ap = ch.appends || [];
    const r = ap[ap.length - 1];
    if (r) {
      $("#appendOut").innerHTML = `
        <div class="cells">
          <div><div class="v">+${fmtInt(r.count)}</div><div class="k">Trajectories (version ${r.tx.version})</div></div>
          <div><div class="v">${fmtInt(r.ta_nodes)}</div><div class="k">TA-tree nodes written</div></div>
          <div><div class="v">${fmtInt(r.sealed_blocks)}</div><div class="k">Blocks sealed</div></div>
          <div><div class="v">${fmtInt(r.ra_nodes)}</div><div class="k">Nodes rehashed above records</div></div>
          <div><div class="v">${fmtMs(r.ms)}<small>ms</small></div><div class="k">Update time</div></div>
          <div><div class="v">${fmtInt(r.tx.gas)}</div><div class="k">Gas used <span style="white-space:nowrap">(block ${r.tx.block})</span></div></div>
        </div>`;
    } else {
      $("#appendOut").innerHTML = `<div class="empty" style="padding:12px">No batch appended yet.</div>`;
    }
    this.renderChart(ap);
    const b = await api(`/api/batch?ds=${this.app.ds}`);
    this.app.map.setBatch(b.paths);
    $("#doMapSub").textContent = b.from === null ? "No batch appended yet" : `${fmtInt(b.to - b.from)} trajectories appended · identifiers ${fmtInt(b.from)}–${fmtInt(b.to - 1)}`;
  }

  renderChart(ap) {
    if (!ap.length) {
      this.chart.setOption({ graphic: [{ type: "text", left: "center", top: "middle", style: { text: "Append a batch to view its update cost.", fill: "#8a94a3", fontSize: 12 } }] }, true);
      return;
    }
    this.chart.setOption({
      grid: { left: 46, right: 46, top: 34, bottom: 22 },
      tooltip: { trigger: "axis" },
      legend: { top: 0, left: "center", textStyle: { color: "#5f6b7a", fontSize: 11 }, itemWidth: 12, itemHeight: 8 },
      xAxis: { type: "category", data: ap.map((a) => "v" + a.tx.version), ...AX },
      yAxis: [{ type: "value", name: "Time (ms)", ...AX, splitNumber: 5 }, { type: "value", name: "Trajectories", ...AX, splitNumber: 5, splitLine: { show: false } }],
      series: [
        { name: "Update time", type: "bar", data: ap.map((a) => +a.ms.toFixed(1)), itemStyle: { color: "#1d4ed8" }, barMaxWidth: 22 },
        { name: "Appended trajectories", type: "line", yAxisIndex: 1, data: ap.map((a) => a.count), itemStyle: { color: "#6b7280" }, lineStyle: { color: "#6b7280" }, symbolSize: 6 },
      ],
    }, true);
  }

  async append() {
    const b = $("#appendBtn");
    b.disabled = true;
    b.textContent = "Appending…";
    try {
      const r = await api("/api/append", { ds: this.app.ds });
      if (r.done) return toast("All batches are appended.");
      toast(`Version ${r.tx.version} is published in block ${r.tx.block}.`);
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
