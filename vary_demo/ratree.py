"""RA-tree.

Proof nodes:
  skeleton: ("S", id, digest), ("I", id, children), or ("F", id, {position: (edge, record)}, multiproof)
  record:   (bitmap, {position: chain}, multiproof)
  chain:    ("S", root, interval) or ("C", number of sealed blocks, peaks, open block)
  block:    ("B", j, identifiers), ("S", h, j, digest, interval), or ("O", h, j, left, right)
"""
import bisect

from .geo import clip_segment, inside, mbr_meets
from .hashing import H, ZERO, MerkleTree, merkle_root_from
from .mmr import AMMR, mmr_root, node_range, peaks_of
from .tatree import iv_meets
from .vo_format import ra_ok

SK_BYTES = 32
SIB_BYTES = 32


def merge2(x, y):
    return (min(x[0], y[0]), max(x[1], y[1]))


def block_digest(ids):
    return H(ids[0], ids[-1], len(ids), ids)


def chain_root(c, mroot, open_digest, open_iv):
    return H(c, mroot, open_digest or ZERO, open_iv)


def mbr_enc(m):
    return tuple(int(round(x * 1e6)) for x in m) if m else (0, 0, 0, 0)


class Chain:
    __slots__ = ("mmr", "blocks", "open")

    def __init__(self):
        self.mmr = AMMR(merge2)
        self.blocks = []
        self.open = []

    def add(self, i, beta):
        self.open.append(i)
        if len(self.open) < beta:
            return False
        ids, self.open = self.open, []
        self.blocks.append(ids)
        self.mmr.append(block_digest(ids), (ids[0], ids[-1]))
        return True

    def root(self):
        o = self.open
        return chain_root(self.mmr.n, self.mmr.root(), block_digest(o) if o else None, (o[0], o[-1]) if o else (-1, -1))

    def interval(self):
        lo = self.blocks[0][0] if self.blocks else self.open[0]
        hi = self.open[-1] if self.open else self.blocks[-1][-1]
        return (lo, hi)

    def leaf(self):
        return H(self.root(), self.interval())


class Record:
    __slots__ = ("buckets", "_d", "_tree")

    def __init__(self):
        self.buckets = {}
        self._d = self._tree = None

    def bitmap(self):
        return sum(1 << j for j in self.buckets)

    def order(self):
        return sorted(self.buckets)

    def tree(self):
        if self._tree is None:
            self._tree = MerkleTree([self.buckets[j].leaf() for j in self.order()])
        return self._tree

    def digest(self):
        if self._d is None:
            self._d = H(self.bitmap(), self.tree().root)
        return self._d


class SkNode:
    __slots__ = ("id", "kind", "depth", "mbr", "children", "edges", "pos", "tree", "digest", "parent")

    def __init__(self, id_, kind, depth, parent):
        self.id, self.kind, self.depth, self.parent = id_, kind, depth, parent
        self.mbr = None
        self.children = [None, None, None]
        self.edges, self.pos = [], {}
        self.tree = None
        self.digest = ZERO


def build_skeleton(net, theta):
    nodes = []

    def new(kind, depth, parent):
        nd = SkNode(len(nodes), kind, depth, parent)
        nodes.append(nd)
        return nd

    def edge_mbr(eids):
        if not eids:
            return None
        xs, ys = [], []
        for e in eids:
            u, v = net.edges[e]
            xs += [net.nodes[u][0], net.nodes[v][0]]
            ys += [net.nodes[u][1], net.nodes[v][1]]
        return (min(xs), min(ys), max(xs), max(ys))

    def leaf(kind, eids, depth, parent):
        nd = new(kind, depth, parent)
        nd.edges = sorted(eids)
        nd.pos = {e: k for k, e in enumerate(nd.edges)}
        nd.mbr = edge_mbr(nd.edges)
        return nd

    def split_coordinate(V, deg, axis):
        coords, sums = [], []
        for w in sorted(V, key=lambda w: net.nodes[w][axis]):
            c = net.nodes[w][axis]
            if coords and coords[-1] == c:
                sums[-1] += deg.get(w, 0)
            else:
                coords.append(c)
                sums.append(deg.get(w, 0))
        if len(coords) < 2:
            return None
        total = sum(sums)
        best, bc, acc = None, None, 0
        for c, s in zip(coords[:-1], sums[:-1]):
            acc += s
            diff = abs(2 * acc - total)
            if best is None or diff < best:
                best, bc = diff, c
        return bc

    def rec(V, E, depth, parent):
        if len(V) <= theta or not E:
            return leaf("leaf", E, depth, parent)
        xs = [net.nodes[v][0] for v in V]
        ys = [net.nodes[v][1] for v in V]
        deg = {}
        for e in E:
            for w in net.edges[e]:
                deg[w] = deg.get(w, 0) + 1
        first = 0 if (max(xs) - min(xs)) >= (max(ys) - min(ys)) else 1
        axis, cut = first, None
        for axis in (first, 1 - first):
            cut = split_coordinate(V, deg, axis)
            if cut is not None:
                break
        if cut is None:
            return leaf("leaf", E, depth, parent)
        nd = new("internal", depth, parent)
        left = {w for w in V if net.nodes[w][axis] <= cut}
        Vl = [w for w in V if w in left]
        Vr = [w for w in V if w not in left]
        el, er, eb = [], [], []
        for e in E:
            u, v = net.edges[e]
            (el if u in left and v in left else er if u not in left and v not in left else eb).append(e)
        nd.children[0] = rec(Vl, el, depth + 1, nd)
        if eb:
            nd.children[1] = leaf("crossing", eb, depth + 1, nd)
        nd.children[2] = rec(Vr, er, depth + 1, nd)
        ms = [c.mbr for c in nd.children if c and c.mbr]
        nd.mbr = (min(m[0] for m in ms), min(m[1] for m in ms), max(m[2] for m in ms), max(m[3] for m in ms)) if ms else None
        return nd

    root = rec(list(range(len(net.nodes))), sorted(net.edges), 0, None)
    return root, nodes


