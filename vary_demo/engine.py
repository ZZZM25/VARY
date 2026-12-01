"""Data owner, service provider, and client."""
import json
import threading
import time

from . import config
from .dataset import open_traversals, opening_bytes, recompute_digest, verify_opening
from .geo import clip_segment
from .hashing import H, hx
from .ratree import RATree, block_digest, verify_ra
from .vo_format import evidence_ok, trajectory_ok
from .tatree import TATree, iv_contains, leaf_ann, leaf_digest, leaf_match, merge_ann, verify_walk

ATTACKS = ("tamper", "drop", "hide", "forge", "stale")


def id_list(ids, cap=6):
    ids = [str(i) for i in ids[:cap]] + ([f"{len(ids) - cap} more"] if len(ids) > cap else [])
    if len(ids) == 1:
        return f"trajectory {ids[0]}"
    body = f"{ids[0]} and {ids[1]}" if len(ids) == 2 else ", ".join(ids[:-1]) + f", and {ids[-1]}"
    return f"trajectories {body}"


def num(k, one, many=None):
    return f"{k:,} {one if k == 1 else many or one + 's'}"


def more_text(k):
    if k <= 0:
        return ""
    return " The same holds for one more trajectory." if k == 1 else f" The same holds for {k:,} more trajectories."


