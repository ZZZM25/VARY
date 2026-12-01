import { $, $$, esc, sym, ROOT_S, ROOT_T, fmtInt, short } from "./util.js";

const clock = (t) => new Date(t * 1000).toTimeString().slice(0, 8);
const blockTime = (t) => new Date(t * 1000).toLocaleString("en-US", { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" });

export class ChainScreen {
  constructor(app) {
    this.app = app;
    this.sel = null;
  }

  render(meta, ch) {
    this.ch = ch;
    const info = ch.info;
    const owner = (info.accounts || []).find((a) => a.role === "DO");
    $("#chainStatus").innerHTML = `
      <div class="st-cells">
        <div><div class="k">Network</div><div class="v">${esc(info.backend)}</div></div>
        <div><div class="k">Height</div><div class="v">Block ${info.height}</div></div>
        <div><div class="k">Contract</div><div class="v mono">VARYRegistry ${short(info.contract || "", 10)}</div></div>
        <div><div class="k">Owner</div><div class="v mono">${owner ? short(owner.address, 10) + " (DO)" : "—"}</div></div>
      </div>
      <table class="table" style="margin-top:10px"><thead><tr><th>Account</th><th>Address</th><th>Permission</th></tr></thead><tbody>
        ${(info.accounts || []).map((a) => `<tr><td>${a.role}</td><td class="hash">${esc(a.address)}</td><td class="muted">${esc(a.note)}</td></tr>`).join("")}
      </tbody></table>`;

    const blocks = ch.blocks;
    if (this.sel === null || !blocks.find((b) => b.number === this.sel)) this.sel = blocks[blocks.length - 1].number;
    const parts = [];
    blocks.forEach((b, k) => {
      if (k || b.number > 0) parts.push(`<div class="link" title="points to its predecessor">${k ? "←" : "…"}</div>`);
      const tx = b.txs[0];
      parts.push(`<div class="bk ${b.number === this.sel ? "sel" : ""}" data-n="${b.number}">
          <div class="row"><span class="num">Block ${b.number}</span><span class="grow"></span><span class="dim small">${b.gas ? fmtInt(b.gas) + " gas" : ""}</span></div>
          <div class="h">Hash ${short(b.hash, 10)}</div><div class="h">Prev ${short(b.parent, 10)}</div>
          <div class="tx">${tx ? `<span class="fn">${esc(tx.fn === "publish" ? `publish(${tx.args.dataset}, n = ${fmtInt(tx.args.n)})` : tx.fn).replace(", n = ", ", n&nbsp;=&nbsp;")}</span><div class="dim small">From ${esc(tx.from)}</div>` : '<span class="dim">Genesis block</span>'}</div>
        </div>`);
    });
    $("#blockchain").innerHTML = parts.join("");
    $$("#blockchain .bk").forEach((d) => d.addEventListener("click", () => { this.sel = +d.dataset.n; this.render(meta, ch); }));
    const bc = $("#blockchain");
    bc.scrollLeft = bc.scrollWidth;

    $("#storageSub").innerHTML = `One tuple per version: (<em>v</em>, <em>n</em>, <em>par</em>, ${ROOT_S}, ${ROOT_T})`;
    $("#storageBody").innerHTML = `
      <table class="table"><thead><tr><th>Version</th><th class="num"><em>n</em></th><th><em>par</em></th><th>${ROOT_S}</th><th>${ROOT_T}</th><th class="num">Block</th></tr></thead><tbody>
        ${[...ch.history].reverse().map((h) => `<tr><td>v${h.version}</td><td class="num">${fmtInt(h.n)}</td><td class="hash">${short(h.params, 6)}</td><td class="hash">${short(h.rootS, 8)}</td><td class="hash">${short(h.rootT, 8)}</td><td class="num">${h.block ?? "—"}</td></tr>`).join("")}
      </tbody></table>
      <p class="note" style="margin-top:8px">Only the DO can publish new versions. Clients read tuples at no gas cost.</p>`;

    const blk = blocks.find((b) => b.number === this.sel);
    const tx = blk && blk.txs[0];
    const txHtml = tx ? `
      <div class="kvs">
        <span class="k">Time</span><span class="v">${blockTime(blk.timestamp)}</span>
        <span class="k">Transaction</span><span class="v mono">${short(tx.hash, 16)}</span>
        <span class="k">From → To</span><span class="v">${esc(tx.from)} <span class="mono dim">${short(tx.from_addr, 6)}</span> → ${esc(tx.to)}</span>
        <span class="k">Function</span><span class="v mono">${esc(tx.fn)}</span>
        ${tx.fn === "publish" ? `
        <span class="k">Dataset, <em>n</em></span><span class="v">${esc(tx.args.dataset)}, ${fmtInt(tx.args.n)}</span>
        <span class="k"><em>par</em></span><span class="v mono">${short(tx.args.paramsHash, 16)}</span>
        <span class="k">${ROOT_S}</span><span class="v mono">${short(tx.args.rootS, 16)}</span>
        <span class="k">${ROOT_T}</span><span class="v mono">${short(tx.args.rootT, 16)}</span>` : ""}
        <span class="k">Gas used</span><span class="v">${fmtInt(tx.gas)} · ${esc(tx.status)}</span>
      </div>` : `<p class="muted small">The genesis block has no transaction.</p>`;
    const act = (ch.activity || []).slice(0, 14).map((a) => `
      <div class="act ${a.kind}"><span class="tm">${clock(a.t)}</span><span class="who">${esc(a.who)}</span><span>${sym(a.what)}${a.block !== null && a.block !== undefined ? ` <span class="dim">(block ${a.block})</span>` : ""}</span></div>`).join("");
    $("#txBody").innerHTML = `
      <div class="label" style="margin-bottom:6px">Block ${blk ? blk.number : ""}</div>
      ${txHtml}
      <div class="label" style="margin:14px 0 4px">Activity log</div>
      ${act || '<p class="muted small">No activity yet.</p>'}`;
  }
}