class RATree:
    def __init__(self, net, theta, bounds, beta):
        self.net, self.bounds, self.beta = net, bounds, beta
        self.K = len(bounds) + 1
        self.root_node, self.nodes = build_skeleton(net, theta)
        self.leaf_of = {}
        for nd in self.nodes:
            if nd.kind != "internal":
                for e in nd.edges:
                    self.leaf_of[e] = nd
        self.records = {}
        self.dirty = set()

    def bucket(self, a):
        return bisect.bisect_right(self.bounds, a)

    def add(self, tr):
        j = self.bucket(tr.a)
        sealed = 0
        for e in tr.eids:
            rec = self.records.get(e)
            if rec is None:
                rec = self.records[e] = Record()
            ch = rec.buckets.get(j)
            if ch is None:
                ch = rec.buckets[j] = Chain()
            sealed += ch.add(tr.i, self.beta)
            rec._d = rec._tree = None
            self.dirty.add(e)
        return sealed

    def rehash(self):
        leaves = {self.leaf_of[e] for e in self.dirty}
        self.dirty = set()
        rewritten = 0
        for nd in leaves:
            old = nd.tree.levels if nd.tree else None
            nd.tree = MerkleTree([H(e, self.records[e].digest() if e in self.records else Record().digest()) for e in nd.edges])
            if old:
                rewritten += sum(1 for lv, row in enumerate(nd.tree.levels) for k, h in enumerate(row) if old[lv][k] != h)
            else:
                rewritten += sum(len(r) for r in nd.tree.levels)
            nd.digest = H(mbr_enc(nd.mbr), nd.tree.root)
        ups = set()
        for nd in leaves:
            p = nd.parent
            while p is not None and p.id not in ups:
                ups.add(p.id)
                p = p.parent
        for nid in sorted(ups, key=lambda i: -self.nodes[i].depth):
            nd = self.nodes[nid]
            nd.digest = H(mbr_enc(nd.mbr), [c.digest if c else ZERO for c in nd.children])
        return rewritten + len(leaves) + len(ups)

    def build_all(self):
        self.dirty = set(self.leaf_of)
        self.rehash()

    def root(self):
        return self.root_node.digest

    def plan(self, S):
        edges, need = {}, set()

        def rec(nd):
            if nd is None or not mbr_meets(nd.mbr, S):
                return False
            if nd.kind == "internal":
                hit = False
                for c in nd.children:
                    hit |= rec(c)
            else:
                hit = False
                for e in nd.edges:
                    p, q = self.net.seg(e)
                    if inside(p, S) and inside(q, S):
                        edges[e] = "in"
                        hit = True
                    elif clip_segment(p, q, S) is not None:
                        edges[e] = "cross"
                        hit = True
            if hit:
                need.add(nd.id)
            return hit

        rec(self.root_node)
        return edges, need

    def prove(self, need, plan_edges, J, rt):
        def chain_proof(ch):
            def rec(h, j):
                d, iv = ch.mmr.node(h, j)
                if not iv_meets(iv, rt):
                    return ("S", h, j, d, iv)
                if h == 0:
                    return ("B", j, ch.blocks[j])
                return ("O", h, j, rec(h - 1, 2 * j), rec(h - 1, 2 * j + 1))

            peaks = [rec(h, j) for h, j in peaks_of(ch.mmr.n)]
            o = ch.open
            if not o:
                op = None
            elif iv_meets((o[0], o[-1]), rt):
                op = ("B", None, list(o))
            else:
                op = ("S", None, None, block_digest(o), (o[0], o[-1]))
            return ("C", ch.mmr.n, peaks, op)

        def record_proof(e):
            rec = self.records.get(e) or Record()
            order = rec.order()
            opened = {}
            for pos, j in enumerate(order):
                if j not in J:
                    continue
                ch = rec.buckets[j]
                iv = ch.interval()
                opened[pos] = ("S", ch.root(), iv) if not iv_meets(iv, rt) else chain_proof(ch)
            if not order:
                return (0, {}, [])
            if not opened:
                return (rec.bitmap(), {}, rec.tree().root)
            return (rec.bitmap(), opened, rec.tree().multiproof(sorted(opened)))

        def rec(nd):
            if nd.id not in need:
                return ("S", nd.id, nd.digest)
            if nd.kind == "internal":
                return ("I", nd.id, [rec(c) if c else None for c in nd.children])
            opened = {nd.pos[e]: (e, record_proof(e)) for e in nd.edges if e in plan_edges}
            return ("F", nd.id, opened, nd.tree.multiproof(sorted(opened)))

        return rec(self.root_node)


