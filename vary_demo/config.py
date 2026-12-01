"""Datasets and public parameters."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")

THETA = 64      # vertices per skeleton leaf
K = 8           # attribute buckets
BETA = 32       # identifiers per block
SPEED_RANGE = (2.0, 120.0)  # km/h

# initial_until (Unix time) or initial_frac selects version 1; batch_s is the length of a batch in seconds
DATASETS = {
    "sample": {
        "label": "Sample", "source": "synthetic data", "tz": 0,
        "initial_until": None, "initial_frac": 6 / 7,
        "batch_s": 4 * 3600,
        "center": [124.0, -21.5], "zoom": 13,
    },
    "xian": {
        "label": "Xi'an", "source": "DiDi ride-hailing, Oct 2018", "tz": 8,
        "initial_until": 1538784000,
        "batch_s": 3 * 3600,
        "center": [108.947, 34.259], "zoom": 13,
    },
    "chengdu": {
        "label": "Chengdu", "source": "DiDi ride-hailing, Oct 2018", "tz": 8,
        "initial_until": None, "initial_frac": 0.75,
        "batch_s": 3600,
        "center": [104.066, 30.66], "zoom": 13,
    },
    "geolife": {
        "label": "Geolife", "source": "Microsoft Research, 2008-2009", "tz": 8,
        "initial_until": None, "initial_frac": 0.75,
        "batch_s": 14 * 86400,
        "center": [116.33, 39.98], "zoom": 13,
    },
}


def available():
    return [k for k in DATASETS if os.path.exists(os.path.join(DATA, k, "trajectories.json"))]
