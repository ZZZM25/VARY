"""Merkle mountain range with annotated nodes.

Node (h, j) covers the leaves j * 2^h to (j + 1) * 2^h - 1.
"""
from .hashing import H


def peaks_of(n):
    out, off = [], 0
    for h in range(n.bit_length() - 1, -1, -1):
        if n >> h & 1:
            out.append((h, off >> h))
            off += 1 << h
    return out


def node_range(h, j):
    return j << h, ((j + 1) << h) - 1


class AMMR:
    def __init__(self, merge):
        self.merge = merge
        self.levels = [[]]  # levels[h][j] = (digest, ann)

    @property
    def n(self):
        return len(self.levels[0])

    def append(self, digest, ann):
        self.levels[0].append((digest, ann))
        h, written = 0, 1
        while len(self.levels[h]) % 2 == 0:
            (dl, al), (dr, ar) = self.levels[h][-2], self.levels[h][-1]
            if len(self.levels) == h + 1:
                self.levels.append([])
            self.levels[h + 1].append((H(dl, al, dr, ar), self.merge(al, ar)))
            h += 1
            written += 1
        return written

    def node(self, h, j):
        return self.levels[h][j]

    def root(self):
        return mmr_root(self.n, [self.levels[h][j] for h, j in peaks_of(self.n)])


def mmr_root(n, peak_pairs):
    return H(n, [x for d, a in peak_pairs for x in (d, a)])