def verify_ra(proof, ra_public, need, plan_edges, J, rt):
    errors, pairs, viz_sk, viz_rec = [], [], {}, {}
    st = {"sk_pruned": 0, "sk_opened": 0, "records": 0, "chains": 0, "bucket_hashes": 0, "chains_skipped": 0,
          "blocks_opened": 0, "blocks_skipped": 0, "bytes": 0}
    beta = ra_public.beta
    if not ra_ok(proof):
        return {"root": None, "pairs": [], "errors": ["The RA-tree part of the VO is malformed."], "stats": st,
                "viz_sk": {}, "viz_rec": {}}

    def verify_chain(cp, e, j):
        _, c, peaks, op = cp
        shape = peaks_of(c)
        blocks = []
        span = [None, None]

        def widen(iv):
            span[0] = iv[0] if span[0] is None else min(span[0], iv[0])
            span[1] = iv[1] if span[1] is None else max(span[1], iv[1])

        def rec(p, h, j_):
            lo, hi = node_range(h, j_)
            if p[0] == "S":
                _, ph, pj, d, iv = p
                st["bytes"] += 40
                if (ph, pj) != (h, j_):
                    errors.append(f"A chain node of edge {e} is misplaced.")
                if iv_meets(iv, rt):
                    errors.append(f"In bucket B{j} of edge {e}, the skipped blocks {lo}–{hi} meet Rt.")
                st["blocks_skipped"] += hi - lo + 1
                blocks.append(("skipped", lo, hi, iv))
                widen(iv)
                return d, iv
            if p[0] == "B":
                _, pj, ids = p
                st["bytes"] += 10 + 2 * len(ids)
                if h != 0 or pj != j_:
                    errors.append(f"A block of edge {e} is misplaced.")
                if len(ids) != beta or any(ids[k] > ids[k + 1] for k in range(len(ids) - 1)):
                    errors.append(f"A block of edge {e} is malformed.")
                st["blocks_opened"] += 1
                pairs.extend((i, e) for i in ids)
                blocks.append(("opened", j_, j_, (ids[0], ids[-1])))
                widen((ids[0], ids[-1]))
                return block_digest(ids), (ids[0], ids[-1])
            _, ph, pj, l, r = p
            if (ph, pj) != (h, j_) or h == 0:
                errors.append(f"A chain node of edge {e} is misplaced.")
                return b"", (0, 0)
            dl, al = rec(l, h - 1, 2 * j_)
            dr, ar = rec(r, h - 1, 2 * j_ + 1)
            return H(dl, al, dr, ar), merge2(al, ar)

        if len(peaks) != len(shape):
            errors.append(f"The chain of edge {e} has the wrong shape.")
            return ZERO, (0, 0)
        pk = [rec(p, h, j_) for p, (h, j_) in zip(peaks, shape)]
        mroot = mmr_root(c, pk)
        if op is None:
            od, oiv = None, (-1, -1)
        elif op[0] == "B":
            ids = op[2]
            st["bytes"] += 10 + 2 * len(ids)
            if not ids or len(ids) >= beta:
                errors.append(f"The open block of edge {e} is malformed.")
                return ZERO, (0, 0)
            od, oiv = block_digest(ids), (ids[0], ids[-1])
            st["blocks_opened"] += 1
            pairs.extend((i, e) for i in ids)
            blocks.append(("open-opened", c, c, oiv))
            widen(oiv)
        else:
            od, oiv = op[3], op[4]
            st["bytes"] += 40
            st["blocks_skipped"] += 1
            if iv_meets(oiv, rt):
                errors.append(f"In bucket B{j} of edge {e}, the skipped open block meets Rt.")
            blocks.append(("open-skipped", c, c, oiv))
            widen(oiv)
        viz_rec.setdefault(e, {})[j] = blocks
        if span[0] is None:
            errors.append(f"Bucket B{j} of edge {e} holds an empty chain.")
            return ZERO, (0, 0)
        return chain_root(c, mroot, od, oiv), (span[0], span[1])

    def verify_record(e, rp):
        bitmap, opened, mp = rp
        st["records"] += 1
        st["bytes"] += 2
        order = [j for j in range(ra_public.K) if bitmap >> j & 1]
        want = {pos for pos, j in enumerate(order) if j in J}
        if set(opened) != want:
            errors.append(f"The opened buckets of edge {e} differ from the plan.")
        leaves = {}
        for pos in sorted(want.intersection(opened)):
            x = opened[pos]
            j = order[pos]
            if x[0] == "S":
                _, root, iv = x
                st["bytes"] += 40
                st["chains_skipped"] += 1
                if iv_meets(iv, rt):
                    errors.append(f"In bucket B{j} of edge {e}, the chain {iv[0]}–{iv[1]} is skipped as a whole, although it meets Rt.")
                viz_rec.setdefault(e, {})[j] = "chain-skipped"
                leaves[pos] = H(root, tuple(iv))
            else:
                st["chains"] += 1
                st["bytes"] += 4
                root, span = verify_chain(x, e, j)
                leaves[pos] = H(root, span)
        for j in order:
            if j not in J:
                viz_rec.setdefault(e, {})[j] = "digest"
        if isinstance(mp, bytes):
            if opened or not order:
                errors.append(f"The bucket-tree root of edge {e} is sent, although buckets of the edge are opened.")
            st["bytes"] += 32
            st["bucket_hashes"] += 1
            broot = mp
        elif not order:
            broot = ZERO
        else:
            st["bytes"] += 32 * len(mp)
            st["bucket_hashes"] += len(mp)
            try:
                broot = merkle_root_from(len(order), leaves, mp)
            except (ValueError, KeyError):
                errors.append(f"The bucket-tree multi-proof of edge {e} is incomplete.")
                return ZERO
        return H(bitmap, broot)

    def rec(p, nd):
        if p is None or nd is None:
            if (p is None) != (nd is None):
                errors.append("The skeleton has the wrong shape.")
            return ZERO
        if p[1] != nd.id:
            errors.append(f"Skeleton node {p[1]} is misplaced.")
        if p[0] == "S":
            st["bytes"] += SK_BYTES
            st["sk_pruned"] += 1
            viz_sk[nd.id] = "pruned"
            if nd.id in need:
                errors.append(f"Skeleton node {nd.id} holds relevant road segments but is pruned.")
            return p[2]
        st["sk_opened"] += 1
        viz_sk[nd.id] = "opened"
        if p[0] == "I":
            if nd.kind != "internal" or len(p[2]) != len(nd.children):
                errors.append(f"Skeleton node {nd.id} has the wrong shape.")
                return ZERO
            return H(mbr_enc(nd.mbr), [rec(cp, c) for cp, c in zip(p[2], nd.children)])
        _, _, opened, mp = p
        if nd.kind == "internal":
            errors.append(f"Skeleton node {nd.id} has the wrong shape.")
            return ZERO
        want = {nd.pos[e] for e in nd.edges if e in plan_edges}
        if set(opened) != want:
            errors.append(f"The opened records of skeleton leaf {nd.id} differ from the plan.")
        hashes = {}
        for pos, (e, rp) in opened.items():
            if pos not in want or nd.edges[pos] != e:
                errors.append(f"The record of edge {e} is at the wrong position.")
                continue
            hashes[pos] = H(e, verify_record(e, rp))
        st["bytes"] += SIB_BYTES * len(mp)
        try:
            lroot = merkle_root_from(len(nd.edges), hashes, mp)
        except (ValueError, KeyError):
            errors.append(f"The Merkle tree of skeleton leaf {nd.id} cannot be recomputed from the multi-proof.")
            return ZERO
        return H(mbr_enc(nd.mbr), lroot)

    root = rec(proof, ra_public.root_node)
    if st["records"] != len(plan_edges):
        errors.append(f"The VO opens {st['records']:,} records, but the plan has {len(plan_edges):,} road segments.")
    return {"root": root, "pairs": pairs, "errors": errors, "stats": st, "viz_sk": viz_sk, "viz_rec": viz_rec}
