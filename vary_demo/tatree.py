"""TA-tree.

Proof nodes:
  ("S", h, j, digest, summary)
  ("O", h, j, left, right)
  ("L", j, h(Tr), ts, te, a, ln)
"""
import bisect

from .hashing import H
from .mmr import AMMR, mmr_root, node_range, peaks_of
from .vo_format import ta_ok

SUM_BYTES = 32 + 40
LEAF_BYTES = 32 + 16
FURTHER = {"length": 6, "duration": 8}


def merge_ann(x, y):
    return (min(x[0], y[0]), max(x[1], y[1]), min(x[2], y[2]), max(x[3], y[3]), min(x[4], y[4]), max(x[5], y[5]),
            min(x[6], y[6]), max(x[7], y[7]), min(x[8], y[8]), max(x[9], y[9]))


def leaf_ann(ts, te, a, ln):
    return (ts, ts, te, te, a, a, ln, ln, te - ts, te - ts)


def leaf_digest(h_tr, ts, te, a, ln):
    return H(h_tr, ts, te, a, ln)


def classify(ann, T, A, F=None):
    if T is not None and (ann[3] < T[0] or ann[0] > T[1]):
        return "disjoint"
    if A is not None and (ann[5] < A[0] or ann[4] > A[1]):
        return "disjoint"
    inside = ((T is None or (ann[1] <= T[1] and ann[2] >= T[0]))
              and (A is None or (ann[4] >= A[0] and ann[5] <= A[1])))
    for key, (lo, hi) in (F or {}).items():
        p = FURTHER[key]
        if ann[p + 1] < lo or ann[p] > hi:
            return "disjoint"
        inside = inside and ann[p] >= lo and ann[p + 1] <= hi
    return "contained" if inside else "mixed"


def leaf_match(ts, te, a, ln, T, A, F=None):
    return classify(leaf_ann(ts, te, a, ln), T, A, F) == "contained"


class TATree:
    def __init__(self):
        self.mmr = AMMR(merge_ann)
        self.leaves = []  # (h(Tr), ts, te, a, ln)

    @property
    def n(self):
        return self.mmr.n

    def append(self, tr):
        leaf = (tr.digest, tr.ts, tr.te, tr.a, tr.ln)
        self.leaves.append(leaf)
        return self.mmr.append(leaf_digest(*leaf), leaf_ann(*leaf[1:]))

    def root(self):
        return self.mmr.root()

    def walk(self, T, A, open_contained, want=(), F=None):
        want = sorted(set(want))
        rt, match = [], []

        def needs(lo, hi):
            k = bisect.bisect_left(want, lo)
            return k < len(want) and want[k] <= hi

        def rec(h, j):
            lo, hi = node_range(h, j)
            d, ann = self.mmr.node(h, j)
            c = classify(ann, T, A, F)
            need = needs(lo, hi)
            if h == 0:
                if c == "contained":
                    rt.append((j, j))
                    match.append(j)
                return ("L", j, *self.leaves[j])
            if c == "disjoint" and not need:
                return ("S", h, j, d, ann)
            if c == "contained" and not open_contained and not need:
                rt.append((lo, hi))
                return ("S", h, j, d, ann)
            return ("O", h, j, rec(h - 1, 2 * j), rec(h - 1, 2 * j + 1))

        proof = [rec(h, j) for h, j in peaks_of(self.n)]
        return proof, merge_intervals(rt), match


def merge_intervals(ivs):
    out = []
    for lo, hi in sorted(ivs):
        if out and lo <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


def iv_meets(iv, rt):
    k = bisect.bisect_left(rt, (iv[0] + 1,)) - 1
    if k >= 0 and rt[k][1] >= iv[0]:
        return True
    return k + 1 < len(rt) and rt[k + 1][0] <= iv[1]


def iv_contains(rt, i):
    return iv_meets((i, i), rt)


def verify_walk(proof, n, T, A, mode, F=None):
    """mode: "S" (with a spatial range), "noS" (without one), or "lookup"."""
    errors, rt, leaves, matches, viz = [], [], {}, [], []
    stats = {"pruned": 0, "certified": 0, "opened": 0, "leaves": 0, "bytes": 0}
    if not ta_ok(proof):
        return {"root": None, "rt": [], "leaves": {}, "matches": [], "stats": stats, "viz": [],
                "errors": ["The TA-tree part of the VO is malformed."]}
    shape = peaks_of(n)
    if [(p[1], p[2]) if p[0] != "L" else (0, p[1]) for p in proof] != shape:
        return {"root": None, "rt": [], "leaves": {}, "matches": [], "stats": stats, "viz": [],
                "errors": [f"The peaks in the TA-tree part of the VO do not match an MMR with n = {n:,} leaves."]}

    def rec(p, h, j):
        lo, hi = node_range(h, j)
        kind = p[0]
        if kind == "S":
            _, ph, pj, d, ann = p
            if (ph, pj) != (h, j):
                errors.append(f"TA-tree node ({h}, {j}) is misplaced.")
            c = classify(ann, T, A, F)
            stats["bytes"] += SUM_BYTES
            if c == "mixed":
                errors.append(f"The TA-tree node over [{lo}, {hi}] partly matches but is not opened.")
            elif c == "contained":
                if mode == "S":
                    rt.append((lo, hi))
                    stats["certified"] += 1
                    viz.append((h, lo, hi, "certified"))
                elif mode == "noS":
                    errors.append(f"The TA-tree node over [{lo}, {hi}] matches, but its leaves are not revealed.")
                else:
                    stats["pruned"] += 1
                    viz.append((h, lo, hi, "pruned"))
            else:
                stats["pruned"] += 1
                viz.append((h, lo, hi, "pruned"))
            return d, ann
        if kind == "L":
            _, pj, ht, ts, te, a, ln = p
            if h != 0 or pj != j:
                errors.append(f"TA-tree leaf {pj} is misplaced.")
            stats["leaves"] += 1
            stats["bytes"] += LEAF_BYTES
            leaves[j] = (ht, ts, te, a, ln)
            ok = leaf_match(ts, te, a, ln, T, A, F)
            if ok:
                rt.append((j, j))
                matches.append(j)
            viz.append((0, j, j, "match" if ok else "reject"))
            return leaf_digest(ht, ts, te, a, ln), leaf_ann(ts, te, a, ln)
        _, ph, pj, l, r = p
        if (ph, pj) != (h, j) or h == 0:
            errors.append(f"TA-tree node ({h}, {j}) is misplaced.")
            return b"", (0,) * 10
        stats["opened"] += 1
        viz.append((h, lo, hi, "opened"))
        dl, al = rec(l, h - 1, 2 * j)
        dr, ar = rec(r, h - 1, 2 * j + 1)
        return H(dl, al, dr, ar), merge_ann(al, ar)

    peaks = [rec(p, h, j) for p, (h, j) in zip(proof, shape)]
    return {"root": mmr_root(n, peaks), "rt": merge_intervals(rt), "leaves": leaves, "matches": matches,
            "errors": errors, "stats": stats, "viz": viz}
