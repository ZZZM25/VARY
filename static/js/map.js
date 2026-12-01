import { $, el, fmtTime, font } from "./util.js";

const CanvasLayer = L.Layer.extend({
  options: { pane: "overlayPane", pad: 0.35 },
  initialize(draw, options) {
    L.setOptions(this, options);
    this._fn = draw;
  },
  onAdd(map) {
    this._map = map;
    this._c = L.DomUtil.create("canvas", "leaflet-zoom-animated");
    this._c.style.pointerEvents = "none";
    this.getPane().appendChild(this._c);
    map.on("moveend resize", this.redraw, this);
    map.on("zoomanim", this._anim, this);
    this.redraw();
  },
  onRemove(map) {
    L.DomUtil.remove(this._c);
    map.off("moveend resize", this.redraw, this);
    map.off("zoomanim", this._anim, this);
  },
  redraw() {
    const map = this._map;
    if (!map) return;
    const size = map.getSize(), pad = this.options.pad;
    const min = map.containerPointToLayerPoint([-size.x * pad, -size.y * pad]).round();
    const W = Math.round(size.x * (1 + 2 * pad)), H = Math.round(size.y * (1 + 2 * pad));
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const c = this._c;
    L.DomUtil.setPosition(c, min);
    this._topLeft = map.layerPointToLatLng(min);
    c.width = W * dpr;
    c.height = H * dpr;
    c.style.width = W + "px";
    c.style.height = H + "px";
    const g = c.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    const o = map.getPixelOrigin();
    this.view = { zoom: map.getZoom(), ox: o.x + min.x, oy: o.y + min.y, W, H, scale: 256 * Math.pow(2, map.getZoom()), g };
    this._fn(g, this.view);
  },
  frame() {
    if (!this.view) return;
    const v = this.view;
    v.g.clearRect(0, 0, v.W, v.H);
    this._fn(v.g, v);
  },
  _anim(e) {
    const map = this._map;
    const off = map._latLngToNewLayerPoint(this._topLeft, e.zoom, e.center);
    L.DomUtil.setTransform(this._c, off, map.getZoomScale(e.zoom));
  },
});

const mercX = (lon) => (lon + 180) / 360;
const mercY = (lat) => {
  const s = Math.sin((lat * Math.PI) / 180);
  return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI);
};

const C = {
  road: "rgba(120,130,145,0.45)",
  inS: "rgba(55,65,81,0.55)",
  cross: "rgba(180,83,9,0.85)",
  rect: "#111827",
  res: "#1d4ed8",
  bad: "#b91c1c",
  sel: "#111827",
};

const Basemap = L.TileLayer.extend({
  _clampZoom: (z) => (z < 14 ? Math.min(z, 12) : 14),
  _initTile(tile) {
    L.TileLayer.prototype._initTile.call(this, tile);
    tile.style.width = tile.style.height = "257px";
  },
});

export class MapView {
  constructor() {
    this.div = el(`<div id="map" style="position:absolute;inset:0"></div>`);
    this.map = L.map(this.div, { zoomControl: false, zoomSnap: 0.25, wheelPxPerZoomLevel: 100 });
    this.map.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');
    L.control.zoom({ position: "bottomright" }).addTo(this.map);
    for (const [p, z] of [["sk", 405], ["net", 410], ["res", 420], ["anim", 430]]) this.map.createPane(p).style.zIndex = z;
    this.base = new Basemap("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}", {
      attribution: "Basemap &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors", maxZoom: 19,
    }).addTo(this.map);
    this.mode = "query";
    this.show = { base: true, sk: true, anim: false };
    this.plan = { in: new Set(), cross: new Set() };
    this.results = [];
    this.batch = [];
    this.selected = null;
    this.sk = null;
    this.skState = {};
    this.edgeSel = null;
    this.netLayer = new CanvasLayer((g, v) => this.drawNet(g, v), { pane: "net" }).addTo(this.map);
    this.skLayer = new CanvasLayer((g, v) => this.drawSk(g, v), { pane: "sk" }).addTo(this.map);
    this.resLayer = new CanvasLayer((g, v) => this.drawRes(g, v), { pane: "res" }).addTo(this.map);
    this.animLayer = new CanvasLayer((g, v) => this.drawAnim(g, v), { pane: "anim", pad: 0.1 }).addTo(this.map);
    this.rect = null;
    this.onRect = () => {};
    this.onCancel = () => {};
    this.onPick = () => {};
    this.onEdge = () => {};
    this._hud();
    this._draw();
    this.map.on("resize", () => this.limit());
    this.map.on("click", (e) => this._click(e));
    const loop = () => {
      if (this.show.anim && this.mode === "query" && this.anim && this.anim.items.length) this.animLayer.frame();
      requestAnimationFrame(loop);
    };
    requestAnimationFrame(loop);
  }

