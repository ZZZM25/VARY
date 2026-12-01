"""Compile contracts/VARYRegistry.sol into contracts/VARYRegistry.json."""
import json
import os

import solcx

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOLC = "0.8.24"

if __name__ == "__main__":
    if SOLC not in [str(v) for v in solcx.get_installed_solc_versions()]:
        solcx.install_solc(SOLC)
    src = os.path.join(ROOT, "contracts", "VARYRegistry.sol")
    out = solcx.compile_files([src], output_values=["abi", "bin"], solc_version=SOLC, evm_version="paris", optimize=True)
    key = [k for k in out if k.endswith(":VARYRegistry")][0]
    art = {"contractName": "VARYRegistry", "compiler": SOLC, "evmVersion": "paris",
           "abi": out[key]["abi"], "bytecode": "0x" + out[key]["bin"]}
    with open(os.path.join(ROOT, "contracts", "VARYRegistry.json"), "w") as f:
        json.dump(art, f, indent=1)
    print("compiled", key, len(art["bytecode"]) // 2, "bytes")
