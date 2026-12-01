"""Format checks of the VO."""
LIMIT = 1 << 63


def is_int(x):
    return type(x) is int and -LIMIT <= x < LIMIT


def is_ints(xs, k):
    return type(xs) is tuple and len(xs) == k and all(map(is_int, xs))


def is_ids(xs):
    return type(xs) in (list, tuple) and set(map(type, xs)) == {int} and min(xs) >= 0 and max(xs) < LIMIT


def is_digest(x):
    return type(x) is bytes and len(x) == 32


def is_multiproof(mp):
    return type(mp) is list and all(type(x) is tuple and len(x) == 3 and is_int(x[0]) and is_int(x[1]) and is_digest(x[2]) for x in mp)


def ta_ok(proof):
    if type(proof) is not list:
        return False
    stack = list(proof)
    while stack:
        p = stack.pop()
        if type(p) is not tuple or not p:
            return False
        kind = p[0]
        if kind == "S":
            ok = len(p) == 5 and is_int(p[1]) and is_int(p[2]) and is_digest(p[3]) and is_ints(p[4], 10)
        elif kind == "L":
            ok = len(p) == 7 and is_int(p[1]) and is_digest(p[2]) and is_ints(p[3:], 4) and is_int(p[4] - p[3])
        else:
            ok = kind == "O" and len(p) == 5 and is_int(p[1]) and is_int(p[2])
            if ok:
                stack += p[3:]
        if not ok:
            return False
    return True


def chain_ok(x):
    if type(x) is not tuple or not x:
        return False
    if x[0] == "S":
        return len(x) == 3 and is_digest(x[1]) and is_ints(x[2], 2)
    if x[0] != "C" or len(x) != 4 or not is_int(x[1]) or x[1] < 0 or type(x[2]) is not list:
        return False
    op = x[3]
    if op is not None:
        if type(op) is not tuple or not op:
            return False
        if op[0] == "B":
            if len(op) != 3 or op[1] is not None or not is_ids(op[2]):
                return False
        elif not (op[0] == "S" and len(op) == 5 and op[1] is None and op[2] is None and is_digest(op[3]) and is_ints(op[4], 2)):
            return False
    stack = list(x[2])
    while stack:
        p = stack.pop()
        if type(p) is not tuple or not p:
            return False
        if p[0] == "B":
            ok = len(p) == 3 and is_int(p[1]) and is_ids(p[2])
        elif p[0] == "S":
            ok = len(p) == 5 and is_int(p[1]) and is_int(p[2]) and is_digest(p[3]) and is_ints(p[4], 2)
        else:
            ok = p[0] == "O" and len(p) == 5 and is_int(p[1]) and is_int(p[2])
            if ok:
                stack += p[3:]
        if not ok:
            return False
    return True


def record_ok(r):
    return (type(r) is tuple and len(r) == 3 and is_int(r[0]) and r[0] >= 0
            and type(r[1]) is dict and all(is_int(k) and chain_ok(x) for k, x in r[1].items())
            and (is_digest(r[2]) or is_multiproof(r[2])))


def ra_ok(proof):
    if proof is None:
        return False
    stack = [proof]
    while stack:
        p = stack.pop()
        if p is None:
            continue
        if type(p) is not tuple or len(p) < 3 or not is_int(p[1]):
            return False
        if p[0] == "S":
            ok = len(p) == 3 and is_digest(p[2])
        elif p[0] == "I":
            ok = len(p) == 3 and type(p[2]) is list
            if ok:
                stack += p[2]
        else:
            ok = (p[0] == "F" and len(p) == 4 and type(p[2]) is dict and is_multiproof(p[3])
                  and all(is_int(k) and type(x) is tuple and len(x) == 2 and is_int(x[0]) and record_ok(x[1]) for k, x in p[2].items()))
        if not ok:
            return False
    return True


def evidence_ok(ev):
    return type(ev) is dict and all(
        is_int(i) and type(x) is tuple and len(x) == 2 and is_int(x[0]) and type(x[1]) is dict
        and all(is_int(e) and type(ops) is list
                and all(type(op) is tuple and len(op) == 6 and is_ints(op[:5], 5) and type(op[5]) is list and all(map(is_digest, op[5]))
                        for op in ops)
                for e, ops in x[1].items())
        for i, x in ev.items())


def trajectory_ok(r):
    return type(r) in (list, tuple) and len(r) == 3 and is_int(r[0]) and is_ids(r[1]) and is_ids(r[2]) and len(r[1]) == len(r[2]) >= 2
