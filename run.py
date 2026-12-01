"""Start the VARY demo."""
import argparse

from vary_demo.server import main

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--preload", default="sample",
                    help="comma-separated datasets built at startup; the others are built on first use")
    a = ap.parse_args()
    main(a.host, a.port, tuple(x for x in a.preload.split(",") if x))
