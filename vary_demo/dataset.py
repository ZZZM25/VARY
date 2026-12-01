"""Road network and trajectories."""
import json
import math
import os

from . import config
from .geo import haversine_km
from .hashing import H, MerkleTree, root_from_path


class Network:
    def __init__(self, nodes, edges):
        self.nodes = [tuple(p) for p in nodes]
        self.edges = {}  # eid -> (u, v)
        self.pair = {}
        self.length = {}  # eid -> km
        for eid, u, v in edges:
            self.edges[eid] = (u, v)
            self.pair[frozenset((u, v))] = eid
            self.length[eid] = haversine_km(self.nodes[u], self.nodes[v])

    def eid(self, u, v):
        return self.pair[frozenset((u, v))]

    def seg(self, eid):
        u, v = self.edges[eid]
        return self.nodes[u], self.nodes[v]


class Trajectory:
    __slots__ = ("i", "v", "t", "eids", "length", "duration", "speed", "a", "ln", "mt", "digest")

    def __init__(self, v, t, net):
        self.v, self.t = v, t
        self.eids = [net.eid(v[k - 1], v[k]) for k in range(1, len(v))]
        self.length = sum(net.length[e] for e in self.eids)
        self.duration = t[-1] - t[0]
        self.speed = self.length / (self.duration / 3600.0) if self.duration > 0 else 0.0
        self.a = int(round(self.speed * 10))  # 0.1 km/h
        self.ln = int(round(self.length * 100))  # 0.01 km
        self.i = -1
        self.mt = self.digest = None

    @property
    def m(self):
        return len(self.v) - 1

    @property
    def ts(self):
        return self.t[0]

    @property
    def te(self):
        return self.t[-1]

    def seal(self, i):
        self.i = i
        self.mt = traversal_tree(self.v, self.t).root
        self.digest = traj_digest(len(self.v) - 1, self.t[0], self.t[-1], self.mt)


def traversal_tree(v, t):
    return MerkleTree([H(v[k - 1], v[k], t[k - 1], t[k]) for k in range(1, len(v))])


def traj_digest(m, t0, tm, mt):
    return H(m, t0, tm, mt)


def recompute_digest(v, t):
    return traj_digest(len(v) - 1, t[0], t[-1], traversal_tree(v, t).root)


def open_traversals(tr, eid, net):
    tree = traversal_tree(tr.v, tr.t)
    out = []
    for k in range(1, len(tr.v)):
        if tr.eids[k - 1] == eid:
            out.append((k, tr.v[k - 1], tr.v[k], tr.t[k - 1], tr.t[k], tree.path(k - 1)))
    return out


def verify_opening(op, digest, m, t0, tm):
    k, vp, vn, tp, tn, path = op
    if not (1 <= k <= m):
        return False
    try:
        mt = root_from_path(H(vp, vn, tp, tn), k - 1, m, path)
    except ValueError:
        return False
    return traj_digest(m, t0, tm, mt) == digest


def opening_bytes(op):
    return 20 + 32 * len(op[5])


class Dataset:
    def __init__(self, name):
        self.name = name
        self.cfg = config.DATASETS[name]
        d = os.path.join(config.DATA, name)
        with open(os.path.join(d, "network.json")) as f:
            nj = json.load(f)
        self.net = Network(nj["nodes"], nj["edges"])
        with open(os.path.join(d, "trajectories.json")) as f:
            raw = json.load(f)
        lo, hi = config.SPEED_RANGE
        trajs = []
        for r in raw:
            tr = Trajectory(r["v"], r["t"], self.net)
            if lo <= tr.speed <= hi:
                trajs.append(tr)
        trajs.sort(key=lambda x: (x.ts, x.te))
        self.all = trajs
        if self.cfg.get("initial_until"):
            self.n0 = sum(1 for x in trajs if x.ts < self.cfg["initial_until"])
        else:
            self.n0 = int(len(trajs) * self.cfg.get("initial_frac", 0.75))
        self.t_min = trajs[0].ts
        self.t_max = max(x.te for x in trajs)

    def next_batch_end(self, n_loaded):
        if n_loaded >= len(self.all):
            return n_loaded
        start = self.all[n_loaded].ts
        if self.cfg.get("initial_until") and n_loaded == self.n0:
            start = self.cfg["initial_until"]
        bs = self.cfg["batch_s"]
        end_t = (math.floor(start / bs) + 1) * bs
        k = n_loaded
        while k < len(self.all) and self.all[k].ts < end_t:
            k += 1
        return max(k, n_loaded + 1)