  attach(slot, mode) {
    this.mode = mode;
    slot.appendChild(this.div);
    this.btnSk.style.display = mode === "structures" ? "" : "none";
    this.btnAnim.style.display = mode === "query" ? "" : "none";
    this._legend();
    setTimeout(() => {
      this.map.invalidateSize();
      this.limit();
      this.redrawAll();
    }, 0);
  }

  _hud() {
    const nw = el(`<div class="map-hud at-nw"></div>`);
    const tb = el(`<div class="box toolbar">
        <button class="btn on" data-k="base">Basemap</button>
        <button class="btn on" data-k="sk">Skeleton</button>
        <button class="btn" data-k="anim">Animate</button>
      </div>`);
    tb.querySelectorAll("button").forEach((b) =>
      b.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const k = b.dataset.k;
        this.show[k] = !this.show[k];
        b.classList.toggle("on", this.show[k]);
        if (k === "base") {
          if (this.show.base) this.base.addTo(this.map);
          else this.base.remove();
        }
        if (k === "anim" && this.anim) this.anim.start = performance.now();
        this.redrawAll();
      })
    );
    this.btnSk = tb.querySelector('[data-k="sk"]');
    this.btnAnim = tb.querySelector('[data-k="anim"]');
    L.DomEvent.disableClickPropagation(tb);
    nw.appendChild(tb);
    this.banner = el(`<div class="box map-banner" style="display:none"></div>`);
    nw.appendChild(this.banner);
    this.div.appendChild(nw);
    const sw = el(`<div class="map-hud at-sw"></div>`);
    this.legendBox = el(`<div class="box legend"></div>`);
    sw.appendChild(this.legendBox);
    this.div.appendChild(sw);
    const ne = el(`<div class="map-hud at-ne"></div>`);
    this.replay = el(`<div class="box replay" style="display:none"><span class="mono" id="rpClock">—</span><div class="bar"><i></i></div></div>`);
    ne.appendChild(this.replay);
    this.div.appendChild(ne);
  }

  _legend() {
    const q = `<span><i style="border-color:${C.inS}"></i>Road segment inside S</span><span><i style="border-color:${C.cross}"></i>Road segment crossing S</span>`;
    const html = {
      overview: `<span><i style="border-color:${C.road}"></i>Road segment</span><span><i style="border-color:${C.res}"></i>Appended trajectory</span>`,
      query: `<span><i class="dash" style="border-color:${C.rect}"></i>S</span>${q}<span><i style="border-color:${C.res}"></i>Result</span>`,
      structures: `${q}<span><i class="sq" style="border-color:#1d4ed8;background:rgba(29,78,216,.06)"></i>Opened leaf</span><span><i class="sq" style="border-color:#9aa3af;background:rgba(107,114,128,.12)"></i>Pruned node</span>`,
    }[this.mode];
    this.legendBox.innerHTML = html || "";
  }

  _draw() {
    let start = null, drawing = false;
    this.startDraw = () => {
      drawing = true;
      this.div.classList.add("drawing");
      this.setBanner("Drag on the map to draw S. Press Esc to cancel.");
    };
    this.stopDraw = () => {
      drawing = false;
      start = null;
      this.map.dragging.enable();
      this.div.classList.remove("drawing");
      this.setBanner(null);
      this.onCancel();
    };
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && drawing) this.stopDraw(); });
    this.map.on("mousedown", (e) => {
      if (!drawing) return;
      L.DomEvent.preventDefault(e.originalEvent);
      this.map.dragging.disable();
      start = e.latlng;
    });
    this.map.on("mousemove", (e) => {
      if (drawing && start) this.setRect([start.lng, start.lat, e.latlng.lng, e.latlng.lat]);
    });
    this.map.on("mouseup", (e) => {
      if (!drawing || !start) return;
      const r = [start.lng, start.lat, e.latlng.lng, e.latlng.lat];
      const big = Math.abs(r[2] - r[0]) > 1e-4 && Math.abs(r[3] - r[1]) > 1e-4;
      this.stopDraw();
      this._justDrew = true;
      if (big) this.onRect([Math.min(r[0], r[2]), Math.min(r[1], r[3]), Math.max(r[0], r[2]), Math.max(r[1], r[3])]);
    });
  }

  setBanner(text) {
    this.banner.style.display = text ? "" : "none";
    if (text) this.banner.textContent = text;
  }

  setRect(r, fit = false) {
    if (!r) {
      if (this.rect) this.rect.remove();
      this.rect = null;
      return;
    }
    const b = [[Math.min(r[1], r[3]), Math.min(r[0], r[2])], [Math.max(r[1], r[3]), Math.max(r[0], r[2])]];
    if (!this.rect) this.rect = L.rectangle(b, { color: C.rect, weight: 1.5, dashArray: "5 4", fillColor: C.rect, fillOpacity: 0.03, interactive: false, pane: "anim" }).addTo(this.map);
    else this.rect.setBounds(b);
    const hide = this.mode === "overview";
    this.rect.setStyle({ opacity: hide ? 0 : 1, fillOpacity: hide ? 0 : 0.03 });
    if (fit && !hide) this.map.fitBounds(b, { padding: [90, 90], maxZoom: 15, animate: false });
  }

  setNetwork(net) {
    const nn = net.nodes.length / 2;
    this.mx = new Float64Array(nn);
    this.my = new Float64Array(nn);
    for (let i = 0; i < nn; i++) {
      this.mx[i] = mercX(net.nodes[2 * i]);
      this.my[i] = mercY(net.nodes[2 * i + 1]);
    }
    this.lonlat = net.nodes;
    this.eu = Int32Array.from(net.edges.filter((_, k) => k % 2 === 0));
    this.ev = Int32Array.from(net.edges.filter((_, k) => k % 2 === 1));
    this.eids = net.eids;
    this.eidx = new Map(net.eids.map((e, k) => [e, k]));
    const lon = this.lonlat.filter((_, k) => k % 2 === 0), lat = this.lonlat.filter((_, k) => k % 2 === 1);
    const ext = (a, f) => a.reduce((x, y) => f(x, y));
    this.area = L.latLngBounds([ext(lat, Math.min), ext(lon, Math.min)], [ext(lat, Math.max), ext(lon, Math.max)]);
    this.limit();
    this.netLayer.redraw();
  }
  limit() {
    const z = this.map.getSize();
    if (!this.area || !z.x || !z.y) return;
    this.map.setMaxBounds(this.area.pad(0.75));
    this.map.setMinZoom(Math.floor(4 * this.map.getBoundsZoom(this.area)) / 4 - 0.5);
  }
  setSkeleton(nodes) { this.sk = nodes; }
  setBatch(paths) {
    this.batch = paths || [];
    this.resLayer.redraw();
  }
  setPlan(plan) {
    this.plan = { in: new Set(plan ? plan.in : []), cross: new Set(plan ? plan.cross : []) };
    this.netLayer.redraw();
  }
  setSkState(st) {
    this.skState = st || {};
    this.skLayer.redraw();
  }
  setResults(results, tWindow) {
    this.results = (results || []).filter((r) => r.v);
    this.selected = null;
    this._prepAnim(tWindow);
    this.resLayer.redraw();
  }
  select(id) {
    this.selected = id;
    this.resLayer.redraw();
    const r = this.results.find((x) => x.id === id);
    if (r) this.map.fitBounds(r.v.map((n) => [this.lonlat[2 * n + 1], this.lonlat[2 * n]]), { padding: [80, 80], maxZoom: 16 });
  }
  setEdgeSel(eid) {
    this.edgeSel = eid;
    this.netLayer.redraw();
  }
  redrawAll() {
    this.netLayer.redraw();
    this.skLayer.redraw();
    this.resLayer.redraw();
    this.animLayer.redraw();
    const on = this.show.anim && this.mode === "query" && this.anim && this.anim.items.length;
    this.replay.style.display = on ? "" : "none";
    if (this.rect) this.rect.setStyle({ opacity: this.mode === "overview" ? 0 : 1, fillOpacity: this.mode === "overview" ? 0 : 0.03 });
  }
  fitCity(center, zoom) { this.map.setView([center[1], center[0]], zoom, { animate: false }); }

  drawNet(g, v) {
    if (!this.mx) return;
    const { scale, ox, oy, W, H, zoom } = v;
    const mx = this.mx, my = this.my, eu = this.eu, ev = this.ev, m = 40;
    const seg = (k) => {
      const a = eu[k], b = ev[k];
      const x1 = mx[a] * scale - ox, y1 = my[a] * scale - oy, x2 = mx[b] * scale - ox, y2 = my[b] * scale - oy;
      if ((x1 < -m && x2 < -m) || (x1 > W + m && x2 > W + m) || (y1 < -m && y2 < -m) || (y1 > H + m && y2 > H + m)) return;
      g.moveTo(x1, y1);
      g.lineTo(x2, y2);
    };
    g.beginPath();
    for (let k = 0; k < eu.length; k++) seg(k);
    g.strokeStyle = C.road;
    g.lineWidth = Math.max(0.5, Math.min(1.4, (zoom - 10) * 0.28));
    g.stroke();
    if (this.mode === "overview") return;
    const hl = (set, color, w) => {
      if (!set.size) return;
      g.beginPath();
      for (const e of set) {
        const k = this.eidx.get(e);
        if (k !== undefined) seg(k);
      }
      g.lineCap = "round";
      g.strokeStyle = color;
      g.lineWidth = w;
      g.stroke();
    };
    hl(this.plan.in, C.inS, 1.2);
    hl(this.plan.cross, C.cross, 1.8);
    if (this.edgeSel != null && this.mode === "structures") hl(new Set([this.edgeSel]), "#1d4ed8", 4);
  }

  drawSk(g, v) {
    if (this.mode !== "structures" || !this.show.sk || !this.sk) return;
    const { scale, ox, oy } = v;
    const st = this.skState;
    const box = (mb) => {
      const x1 = mercX(mb[0]) * scale - ox, x2 = mercX(mb[2]) * scale - ox;
      const y1 = mercY(mb[3]) * scale - oy, y2 = mercY(mb[1]) * scale - oy;
      return [x1, y1, x2 - x1, y2 - y1];
    };
    for (const id in st) {
      const nd = this.sk[id];
      if (!nd || !nd.mbr || st[id] !== "pruned") continue;
      const [x, y, w, h] = box(nd.mbr);
      g.fillStyle = "rgba(107,114,128,0.12)";
      g.fillRect(x, y, w, h);
      g.strokeStyle = "rgba(107,114,128,0.6)";
      g.lineWidth = 1;
      g.setLineDash([3, 3]);
      g.strokeRect(x, y, w, h);
      g.setLineDash([]);
    }
    const used = [];
    for (const id in st) {
      const nd = this.sk[id];
      if (!nd || !nd.mbr || st[id] !== "opened") continue;
      const [x, y, w, h] = box(nd.mbr);
      const leaf = nd.kind !== "internal";
      if (leaf) {
        g.fillStyle = "rgba(29,78,216,0.06)";
        g.fillRect(x, y, w, h);
      }
      g.strokeStyle = leaf ? "rgba(29,78,216,0.9)" : "rgba(29,78,216,0.3)";
      g.lineWidth = 1;
      g.strokeRect(x, y, w, h);
      if (leaf) {
        g.font = font(10);
        const label = `leaf ${nd.id}`;
        const lx = x + 4, ly = y + 12, lw = g.measureText(label).width;
        if (w > lw + 8 && !used.some(([a, b, c]) => Math.abs(b - ly) < 12 && lx < a + c + 8 && a < lx + lw + 8)) {
          used.push([lx, ly, lw]);
          g.fillStyle = "rgba(29,78,216,0.9)";
          g.fillText(label, lx, ly);
        }
      }
    }
  }

  drawRes(g, v) {
    if (!this.mx) return;
    const { scale, ox, oy } = v;
    if (this.mode === "overview") {
      g.lineCap = "round";
      g.lineJoin = "round";
      g.strokeStyle = "rgba(29,78,216,0.55)";
      g.lineWidth = 1.3;
      for (const vs of this.batch) {
        g.beginPath();
        vs.forEach((n, k) => {
          const x = this.mx[n] * scale - ox, y = this.my[n] * scale - oy;
          k ? g.lineTo(x, y) : g.moveTo(x, y);
        });
        g.stroke();
      }
      return;
    }
    if (this.mode !== "query" || !this.results.length) return;
    const path = (r) => {
      g.beginPath();
      r.v.forEach((n, k) => {
        const x = this.mx[n] * scale - ox, y = this.my[n] * scale - oy;
        k ? g.lineTo(x, y) : g.moveTo(x, y);
      });
    };
    g.lineCap = "round";
    g.lineJoin = "round";
    const many = this.results.length > 400;
    if (!many) {
      for (const r of this.results) {
        path(r);
        g.strokeStyle = "rgba(255,255,255,0.9)";
        g.lineWidth = 4.4;
        g.stroke();
      }
    }
    for (const r of this.results) {
      path(r);
      g.strokeStyle = r.status === "ok" ? (many ? "rgba(29,78,216,0.45)" : C.res) : C.bad;
      g.lineWidth = many ? 1 : 2;
      g.stroke();
    }
    const sel = this.results.find((r) => r.id === this.selected);
    if (sel) {
      path(sel);
      g.strokeStyle = "#fff";
      g.lineWidth = 6;
      g.stroke();
      g.strokeStyle = C.sel;
      g.lineWidth = 3;
      g.stroke();
    }
  }

  _prepAnim(tw) {
    const items = this.results.filter((r) => r.tt && r.tt.length === r.v.length);
    if (!items.length) {
      this.anim = { items: [] };
      this.replay.style.display = "none";
      return;
    }
    let t0 = Math.min(...items.map((r) => r.tt[0])), t1 = Math.max(...items.map((r) => r.tt[r.tt.length - 1]));
    if (tw) { t0 = Math.max(t0, tw[0] - 600); t1 = Math.min(t1, tw[1] + 600); }
    const clock = t1 - t0 <= 8 * 3600 && t1 > t0;
    this.anim = { items, t0, t1, clock, period: clock ? 16000 : 7000, start: performance.now() };
    this.replay.style.display = this.show.anim && this.mode === "query" ? "" : "none";
  }

  drawAnim(g, v) {
    const A = this.anim;
    if (!A || !A.items.length || !this.show.anim || this.mode !== "query") return;
    const { scale, ox, oy } = v;
    const ph = ((performance.now() - A.start) % A.period) / A.period;
    const now = A.t0 + ph * (A.t1 - A.t0);
    this.replay.querySelector(".bar i").style.width = (ph * 100).toFixed(1) + "%";
    this.replay.querySelector("#rpClock").textContent = A.clock ? fmtTime(Math.round(now)) : `${Math.round(ph * 100)}% of each trajectory`;
    g.fillStyle = "#111827";
    for (const r of A.items) {
      const tt = r.tt;
      let t = A.clock ? now : tt[0] + ph * (tt[tt.length - 1] - tt[0]);
      if (A.clock && (t < tt[0] || t > tt[tt.length - 1])) continue;
      let k = 1;
      while (k < tt.length - 1 && tt[k] < t) k++;
      const a = r.v[k - 1], b = r.v[k];
      const f = tt[k] > tt[k - 1] ? (t - tt[k - 1]) / (tt[k] - tt[k - 1]) : 1;
      const x = (this.mx[a] + f * (this.mx[b] - this.mx[a])) * scale - ox;
      const y = (this.my[a] + f * (this.my[b] - this.my[a])) * scale - oy;
      g.beginPath();
      g.arc(x, y, 3, 0, 6.283);
      g.fill();
    }
  }

  _click(e) {
    if (this._justDrew) { this._justDrew = false; return; }
    if (!this.mx) return;
    const lp = this.map.latLngToLayerPoint(e.latlng);
    const o = this.map.getPixelOrigin();
    const px = lp.x + o.x, py = lp.y + o.y;
    const scale = 256 * Math.pow(2, this.map.getZoom());
    const d2 = (ax, ay, bx, by) => {
      const dx = bx - ax, dy = by - ay, L2 = dx * dx + dy * dy;
      let t = L2 ? ((px - ax) * dx + (py - ay) * dy) / L2 : 0;
      t = Math.max(0, Math.min(1, t));
      const qx = ax + t * dx - px, qy = ay + t * dy - py;
      return qx * qx + qy * qy;
    };
    if (this.mode === "query") {
      let best = null, bd = 64;
      for (const r of this.results) {
        for (let k = 1; k < r.v.length; k++) {
          const a = r.v[k - 1], b = r.v[k];
          const d = d2(this.mx[a] * scale, this.my[a] * scale, this.mx[b] * scale, this.my[b] * scale);
          if (d < bd) { bd = d; best = r; }
        }
      }
      if (best) this.onPick(best.id, e.latlng);
    } else if (this.mode === "structures") {
      let best = null, bd = 100;
      const pool = this.plan.in.size + this.plan.cross.size ? [...this.plan.in, ...this.plan.cross] : this.eids;
      for (const eid of pool) {
        const k = this.eidx.get(eid);
        const a = this.eu[k], b = this.ev[k];
        const d = d2(this.mx[a] * scale, this.my[a] * scale, this.mx[b] * scale, this.my[b] * scale);
        if (d < bd) { bd = d; best = eid; }
      }
      if (best != null) this.onEdge(best);
    }
  }

  popup(latlng, html) {
    L.popup({ closeButton: true, autoPan: false, offset: [0, -4] }).setLatLng(latlng).setContent(html).openOn(this.map);
  }
}
