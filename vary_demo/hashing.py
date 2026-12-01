"""SHA-256 and Merkle trees."""
import hashlib

ZERO = b"\x00" * 32


def _feed(h, p):
    if isinstance(p, bytes):
        h.update(p)
    elif isinstance(p, bool):
        h.update(b"\x01" if p else b"\x00")
    elif isinstance(p, int):
        h.update(p.to_bytes(8, "big", signed=True))
    elif isinstance(p, str):
        h.update(p.encode())
    elif isinstance(p, (tuple, list)):
        for q in p:
            _feed(h, q)
    elif p is None:
        h.update(b"\xff")
    else:
        raise TypeError(type(p))


def H(*parts):
    h = hashlib.sha256()
    for p in parts:
        _feed(h, p)
    return h.digest()


def hx(d, n=10):
    return "0x" + d.hex()[:n] if d else "0x"


class MerkleTree:
    def __init__(self, leaves):
        self.levels = [list(leaves)]
        while len(self.levels[-1]) > 1:
            cur, nxt = self.levels[-1], []
            for k in range(0, len(cur), 2):
                nxt.append(H(cur[k], cur[k + 1]) if k + 1 < len(cur) else cur[k])
            self.levels.append(nxt)

    @property
    def root(self):
        return self.levels[-1][0] if self.levels[0] else ZERO

    def multiproof(self, idx):
        known, proof = set(idx), []
        for lv in range(len(self.levels) - 1):
            cur = self.levels[lv]
            for k in sorted(known):
                s = k ^ 1
                if s < len(cur) and s not in known:
                    proof.append((lv, s, cur[s]))
            known = {k // 2 for k in known}
        return proof

    def path(self, idx):
        out, k = [], idx
        for lv in range(len(self.levels) - 1):
            cur = self.levels[lv]
            s = k ^ 1
            if s < len(cur):
                out.append(cur[s])
            k //= 2
        return out


def root_from_path(leaf, idx, nleaves, path):
    if not (0 <= idx < nleaves):
        raise ValueError("leaf index outside the tree")
    h, k, width, p = leaf, idx, nleaves, 0
    while width > 1:
        if (k ^ 1) < width:
            if p >= len(path):
                raise ValueError("Merkle path too short")
            sib = path[p]
            p += 1
            h = H(sib, h) if k & 1 else H(h, sib)
        k //= 2
        width = (width + 1) // 2
    if p != len(path):
        raise ValueError("Merkle path too long")
    return h


def merkle_root_from(nleaves, leaves, proof):
    if nleaves == 0:
        return ZERO
    sib = {(lv, k): h for lv, k, h in proof}
    cur, width, lv = dict(leaves), nleaves, 0
    while width > 1:
        nxt = {}
        for k in sorted(cur):
            p = k // 2
            if p in nxt:
                continue
            l, r = 2 * p, 2 * p + 1
            if r >= width:
                nxt[p] = cur[l]
                continue
            hl = cur.get(l, sib.get((lv, l)))
            hr = cur.get(r, sib.get((lv, r)))
            if hl is None or hr is None:
                raise ValueError("incomplete Merkle multi-proof")
            nxt[p] = H(hl, hr)
        cur, width, lv = nxt, (width + 1) // 2, lv + 1
    return cur[0]
