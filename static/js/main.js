import { $, $$, api, setTz, toast, esc } from "./util.js";
import { MapView } from "./map.js";
import { ClientScreen } from "./client.js";
import { SPScreen } from "./sp.js";
import { DOScreen } from "./do.js";
import { ChainScreen } from "./chainview.js";

const ROLES = ["client", "sp", "do", "chain"];
const MAP_MODE = { client: "query", sp: "structures", do: "overview" };

class App {
  constructor() {
    const qs = new URLSearchParams(location.search);
    this.ds = qs.get("ds") || "sample";
    this.map = new MapView();
    this.client = new ClientScreen(this);
    this.sp = new SPScreen(this);
    this.do = new DOScreen(this);
    this.chain = new ChainScreen(this);
    this.map.onRect = (r) => this.client.setS(r);
    this.map.onCancel = () => this.map.setRect(this.client.Q.S);
    this.map.onPick = (id, ll) => this.client.popup(id, ll);
    $$("#roles button").forEach((b) => b.addEventListener("click", () => this.go(b.dataset.role)));
    $("#chainStat").addEventListener("click", () => this.go("chain"));
    $("#dataset").addEventListener("change", (e) => this.load(e.target.value));
    window.addEventListener("hashchange", () => this.go(location.hash.slice(1), false));
    this.go(location.hash.slice(1) || "client", false);
  }

  async start() {
    const list = await api("/api/datasets");
    $("#dataset").innerHTML = list.map((d) => `<option value="${d.name}" ${d.name === this.ds ? "selected" : ""}>${esc(d.label)}</option>`).join("");
    if (!list.find((d) => d.name === this.ds)) this.ds = list[0].name;
    await this.load(this.ds);
  }

  async load(name) {
    this.ds = name;
    const no = (this.loadNo = (this.loadNo || 0) + 1);
    $("#loading").classList.remove("hide");
    try {
      const [net, sk] = await Promise.all([api(`/api/network?ds=${name}`), api(`/api/skeleton?ds=${name}`)]);
      if (no !== this.loadNo) return;
      this.map.setNetwork(net);
      this.map.setSkeleton(sk);
      this.map.setPlan(null);
      this.map.setResults([]);
      this.map.setBatch([]);
      $("#lookupId").value = "";
      await this.refresh();
      if (no !== this.loadNo) return;
      this.map.fitCity(this.meta.center, this.meta.zoom);
      this.client.init(this.meta);
      this.res = null;
      this.sp.render(null);
      await this.client.run({}, true);
      if (this.role === "do") this.map.fitCity(this.meta.center, this.meta.zoom - 0.5);
    } catch (e) {
      if (no === this.loadNo) toast(esc(e.message), "bad", 8000);
    } finally {
      if (no === this.loadNo) $("#loading").classList.add("hide");
    }
  }

  async refresh() {
    const ds = this.ds;
    const [meta, ch] = await Promise.all([api(`/api/meta?ds=${ds}`), api(`/api/chain?ds=${ds}`)]);
    if (ds !== this.ds) return;
    this.meta = meta;
    this.ch = ch;
    setTz(meta.tz);
    const h = ch.history[ch.history.length - 1];
    $("#chainText").innerHTML = `Chain: <b>v${h.version}</b>, block ${ch.info.height}`;
    this.client.update(meta);
    this.chain.render(meta, ch);
    await this.do.render(meta, ch);
  }

  onResult(res) {
    this.res = res;
    this.client.show(res);
    this.sp.render(res);
    if (this.role === "chain") this.refresh();
  }

  go(role, push = true) {
    if (!ROLES.includes(role)) role = "client";
    this.role = role;
    $$("#roles button").forEach((b) => b.classList.toggle("active", b.dataset.role === role));
    $$(".screen").forEach((s) => s.classList.toggle("active", s.id === "scr-" + role));
    if (MAP_MODE[role]) this.map.attach($("#slot-" + role), MAP_MODE[role]);
    if (role === "sp") setTimeout(() => this.sp.drawTA(), 0);
    if (role === "do") setTimeout(() => this.do.chart.resize(), 0);
    if ((role === "chain" || role === "do") && this.meta) this.refresh();
    if (push && location.hash !== "#" + role) history.replaceState(null, "", "#" + role);
  }
}

new App().start();