def equi_depth(values, k):
    v = sorted(values)
    out = []
    for q in range(1, k):
        b = v[len(v) * q // k]
        if not out or b > out[-1]:
            out.append(b)
    return out


class Index:
    def __init__(self, ds, n, bounds):
        self.ds, self.bounds = ds, bounds
        self.ta = TATree()
        self.ra = RATree(ds.net, config.THETA, bounds, config.BETA)
        for i in range(n):
            tr = ds.all[i]
            if tr.i != i:
                tr.seal(i)
            self.ta.append(tr)
            self.ra.add(tr)
        self.ra.build_all()

    @property
    def n(self):
        return self.ta.n

    def append(self, upto):
        t0 = time.perf_counter()
        ta_written = sealed = 0
        for i in range(self.n, upto):
            tr = self.ds.all[i]
            if tr.i != i:
                tr.seal(i)
            ta_written += self.ta.append(tr)
            sealed += self.ra.add(tr)
        ra_written = self.ra.rehash()
        return {"ta_nodes": ta_written, "sealed_blocks": sealed, "ra_nodes": ra_written,
                "ms": (time.perf_counter() - t0) * 1000}


class Engine:
    def __init__(self, ds, chain):
        self.ds, self.chain = ds, chain
        self.lock = threading.RLock()
        bounds = equi_depth([t.a for t in ds.all[: ds.n0]], config.K)
        t0 = time.perf_counter()
        self.idx = Index(ds, ds.n0, bounds)
        self.build_ms = (time.perf_counter() - t0) * 1000
        self.bounds = bounds
        self.client_ra = RATree(ds.net, config.THETA, bounds, config.BETA)
        self.dataset_id = H("VARY", ds.name)
        netd = H([(round(x * 1e6), round(y * 1e6)) for x, y in ds.net.nodes],
                 sorted((e, u, v) for e, (u, v) in ds.net.edges.items()))
        self.params = {"theta": config.THETA, "K": config.K, "beta": config.BETA, "bounds_kmh": [b / 10 for b in bounds]}
        self.params_hash = H(netd, config.THETA, config.K, config.BETA, bounds)
        self.prune = True
        self.mode_stats = {}
        self.snapshots = {}
        self.snap_lock = threading.Lock()
        self.last = None
        self.appends = []
        self.last_batch = None
        self.publish()

    # data owner
    def publish(self):
        return self.chain.publish(self.dataset_id, self.idx.n, self.idx.ra.root(), self.idx.ta.root(), self.params_hash, name=self.ds.name)

    def append(self):
        with self.lock:
            n0 = self.idx.n
            upto = self.ds.next_batch_end(n0)
            if upto <= n0:
                return {"done": True}
            st = self.idx.append(upto)
            tx = self.publish()
            st.update({"from": n0, "count": upto - n0, "tx": tx})
            self.appends.append(st)
            self.last_batch = (n0, upto)
            t = threading.Timer(3.0, self.prepare_snapshot, args=(n0,))
            t.daemon = True
            t.start()
            return st

    def prepare_snapshot(self, n):
        if self.appends[-1]["from"] == n:
            self.snapshot(n)

    def snapshot(self, n):
        with self.snap_lock:
            if n not in self.snapshots:
                old = [k for k in self.snapshots if k < n]
                idx = self.snapshots[max(old)] if old else Index(self.ds, n, self.bounds)
                if idx.n < n:
                    idx.append(n)
                self.snapshots = {n: idx}
            return self.snapshots[n]

    def buckets_for(self, A):
        return {j for j, (lo, hi) in enumerate(self.bucket_ranges()) if A is None or (hi >= A[0] and lo <= A[1])}

    def bucket_ranges(self):
        b = self.bounds
        edges = [-10 ** 9] + b + [10 ** 9]
        return [(edges[j], edges[j + 1] - 1) for j in range(len(b) + 1)]

    def decide(self, edges_of_i, leaf, q, plan_edges, traj):
        ts, te, a, ln = leaf[1:]
        T, A, S = q["T"], q["A"], q["S"]
        if not leaf_match(ts, te, a, ln, None, A, q["F"]):
            return "attribute", False, None
        for e in sorted(edges_of_i, key=lambda x: (plan_edges[x] != "in", x)):
            if T is None or (T[0] <= ts and te <= T[1]):
                return "direct", True, e
        if traj is None:
            return "traversals", None, None
        v, t = traj
        net = self.ds.net
        for k in range(1, len(v)):
            e = net.pair.get(frozenset((v[k - 1], v[k])))
            if e not in edges_of_i:
                continue
            tin, tout = t[k - 1], t[k]
            if plan_edges[e] == "in":
                lo, hi = tin, tout
            else:
                u = clip_segment(net.nodes[v[k - 1]], net.nodes[v[k]], S)
                if u is None:
                    continue
                lo, hi = tin + u[0] * (tout - tin), tin + u[1] * (tout - tin)
            if lo <= T[1] and hi >= T[0]:
                return "traversals", True, e
        return "traversals", False, None

    def decide_openings(self, edges_of_i, leaf, q, plan_edges, ev, i):
        digest, ts, te = leaf[0], leaf[1], leaf[2]
        T, S = q["T"], q["S"]
        if ev is None:
            return "traversals", None, None, f"Candidate trajectory {i} needs its traversals opened, but none is sent."
        m, by_edge = ev
        net = self.ds.net
        for e, mult in sorted(edges_of_i.items()):
            ops = by_edge.get(e) or []
            if len(ops) != mult:
                return "traversals", None, None, (f"Candidate trajectory {i} traverses road segment {e} {mult} time{'s' if mult != 1 else ''}, "
                                          f"but {len(ops)} traversal{'s are' if len(ops) != 1 else ' is'} opened.")
            seen = set()
            for op in ops:
                k, vp, vn, tin, tout = op[:5]
                if k in seen or frozenset((vp, vn)) != frozenset(net.edges[e]):
                    return "traversals", None, None, f"An opened traversal of trajectory {i} is not a traversal of road segment {e}."
                seen.add(k)
                if not verify_opening(op, digest, m, ts, te):
                    return "traversals", None, None, f"An opened traversal of trajectory {i} does not match the digest in its TA-tree leaf."
                if plan_edges[e] == "in":
                    lo, hi = tin, tout
                else:
                    u = clip_segment(net.nodes[vp], net.nodes[vn], S)
                    if u is None:
                        continue
                    lo, hi = tin + u[0] * (tout - tin), tin + u[1] * (tout - tin)
                if lo <= T[1] and hi >= T[0]:
                    return "traversals", True, e, None
        return "traversals", False, None, None

    # service provider
    def sp_answer(self, q, attacks=()):
        idx = self.idx
        applied = []
        if "stale" in attacks:
            hist = self.chain.history(self.dataset_id)
            if len(hist) >= 2:
                idx = self.snapshot(hist[-2]["n"])
                applied.append({"attack": "stale", "detail": f"answered from version {len(hist) - 1}, with n = {idx.n:,}"})
        resp = {"proof_S": None, "evidence": {}, "prune": self.prune}
        if q["id"] is not None:
            i = q["id"]
            resp["proof_T"], _, _ = idx.ta.walk(None, None, False, want=[i] if 0 <= i < idx.n else [])
            results = [i] if 0 <= i < idx.n else []
        elif q["S"] is not None:
            plan_edges, need = idx.ra.plan(q["S"])
            J = self.buckets_for(q["A"])
            rt = idx.ta.walk(q["T"], None, False)[1] if q["T"] is not None else [(0, idx.n - 1)]
            resp["proof_S"] = idx.ra.prove(need, plan_edges, J, rt if resp["prune"] else [(0, idx.n - 1)])
            cands = {}
            for i, e in sp_pairs(resp["proof_S"]):
                if iv_contains(rt, i):
                    es = cands.setdefault(i, {})
                    es[e] = es.get(e, 0) + 1
            resp["proof_T"], _, _ = idx.ta.walk(q["T"], None, False, want=list(cands))
            results = []
            for i, es in cands.items():
                tr = self.ds.all[i]
                leaf = idx.ta.leaves[i]
                rule, ok, e = self.decide(es, leaf, q, plan_edges, None)
                if ok is None:
                    rule, ok, e = self.decide(es, leaf, q, plan_edges, (tr.v, tr.t))
                    if not ok:
                        resp["evidence"][i] = (tr.m, {e2: open_traversals(tr, e2, self.ds.net) for e2 in sorted(es)})
                if ok:
                    results.append(i)
        else:
            resp["proof_T"], _, results = idx.ta.walk(q["T"], q["A"], True, F=q["F"])
        returned = [[i, list(self.ds.all[i].v), list(self.ds.all[i].t)] for i in sorted(results)]
        resp["returned"] = returned
        self.apply_attacks(q, resp, applied, attacks)
        resp["attacks"] = applied
        return resp

    def apply_attacks(self, q, resp, applied, attacks):
        ret, added = resp["returned"], set()
        if "forge" in attacks:
            hit = forge_leaf(resp, q)
            if hit is not None:
                detail = f"changed an attribute in the TA-tree leaf of trajectory {hit}"
                if hit not in {r[0] for r in ret}:
                    tr = self.ds.all[hit]
                    ret.append([hit, list(tr.v), list(tr.t)])
                    detail += " and added it to the answer"
                    added.add(hit)
                applied.append({"attack": "forge", "detail": detail})
        if "hide" in attacks and ret:
            what, hidden = hide_result(resp, {r[0] for r in ret} - added)
            if what:
                resp["returned"] = ret = [r for r in ret if r[0] not in hidden]
                applied.append({"attack": "hide", "detail": f"skipped {what} and thus hid {id_list(sorted(hidden))}"})
        if "drop" in attacks and ret:
            gone = ret.pop(len(ret) // 2)
            applied.append({"attack": "drop", "detail": f"removed trajectory {gone[0]} from the answer"})
        if "tamper" in attacks and ret:
            r = ret[0]
            k = len(r[2]) // 2
            r[2] = list(r[2])
            r[2][k] += 97
            applied.append({"attack": "tamper", "detail": f"shifted timestamp {k} of trajectory {r[0]} by 97 s"})

    # client
    def verify(self, q, resp):
        steps, t_all = [], time.perf_counter()
        resp = {"proof_T": None, "proof_S": None, "evidence": None, "returned": None, **(resp if type(resp) is dict else {})}
        latest = self.chain.latest(self.dataset_id)
        self.chain.log_read("client", self.dataset_id, latest["version"])
        n, rootS, rootT = latest["n"], bytes.fromhex(latest["rootS"][2:]), bytes.fromhex(latest["rootT"][2:])

        def step(key, title, ok, msg, t, **kw):
            steps.append(dict(key=key, title=title, ok=ok, msg=msg, ms=(time.perf_counter() - t) * 1000, **kw))

        t = t_all
        par_ok = latest.get("params") == "0x" + self.params_hash.hex()
        step("chain", "Read the latest version on chain", par_ok,
             f"version {latest['version']}, n = {n:,}, block {latest['block']}" if par_ok else
             f"The public parameters committed in version {latest['version']} differ from those that the client uses.", t,
             detail={"rootS": latest["rootS"], "rootT": latest["rootT"]})

        t = time.perf_counter()
        ra_pub = self.client_ra
        plan_edges, need, J = {}, set(), set()
        if q["id"] is not None:
            mode, plan_msg = "lookup", f"lookup of trajectory {q['id']} by one inclusion proof in the TA-tree"
        elif q["S"] is not None:
            mode = "S"
            plan_edges, need = ra_pub.plan(q["S"])
            J = self.buckets_for(q["A"])
            nin = sum(1 for v in plan_edges.values() if v == "in")
            plan_msg = (f"{num(len(need), 'skeleton node')} · {num(nin, 'road segment')} inside S and {len(plan_edges) - nin:,} crossing it · "
                        f"bucket{'s' if len(J) != 1 else ''} {fmt_buckets(J)}" + ("" if resp.get("prune", True) else " · without skipping by identifier intervals"))
        else:
            mode = "noS"
            plan_msg = "the TA-tree alone, pruned on " + (" and ".join(
                x for x, on in (("lifetimes", q["T"] is not None), ("attribute ranges", q["A"] is not None or q["F"])) if on)
                or "nothing, i.e., a full scan")
        step("plan", "Derive the access plan from public information", True, plan_msg, t)

        t = time.perf_counter()
        ta_res = verify_walk(resp["proof_T"], n, None if mode == "lookup" else q["T"],
                             q["A"] if mode == "noS" else None, mode, q["F"] if mode == "noS" else None)
        root_ok = ta_res["root"] == rootT
        hidden = mode == "lookup" and 0 <= q["id"] < n and q["id"] not in ta_res["leaves"]
        ok_t = not ta_res["errors"] and root_ok and not hidden
        st = ta_res["stats"]
        msg = (f"{num(st['pruned'], 'node')} pruned, {st['certified']:,} certified, and {st['opened']:,} opened · {num(st['leaves'], 'leaf', 'leaves')}"
               + (f" · Rt as {len(ta_res['rt'])} interval{'s' if len(ta_res['rt']) != 1 else ''}" if mode == "S" else ""))
        if ta_res["errors"]:
            msg = ta_res["errors"][0]
        elif not root_ok:
            msg = f"The recomputed root {hx(ta_res['root'])} of the TA-tree differs from the root {hx(rootT)} on chain."
        elif hidden:
            msg = (f"The answer is incomplete, because the VO does not reveal the TA-tree leaf of trajectory {q['id']}, "
                   f"although {q['id']} < n = {n:,}.")
        step("ta", "Replay the TA-tree walk and recompute its root", ok_t, msg, t, root=hx(ta_res["root"], 64) if ta_res["root"] else None)

        ra_res = None
        ok_s = True
        if mode == "S":
            t = time.perf_counter()
            rt = ta_res["rt"] if q["T"] is not None else [(0, n - 1)]
            ra_res = verify_ra(resp["proof_S"], ra_pub, need, plan_edges, J, rt if resp.get("prune", True) else [(0, n - 1)])
            ok_s = not ra_res["errors"] and ra_res["root"] == rootS
            s = ra_res["stats"]
            msg = (f"{num(s['records'], 'record')} · {num(s['chains'], 'chain')} walked and {s['chains_skipped']:,} skipped as a whole · "
                   f"{num(s['blocks_opened'], 'block')} opened and {s['blocks_skipped']:,} skipped · {num(s['bucket_hashes'], 'bucket-tree digest')}")
            if ra_res["errors"]:
                msg = ra_res["errors"][0]
            elif not ok_s:
                msg = f"The recomputed root {hx(ra_res['root'])} of the RA-tree differs from the root {hx(rootS)} on chain."
            step("ra", "Replay the RA-tree and recompute its root", ok_s, msg, t, root=hx(ra_res["root"], 64))

        t = time.perf_counter()
        rules = {"attribute": 0, "direct": 0, "traversals": 0}
        decided, cand_errors, accepted = {}, [], set()
        returned, malformed = {}, type(resp["returned"]) is not list
        for r in [] if malformed else resp["returned"]:
            if trajectory_ok(r) and r[0] not in returned:
                returned[r[0]] = (r[1], r[2])
            else:
                malformed = True
        evidence = resp["evidence"] if evidence_ok(resp["evidence"]) else None
        if evidence is None:
            evidence = {}
            cand_errors.append("The opened traversals in the VO are malformed.")
        n_rs = 0
        if mode == "S":
            cands = {}
            rt = ta_res["rt"] if q["T"] is not None else [(0, n - 1)]
            rs = set()
            for i, e in ra_res["pairs"]:
                rs.add(i)
                if iv_contains(rt, i):
                    es = cands.setdefault(i, {})
                    es[e] = es.get(e, 0) + 1
            n_rs = len(rs)
            for i, es in cands.items():
                leaf = ta_res["leaves"].get(i)
                if leaf is None:
                    cand_errors.append(f"Candidate trajectory {i} comes without its TA-tree leaf.")
                    continue
                rule, ok, e = self.decide(es, leaf, q, plan_edges, None)
                if ok is None:
                    if i not in returned:
                        rule, ok, e, err = self.decide_openings(es, leaf, q, plan_edges, evidence.get(i), i)
                        if err:
                            cand_errors.append(err)
                            continue
                    elif recompute_digest(*returned[i]) == leaf[0]:
                        rule, ok, e = self.decide(es, leaf, q, plan_edges, returned[i])
                    else:
                        continue
                rules[rule] += 1
                decided[i] = (rule, e)
                if ok:
                    accepted.add(i)
            msg = (f"|Rs| = {n_rs:,} · {num(len(cands), 'candidate')}: {rules['attribute']:,} rejected for their attributes, "
                   f"{rules['direct']:,} accepted directly, and {rules['traversals']:,} decided from their traversals · "
                   f"{len(accepted):,} accepted")
            if cand_errors:
                msg = cand_errors[0]
            step("cand", "Recompute the decision on every candidate", not cand_errors, msg, t)
        elif mode == "noS":
            accepted = set(ta_res["matches"])
            for i in accepted:
                decided[i] = ("TA", None)
        else:
            accepted = {q["id"]} if q["id"] in ta_res["leaves"] else set()
            for i in accepted:
                decided[i] = ("ID", None)

        t = time.perf_counter()
        claimed = returned
        bad_digest = []
        no_leaf = []
        for i, (v, ts) in claimed.items():
            leaf = ta_res["leaves"].get(i)
            if leaf is None:
                no_leaf.append(i)
            elif recompute_digest(v, ts) != leaf[0]:
                bad_digest.append(i)
        bad_digest += no_leaf
        missing = sorted(accepted - set(claimed))
        extra = sorted(set(claimed) - accepted)
        res_ok = not malformed and not bad_digest and not missing and not extra
        if malformed:
            msg = "The answer is unsound, because it holds a malformed or repeated trajectory."
        elif no_leaf and len(no_leaf) == len(bad_digest):
            msg = ("The returned trajectory has" if len(no_leaf) == 1 else f"{len(no_leaf):,} returned trajectories have") + \
                " no verified TA-tree leaf to be checked against."
        elif bad_digest:
            first = [i for i in bad_digest if i not in no_leaf][0]
            msg = (f"The answer is unsound, because trajectory {first} does not match the digest in its TA-tree leaf."
                   + more_text(len(bad_digest) - 1))
        elif missing:
            msg = (f"The answer is incomplete, because trajectory {missing[0]} satisfies the query but is missing."
                   + more_text(len(missing) - 1))
        elif extra:
            msg = f"The answer is unsound, because trajectory {extra[0]} is returned but does not satisfy the query."
        else:
            msg = (f"all {len(claimed):,} match their TA-tree leaves" if len(claimed) != 1
                   else "the trajectory matches its TA-tree leaf") + ", none is missing, and none is extra"
        if mode != "S" and cand_errors:
            res_ok, msg = False, cand_errors[0]
        step("results", "Check every returned trajectory against its TA-tree leaf", res_ok, msg, t)

        final = sorted(i for i in claimed if i in accepted and i not in bad_digest)

        ok = all(s["ok"] for s in steps)
        diag = None
        if not ok:
            diag = self.diagnose_stale(q, resp, self.chain.history(self.dataset_id)) if (not ok_t or not ok_s) else None
        vo = {"T": ta_res["stats"]["bytes"], "S": ra_res["stats"]["bytes"] if ra_res else 0,
              "L": sum(8 + sum(opening_bytes(op) for ops in ev[1].values() for op in ops)
                       for ev in evidence.values())}
        return {"ok": ok, "diagnosis": diag, "steps": steps,
                "verify_ms": (time.perf_counter() - t_all) * 1000, "vo": vo,
                "final": final, "decided": decided, "missing": missing, "extra": extra, "bad_digest": bad_digest,
                "ta_viz": ta_res["viz"], "ra_viz": ra_res["viz_sk"] if ra_res else {},
                "rec_viz": ra_res["viz_rec"] if ra_res else {}, "plan_edges": plan_edges,
                "n": n, "version": latest["version"],
                "ra_stats": ra_res["stats"] if ra_res else {}}

    def diagnose_stale(self, q, resp, hist):
        mode = "lookup" if q["id"] is not None else ("S" if q["S"] is not None else "noS")
        for h in reversed(hist[:-1]):
            ta_res = verify_walk(resp["proof_T"], h["n"], None if mode == "lookup" else q["T"],
                                 q["A"] if mode == "noS" else None, mode, q["F"] if mode == "noS" else None)
            if ta_res["errors"] or hx(ta_res["root"], 64) != h["rootT"]:
                continue
            if mode == "S":
                plan_edges, need = self.client_ra.plan(q["S"])
                J = self.buckets_for(q["A"])
                rt = ta_res["rt"] if q["T"] is not None else [(0, h["n"] - 1)]
                ra_res = verify_ra(resp["proof_S"], self.client_ra, need, plan_edges, J,
                                   rt if resp.get("prune", True) else [(0, h["n"] - 1)])
                if ra_res["errors"] or hx(ra_res["root"], 64) != h["rootS"]:
                    continue
            return (f"The answer is stale, because the VO reproduces the roots of version {h['version']}, with n = {h['n']:,}, "
                    f"while the latest version is {hist[-1]['version']}.")
        return None

    def run(self, q, attacks=()):
        with self.lock:
            resp = self.sp_answer(q, attacks)
            rep = self.verify(q, resp)
            if not resp["attacks"]:
                self.last = rep
            if q["S"] is not None and q["id"] is None and not resp["attacks"] and rep["ok"]:
                key = (q["S"], q["T"], q["A"], json.dumps(q["F"], sort_keys=True), rep["version"])
                self.mode_stats.setdefault(key, {})[resp["prune"]] = {
                    "vo": sum(rep["vo"].values()), "verify_ms": rep["verify_ms"],
                    "blocks_opened": rep["ra_stats"].get("blocks_opened")}
                rep["compare"] = dict(self.mode_stats[key])
            return resp, rep


def opened_blocks(proof):
    if isinstance(proof, tuple) and proof and proof[0] == "B":
        yield proof[2]
    elif isinstance(proof, (tuple, list)):
        for x in proof:
            yield from opened_blocks(x)
    elif isinstance(proof, dict):
        for x in proof.values():
            yield from opened_blocks(x)


def sp_pairs(proof):
    out = []

    def chain(cp, e):
        def rec(p):
            if p[0] == "B":
                out.extend((i, e) for i in p[2])
            elif p[0] == "O":
                rec(p[3])
                rec(p[4])
        for p in cp[2]:
            rec(p)
        if cp[3] is not None and cp[3][0] == "B":
            out.extend((i, e) for i in cp[3][2])

    def rec(p):
        if p is None or p[0] == "S":
            return
        if p[0] == "I":
            for c in p[2]:
                rec(c)
            return
        for e, (bitmap, opened, mp) in p[2].values():
            for x in opened.values():
                if x[0] == "C":
                    chain(x, e)

    rec(proof)
    return out


def forge_leaf(resp, q):
    F, found = q["F"] or {}, []
    returned = {r[0] for r in resp["returned"]}

    def move(x, rng):
        return x if rng is None else min(max(x, rng[0]), rng[1])

    def match(p):
        _, j, ht, ts, te, a, ln = p
        a2, ln2 = move(a, q["A"]), move(ln, F.get("length"))
        if (a2 != a) != (ln2 != ln) and leaf_match(ts, te, a2, ln2, q["T"], q["A"], q["F"]):
            return ("L", j, ht, ts, te, a2, ln2)
        return None

    def result(p):
        return p[:5] + (p[5] + 55, p[6]) if p[1] in returned else None

    for forge in (match, result):
        def rec(p):
            if p[0] == "L" and not found:
                p2 = forge(p)
                if p2 is not None:
                    found.append(p[1])
                    return p2
            if p[0] == "O" and not found:
                return ("O", p[1], p[2], rec(p[3]), rec(p[4]))
            return p

        resp["proof_T"] = [rec(p) for p in resp["proof_T"]]
        if found:
            return found[0]
    return None


def hide_result(resp, results):
    if resp["proof_S"] is not None:
        blocks = {}
        for ids in opened_blocks(resp["proof_S"]):
            for i in results.intersection(ids):
                blocks[i] = blocks.get(i, 0) + 1
        if not blocks:
            return None, set()
        target = min(blocks, key=lambda i: (blocks[i], i))

        def forged(ids):
            return (ids[-1] + 10 ** 6, ids[-1] + 10 ** 6 + len(ids))

        def chain(cp):
            def rec(p):
                if p[0] == "B" and target in p[2]:
                    return ("S", 0, p[1], block_digest(p[2]), forged(p[2]))
                if p[0] == "O":
                    return ("O", p[1], p[2], rec(p[3]), rec(p[4]))
                return p
            op = cp[3]
            if op is not None and op[0] == "B" and target in op[2]:
                op = ("S", None, None, block_digest(op[2]), forged(op[2]))
            return ("C", cp[1], [rec(p) for p in cp[2]], op)

        def rec(p):
            if p is None or p[0] == "S":
                return p
            if p[0] == "I":
                return ("I", p[1], [rec(c) for c in p[2]])
            opened = {pos: (e, (bitmap, {j: chain(x) if x[0] == "C" else x for j, x in b.items()}, mp))
                      for pos, (e, (bitmap, b, mp)) in p[2].items()}
            return ("F", p[1], opened, p[3])

        resp["proof_S"] = rec(resp["proof_S"])
        remaining = {i for i, _ in sp_pairs(resp["proof_S"])}
        k = blocks[target]
        what = f"the {k} blocks that hold trajectory {target}" if k > 1 else f"the block that holds trajectory {target}"
        return what + (" under forged identifier intervals" if k > 1 else " under a forged identifier interval"), results - remaining

    hit = []
    hidden = set()

    def rec(p):
        if hidden or p[0] in ("S", "L"):
            return p
        leaves = []
        collect_leaves(p, leaves)
        h = results.intersection(leaves)
        if h and p[1] <= 4:
            hidden.update(h)
            hit.append(f"the TA-tree node over [{leaves[0]}, {leaves[-1]}] under a forged summary")
            d, _ = ta_digest(p)
            return ("S", p[1], p[2], d, (0, 0, 0) + (-1,) * 7)
        return ("O", p[1], p[2], rec(p[3]), rec(p[4]))

    resp["proof_T"] = [rec(p) for p in resp["proof_T"]]
    return (hit[0] if hit else None), hidden


def collect_leaves(p, out):
    if p[0] == "L":
        out.append(p[1])
    elif p[0] == "O":
        collect_leaves(p[3], out)
        collect_leaves(p[4], out)


def ta_digest(p):
    if p[0] == "S":
        return p[3], p[4]
    if p[0] == "L":
        return leaf_digest(*p[2:]), leaf_ann(*p[3:])
    dl, al = ta_digest(p[3])
    dr, ar = ta_digest(p[4])
    return H(dl, al, dr, ar), merge_ann(al, ar)


def fmt_buckets(J):
    js = sorted(J)
    if not js:
        return "none"
    if js == list(range(js[0], js[-1] + 1)) and len(js) > 2:
        return f"B{js[0]}–B{js[-1]}"
    return ", ".join(f"B{j}" for j in js)
