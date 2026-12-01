"""Access to the VARYRegistry contract."""
import collections
import json
import os
import threading
import time

from web3 import EthereumTesterProvider, Web3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _hex(b):
    return "0x" + (b.hex() if isinstance(b, (bytes, bytearray)) else bytes(b).hex())


class EthChain:
    def __init__(self, rpc=None):
        self.activity = collections.deque(maxlen=80)
        self.names = {}
        if rpc:
            self.w3 = Web3(Web3.HTTPProvider(rpc))
            self.label = f"Ethereum JSON-RPC ({rpc})"
        else:
            self.w3 = Web3(EthereumTesterProvider())
            self.label = "Ethereum (in-process py-evm)"
        self.lock = threading.Lock()
        accts = self.w3.eth.accounts
        if len(accts) < 3:
            raise RuntimeError("the node needs at least three accounts, for the DO, the SP, and the client")
        self.do, self.sp, self.client = accts[:3]
        with open(os.path.join(ROOT, "contracts", "VARYRegistry.json")) as f:
            art = json.load(f)
        C = self.w3.eth.contract(abi=art["abi"], bytecode=art["bytecode"])
        txh = C.constructor().transact({"from": self.do})
        rc = self.w3.eth.wait_for_transaction_receipt(txh)
        self.address = rc.contractAddress
        self.c = self.w3.eth.contract(address=self.address, abi=art["abi"])
        self.meta = {}
        self.log("DO", "tx", "deployed VARYRegistry", rc.blockNumber)

    def log(self, who, kind, what, block=None):
        self.activity.appendleft({"t": time.time(), "who": who, "kind": kind, "what": what, "block": block})

    def log_read(self, who, dataset, version):
        nm = self.names.get(dataset, "")
        self.log(who, "read", f"latest({nm}) returned version {version}")

    def role(self, addr):
        return {self.do: "DO", self.sp: "SP", self.client: "client"}.get(addr, addr[:10])

    def publish(self, dataset, n, root_s, root_t, params_hash, name=None):
        with self.lock:
            if name:
                self.names[dataset] = name
            t0 = time.perf_counter()
            txh = self.c.functions.publish(dataset, n, root_s, root_t, params_hash).transact({"from": self.do})
            rc = self.w3.eth.wait_for_transaction_receipt(txh)
            ev = self.c.events.Published().process_receipt(rc)[0]["args"]
            v = int(ev["version"])
            info = {"version": v, "tx": _hex(txh), "block": rc.blockNumber, "gas": rc.gasUsed,
                    "ms": (time.perf_counter() - t0) * 1000}
            self.meta[(dataset, v)] = info
            self.log("DO", "tx", f"publish({name or ''}) wrote version {v}, n = {n:,}", rc.blockNumber)
            return info

    def _entry(self, dataset, v, e):
        m = self.meta.get((dataset, v), {})
        return {"version": v, "n": e[0], "timestamp": e[1], "rootS": _hex(e[2]), "rootT": _hex(e[3]),
                "params": _hex(e[4]), "tx": m.get("tx"), "block": m.get("block"), "gas": m.get("gas")}

    def latest(self, dataset):
        with self.lock:
            v, e = self.c.functions.latest(dataset).call()
            return self._entry(dataset, v, e)

    def history(self, dataset):
        with self.lock:
            cnt = self.c.functions.versionCount(dataset).call()
            return [self._entry(dataset, v, self.c.functions.getVersion(dataset, v).call()) for v in range(1, cnt + 1)]

    def try_publish_as_sp(self, dataset, n, root_s, root_t, params_hash):
        try:
            self.c.functions.publish(dataset, n, root_s, root_t, params_hash).transact({"from": self.sp})
            self.log("SP", "tx", "publish() accepted")
            return {"reverted": False}
        except Exception as ex:
            reason = str(ex)
            if "only the data owner" in reason:
                reason = "only the data owner may publish"
            self.log("SP", "reverted", f"publish() rejected, as {reason}")
            return {"reverted": True, "reason": reason[:160]}

    def blocks(self, limit=16):
        with self.lock:
            top = self.w3.eth.block_number
            out = []
            for b in range(max(0, top - limit + 1), top + 1):
                blk = self.w3.eth.get_block(b, full_transactions=True)
                txs = []
                for tx in blk.transactions:
                    to = tx.get("to")
                    rc = self.w3.eth.get_transaction_receipt(tx["hash"])
                    d = {"hash": _hex(tx["hash"]), "from": self.role(tx["from"]), "from_addr": tx["from"],
                         "to": "VARYRegistry" if to else "(contract creation)", "gas": rc.gasUsed,
                         "status": "success" if rc.status == 1 else "failed", "fn": "deploy VARYRegistry", "args": {}}
                    if to:
                        try:
                            f, args = self.c.decode_function_input(tx.get("input", tx.get("data")))
                            d["fn"] = f.fn_name
                            if f.fn_name == "publish":
                                d["args"] = {"dataset": self.names.get(bytes(args["dataset"]), _hex(args["dataset"])[:12]),
                                             "n": args["n"], "rootS": _hex(args["rootS"]), "rootT": _hex(args["rootT"]),
                                             "paramsHash": _hex(args["paramsHash"])}
                        except Exception:
                            d["fn"] = "call"
                    txs.append(d)
                out.append({"number": blk.number, "hash": _hex(blk.hash), "parent": _hex(blk.parentHash),
                            "timestamp": blk.timestamp, "gas": blk.gasUsed, "txs": txs})
            return out

    def info(self):
        return {"backend": self.label, "contract": self.address, "height": self.w3.eth.block_number,
                "accounts": [{"role": "DO", "address": self.do, "note": "owner of the contract and the only account that may publish"},
                             {"role": "SP", "address": self.sp, "note": "may read but not publish"},
                             {"role": "client", "address": self.client, "note": "reads with view calls, which cost no gas"}]}
