"""Web server."""
import math
import os
import threading
from collections import Counter

from flask import Flask, jsonify, request, send_from_directory

from . import config
from .chain import EthChain
from .dataset import Dataset
from .engine import ATTACKS, Engine
from .hashing import H

STATIC = os.path.join(config.ROOT, "static")
app = Flask(__name__, static_folder=STATIC, static_url_path="/static")
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0


@app.after_request
def _no_cache(resp):
    resp.headers["Cache-Control"] = "no-cache"
    return resp


_lock = threading.Lock()
_chain = None
_engines = {}
MAX_DRAWN = 1500
F_UNITS = {"length": 100, "duration": 60}  # km -> 0.01 km, min -> s


def chain():
    global _chain
    with _lock:
        if _chain is None:
            _chain = EthChain(os.environ.get("VARY_RPC"))
        return _chain


def engine(name):
    if name not in config.available():
        raise KeyError(name)
    ch = chain()
    with _lock:
        if name not in _engines:
            _engines[name] = Engine(Dataset(name), ch)
        return _engines[name]


def thin(viz, n, limit=20000, bins=2400):
    if len(viz) <= limit:
        return viz
    out, seen = [], set()
    for h, lo, hi, state in viz:
        if (hi - lo + 1) * bins < n:
            key = (h, lo * bins // n, state)
            if key in seen:
                continue
            seen.add(key)
        out.append((h, lo, hi, state))
    return out


def ds_name():
    body = request.get_json(silent=True)
    return request.args.get("ds") or (body.get("ds") if isinstance(body, dict) else None) or "sample"


@app.errorhandler(KeyError)
def _missing(ex):
    return jsonify({"error": f"unknown dataset {ex}"}), 404


@app.route("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.route("/api/datasets")
def datasets():
    return jsonify([{"name": k, "label": config.DATASETS[k]["label"]} for k in config.available()])


_meta_cache = {}


@app.route("/api/meta")
def meta():
    e = engine(ds_name())
    key = (e.ds.name, e.idx.n)
    if key not in _meta_cache:
        _meta_cache[key] = _meta(e)
    return jsonify(_meta_cache[key])


def _meta(e):
    ds = e.ds
    with e.lock:
        n = e.idx.n
        loaded = ds.all[:n]
        span = ds.t_max - ds.t_min
        hour = max(3600, int(math.ceil(span / 400 / 3600)) * 3600)
        t0 = (ds.t_min // hour) * hour
        nb = int(math.ceil((ds.t_max - t0) / hour)) + 1
        hist_loaded, hist_pending = [0] * nb, [0] * nb
        for k, tr in enumerate(ds.all):
            (hist_loaded if k < n else hist_pending)[(tr.ts - t0) // hour] += 1
        sp = [0] * 121
        for tr in loaded:
            sp[min(120, int(tr.speed))] += 1
        trav = {}
        for tr in loaded:
            for eid in tr.eids:
                trav[eid] = trav.get(eid, 0) + 1
        presets = make_presets(ds, trav)
        starts = sorted(t.ts for t in loaded)
        best, bi, j = 0, 0, 0
        for i in range(len(starts)):
            while starts[i] - starts[j] > 7200:
                j += 1
            if i - j + 1 > best:
                best, bi = i - j + 1, j
        t_def = (starts[bi] // 900) * 900
        default_T = [t_def, t_def + 7200]
        nxt = ds.next_batch_end(n)
        nb = ds.all[n:nxt]
        next_batch = {"count": len(nb), "t_from": nb[0].ts, "t_to": max(t.te for t in nb)} if nb else None
        return {
            "next_batch": next_batch, "default_T": default_T,
            "name": ds.name, "label": ds.cfg["label"], "source": ds.cfg["source"], "tz": ds.cfg["tz"],
            "center": ds.cfg["center"], "zoom": ds.cfg["zoom"],
            "n": n, "total": len(ds.all), "traversals": sum(t.m for t in loaded),
            "nodes": len(ds.net.nodes), "edges": len(ds.net.edges),
            "t_min": ds.t_min, "t_loaded": max(t.te for t in loaded),
            "timeline": {"t0": t0, "step": hour, "loaded": hist_loaded, "pending": hist_pending},
            "speed_hist": sp, "bounds": e.params["bounds_kmh"],
            "length_max": math.ceil(max(t.length for t in loaded)), "duration_max": math.ceil(max(t.duration for t in loaded) / 60),
            "params": e.params, "presets": presets,
            "build_ms": e.build_ms, "skeleton_nodes": len(e.idx.ra.nodes),
            "can_append": n < len(ds.all),
        }


def make_presets(ds, trav):
    cell = {}
    for eid, c in trav.items():
        (x1, y1), (x2, y2) = ds.net.seg(eid)
        key = (round((x1 + x2) / 2 / 0.005), round((y1 + y2) / 2 / 0.005))
        cell[key] = cell.get(key, 0) + c
    (cx, cy), _ = max(cell.items(), key=lambda kv: kv[1])
    cx, cy = cx * 0.005, cy * 0.005
    out = []
    for name, km in (("Hotspot · 1 km", 1.0), ("Downtown · 2.5 km", 2.5), ("District · 5 km", 5.0)):
        dx = km / 2 / (111.32 * math.cos(math.radians(cy)))
        dy = km / 2 / 110.57
        out.append({"name": name, "rect": [round(cx - dx, 6), round(cy - dy, 6), round(cx + dx, 6), round(cy + dy, 6)]})
    return out


@app.route("/api/network")
def network():
    e = engine(ds_name())
    net = e.ds.net
    eids = sorted(net.edges)
    return jsonify({
        "nodes": [round(c, 5) for p in net.nodes for c in p],
        "eids": eids,
        "edges": [w for eid in eids for w in net.edges[eid]],
    })


@app.route("/api/skeleton")
def skeleton():
    e = engine(ds_name())
    return jsonify([{"id": nd.id, "kind": nd.kind, "mbr": nd.mbr} for nd in e.idx.ra.nodes])


def parse_query(body):
    def rng(x, scale=1, cast=float):
        if not x:
            return None
        a, b = sorted(x[:2])
        return (cast(round(a * scale)), cast(round(b * scale))) if cast is int else (cast(a), cast(b))

    S = body.get("S")
    S = tuple(map(float, (min(S[0], S[2]), min(S[1], S[3]), max(S[0], S[2]), max(S[1], S[3])))) if S else None
    if S and not all(map(math.isfinite, S)):
        raise ValueError("S must be finite")
    F = {}
    for k, unit in F_UNITS.items():
        r = rng((body.get("F") or {}).get(k), scale=unit, cast=int)
        if r:
            F[k] = r
    lid = body.get("id")
    return {"S": S, "T": rng(body.get("T"), cast=int), "A": rng(body.get("A"), scale=10, cast=int),
            "F": F or None, "id": int(lid) if lid not in (None, "") else None}


@app.route("/api/query", methods=["POST"])
def query():
    body = request.get_json(force=True)
    e = engine(ds_name())
    try:
        q = parse_query(body)
        attacks = {a for a in body.get("attacks") or () if a in ATTACKS}
    except (TypeError, ValueError, IndexError, KeyError, AttributeError, OverflowError) as ex:
        return jsonify({"error": f"malformed query: {ex}"}), 400
    resp, rep = e.run(q, attacks)
    ds = e.ds
    finals = set(rep["final"])
    show = rep["final"] + [i for i in rep["bad_digest"] if i not in finals] + rep["extra"]
    seen, results = set(), []
    returned = {r[0]: r for r in resp["returned"]}
    for i in show:
        if i in seen or i not in returned:
            continue
        seen.add(i)
        _, v, t = returned[i]
        tr = ds.all[i]
        dec = rep["decided"].get(i, (None, None))
        drawn = len(results) < MAX_DRAWN
        results.append({"id": i, "v": v if drawn else None, "tt": t if drawn else None, "t": [t[0], t[-1]],
                        "speed": round(tr.speed, 1), "length": round(tr.length, 2), "duration": round(tr.duration / 60, 1),
                        "rule": dec[0],
                        "status": "bad" if i in rep["bad_digest"] else "extra" if i in rep["extra"] else "ok"})
    pe = rep["plan_edges"]
    vo = rep["vo"]
    out = {
        "n": rep["n"], "version": rep["version"],
        "q": {"S": q["S"], "T": q["T"], "A": [a / 10 for a in q["A"]] if q["A"] else None,
              "F": {k: [x / F_UNITS[k] for x in r] for k, r in q["F"].items()} if q["F"] else None, "id": q["id"]},
        "plan": {"in": [k for k, v in pe.items() if v == "in"], "cross": [k for k, v in pe.items() if v == "cross"]},
        "sp": {"attacks": resp["attacks"]},
        "verify": {"ok": rep["ok"], "diagnosis": rep["diagnosis"], "steps": rep["steps"], "ms": rep["verify_ms"]},
        "metrics": {"results": len(rep["final"]),
                    "vo": {"T": vo["T"], "S": vo["S"], "L": vo["L"], "total": vo["T"] + vo["S"] + vo["L"]}},
        "results": results, "truncated": len([r for r in results if r["v"] is None]),
        "missing": rep["missing"],
        "ta_viz": thin(rep["ta_viz"], rep["n"]), "ta_counts": Counter(x[3] for x in rep["ta_viz"]),
        "sk_viz": rep["ra_viz"],
        "prune": resp.get("prune", True),
        "compare": {("on" if k else "off"): v for k, v in rep.get("compare", {}).items()},
    }
    return jsonify(out)


@app.route("/api/record")
def record():
    e = engine(ds_name())
    eid = request.args.get("eid", type=int)
    if eid not in e.ds.net.edges:
        return jsonify({"error": f"unknown road segment {request.args.get('eid')}"}), 404
    with e.lock:
        rec = e.idx.ra.records.get(eid)
        last = e.last
        viz = (last["rec_viz"].get(eid) if last else None) or {}
        rel = last is not None and eid in last["plan_edges"]
        ranges = e.bucket_ranges()
        rows, traversals = [], 0
        for j in range(len(ranges)):
            lo, hi = ranges[j]
            ch = rec.buckets.get(j) if rec else None
            vj = viz.get(j)
            row = {"j": j, "lo": max(0, lo) / 10, "hi": min(1200, hi + 1) / 10,
                   "state": "empty" if ch is None else ("chain" if isinstance(vj, list) else
                                                      "digest" if vj == "digest" else
                                                      "chain-skipped" if vj == "chain-skipped" else "untouched"),
                   "blocks": []}
            if ch:
                traversals += ch.mmr.n * e.idx.ra.beta + len(ch.open)
                states = {}
                if vj == "chain-skipped":
                    states = {k: "skipped" for k in range(len(ch.blocks))}
                    states["open"] = "skipped"
                for kind, lo_b, hi_b, iv in vj if isinstance(vj, list) else []:
                    if kind in ("opened", "skipped"):
                        for k in range(lo_b, hi_b + 1):
                            states[k] = kind
                    else:
                        states["open"] = "opened" if kind == "open-opened" else "skipped"
                for k, ids in enumerate(ch.blocks):
                    row["blocks"].append({"k": k, "lo": ids[0], "hi": ids[-1], "state": states.get(k, "none")})
                if ch.open:
                    row["blocks"].append({"k": "open", "lo": ch.open[0], "hi": ch.open[-1],
                                          "state": states.get("open", "none")})
            rows.append(row)
        return jsonify({"eid": eid, "relevant": rel, "kind": last["plan_edges"].get(eid) if rel else None,
                        "traversals": traversals, "buckets": rows, "beta": e.idx.ra.beta})


@app.route("/api/config", methods=["GET", "POST"])
def config_api():
    e = engine(ds_name())
    if request.method == "POST":
        body = request.get_json(force=True)
        if not isinstance(body, dict):
            return jsonify({"error": "malformed request"}), 400
        e.prune = bool(body.get("prune", True))
    return jsonify({"prune": e.prune})


@app.route("/api/append", methods=["POST"])
def append():
    e = engine(ds_name())
    st = e.append()
    return jsonify(st)


@app.route("/api/chain")
def chain_state():
    e = engine(ds_name())
    ch = e.chain
    return jsonify({"info": ch.info(), "history": ch.history(e.dataset_id), "blocks": ch.blocks(16),
                    "appends": e.appends[-20:],
                    "activity": list(ch.activity)[:40]})


@app.route("/api/batch")
def batch():
    e = engine(ds_name())
    if not e.last_batch:
        return jsonify({"from": None, "to": None, "paths": []})
    a, b = e.last_batch
    trs = e.ds.all[a:b]
    step = max(1, len(trs) // 400)
    return jsonify({"from": a, "to": b, "paths": [t.v for t in trs[::step]]})


@app.route("/api/chain/sp_overwrite", methods=["POST"])
def sp_overwrite():
    e = engine(ds_name())
    return jsonify(e.chain.try_publish_as_sp(e.dataset_id, e.idx.n, H("forged S"), H("forged T"), e.params_hash))


def main(host="127.0.0.1", port=8000, preload=("sample",)):
    for nm in preload:
        if nm in config.available():
            print(f"building {nm} ...", flush=True)
            engine(nm)
    print(f"VARY demo on http://{host}:{port}", flush=True)
    app.run(host=host, port=port, threaded=True, debug=False)
