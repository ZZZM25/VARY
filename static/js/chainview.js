import { $, $$, esc, fmtInt, short } from "./util.js";

const clock = (t) => new Date(t * 1000).toTimeString().slice(0, 8);

export class ChainScreen {
  constructor(app) {
    this.app = app;
    this.sel = null;
  }

  render(meta, ch) {
    this.ch = ch;
    const info = ch.info;
    const owner = (info.accounts || []).find((a) => a.role === "DO");
    $("#chainLabel").textContent = info.backend;
    $("#chainStatus").innerHTML = `
      <div class="st-cells">
        <div><div class="k">network</div><div class="v">${esc(info.backend)}</div></div>
        <div><div class="k">height</div><div class="v">block ${info.height}</div></div>
        <div><div class="k">contract</div><div class="v mono">VARYRegistry ${short(info.contract || "", 10)}</div></div>
        <div><div class="k">owner</div><div class="v mono">${owner ? short(owner.address, 10) + " (DO)" : "—"}</div></div>
      </div>
      <table class="table" style="margin-top:10px"><thead><tr><th>account</th><th>address</th><th>permission</th></tr></thead><tbody>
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
          <div class="h">hash ${short(b.hash, 10)}</div><div class="h">prev ${short(b.parent, 10)}</div>
          <div class="tx">${tx ? `<span class="fn">${esc(tx.fn === "publish" ? `publish(${tx.args.dataset}, n = ${fmtInt(tx.args.n)})` : tx.fn)}</span><div class="dim small">from ${esc(tx.from)}</div>` : '<span class="dim">genesis</span>'}</div>
        </div>`);
    });
    $("#blockchain").innerHTML = parts.join("");
    $$("#blockchain .bk").forEach((d) => d.addEventListener("click", () => { this.sel = +d.dataset.n; this.render(meta, ch); }));
    const bc = $("#blockchain");
    bc.scrollLeft = bc.scrollWidth;

    $("#storageSub").textContent = `history[${meta.name}] → Entry(n, timestamp, rootS, rootT, paramsHash)`;
    $("#storageBody").innerHTML = `
      <table class="table"><thead><tr><th>version</th><th class="num">n</th><th>root<sub>S</sub></th><th>root<sub>T</sub></th><th>params</th><th class="num">block</th></tr></thead><tbody>
        ${[...ch.history].reverse().map((h) => `<tr><td>v${h.version}</td><td class="num">${fmtInt(h.n)}</td><td class="hash">${short(h.rootS, 8)}</td><td class="hash">${short(h.rootT, 8)}</td><td class="hash">${short(h.params, 6)}</td><td class="num">${h.block ?? "—"}</td></tr>`).join("")}
      </tbody></table>
      <p class="note" style="margin-top:8px">Only <span class="mono">publish</span>, called from the DO's account, writes these entries. Versions are append-only, i.e., n never decreases. Clients read them with the view calls <span class="mono">latest()</span> and <span class="mono">getVersion(v)</span>, which cost no gas.</p>`;

    const blk = blocks.find((b) => b.number === this.sel);
    const tx = blk && blk.txs[0];
    const txHtml = tx ? `
      <div class="kvs">
        <span class="k">block</span><span class="v">${blk.number} · ${new Date(blk.timestamp * 1000).toLocaleString()}</span>
        <span class="k">transaction</span><span class="v mono">${short(tx.hash, 16)}</span>
        <span class="k">from → to</span><span class="v">${esc(tx.from)} <span class="mono dim">${short(tx.from_addr, 6)}</span> → ${esc(tx.to)}</span>
        <span class="k">function</span><span class="v mono">${esc(tx.fn)}</span>
        ${tx.fn === "publish" ? `
        <span class="k">dataset, n</span><span class="v">${esc(tx.args.dataset)}, ${fmtInt(tx.args.n)}</span>
        <span class="k">root<sub>S</sub></span><span class="v mono">${short(tx.args.rootS, 16)}</span>
        <span class="k">root<sub>T</sub></span><span class="v mono">${short(tx.args.rootT, 16)}</span>` : ""}
        <span class="k">gas used</span><span class="v">${fmtInt(tx.gas)} · ${esc(tx.status)}</span>
      </div>` : `<p class="muted small">The genesis block has no transaction.</p>`;
    const act = (ch.activity || []).slice(0, 14).map((a) => `
      <div class="act ${a.kind}"><span class="tm">${clock(a.t)}</span><span class="who">${esc(a.who)}</span><span>${esc(a.what)}${a.block !== null && a.block !== undefined ? ` <span class="dim">(block ${a.block})</span>` : ""}</span></div>`).join("");
    $("#txBody").innerHTML = `
      <div class="label" style="margin-bottom:6px">Selected block ${blk ? blk.number : ""}</div>
      ${txHtml}
      <div class="label" style="margin:14px 0 4px">Who used the chain</div>
      ${act || '<p class="muted small">No activity yet.</p>'}`;
  }
}
