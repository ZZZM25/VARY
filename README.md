<p align="center">
  <img src="static/icon.svg" width="96" alt="VARY">
</p>

<h1 align="center">VARY</h1>

<p align="center"><b>A Verifiable Query System for Outsourced Trajectory Data</b></p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Solidity-0.8.24-363636?logo=solidity&logoColor=white" alt="Solidity 0.8.24">
  <img src="https://img.shields.io/badge/Ethereum-local%20chain-3C3C3D?logo=ethereum&logoColor=white" alt="Ethereum local chain">
  <img src="https://img.shields.io/badge/Flask-3.1.3-1D4ED8?logo=flask&logoColor=white" alt="Flask 3.1.3">
</p>

<p align="center">
  <a href="https://youtu.be/_ybziJt9cFQ">Video</a> |
  <a href="#-getting-started">Getting Started</a> |
  <a href="#-interfaces">Interfaces</a> |
  <a href="#-scenarios">Scenarios</a> |
  <a href="#-data">Data</a> |
  <a href="#-experimental-settings">Experimental Settings</a>
</p>

VARY is a verifiable query system for outsourced trajectory data. A query may combine a spatial range (S), a temporal range (T), and ranges on attributes, i.e., the average speed (A) and the trip length and duration (F).

The data owner (DO) outsources its trajectories and two authenticated data structures (ADSs), the RA-tree and the TA-tree, to the service provider (SP) and publishes the root digests of both trees on a blockchain. The SP returns a verification object (VO) with each answer. The client uses the VO and the published root digests to check that the answer is sound and complete.

🎥 A five-minute video shows the four scenarios on the Chengdu dataset: https://youtu.be/_ybziJt9cFQ

## 🚀 Getting Started

VARY requires Python 3.10 or later.

On Windows:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

On Linux and macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

Then open http://127.0.0.1:8000. Use `--port` to change the port.

> [!NOTE]
> The browser needs Internet access to load Leaflet, ECharts, the fonts, and the basemap.

The server starts a local Ethereum chain, deploys the `VARYRegistry` contract, and publishes version 1 of the dataset. Restarting the server resets the chain and the dataset. To use another Ethereum node, set `VARY_RPC` to its URL, e.g., `http://127.0.0.1:8545`. The first three accounts of the node are used by the DO, the SP, and the client. The accounts of the DO and the SP must be unlocked.

The compiled contract is included. To compile it again, run the following commands. The script downloads the Solidity compiler on first use.

```bash
pip install py-solc-x
python scripts/compile_contract.py
```

## 💻 Interfaces

VARY has four interfaces, one per party. The bar at the top switches between them and selects the dataset.

| Interface | Panel 1 | Panel 2 | Panel 3 | Panel 4 |
|---|---|---|---|---|
| 👤 **Client** | Query | Map | Verification | Results |
| 🏢&nbsp;**Service&nbsp;provider** | RA-tree on the map | Edge record | TA-tree walk | Attacks |
| 📦 **Data owner** | Dataset and ADSs | Road network | Append and publish | Update cost per version |
| 🔗 **Blockchain** | Network and accounts | Blocks | Contract storage | Transactions and reads |

## 🎬 Scenarios

The four scenarios can be run on the sample data.

### 🔍 Scenario 1: Issuing Verifiable Queries

1. Open the client interface. It issues a default query when a dataset is loaded.
2. In panel 1, switch each range on or off and set it. S is drawn on the map or chosen from the presets.
3. Click **Run query**. Panels 2 and 4 show the results.
4. Panel 3 shows whether the answer is sound and complete, the verification steps, the version on the blockchain, the VO size, and the verification time.

### 🌲 Scenario 2: Understanding the Combined Pruning

1. Issue a query with S and T in the client interface and open the SP interface.
2. Panel 3 shows the TA-tree walk. Panel 1 shows the opened leaves and the pruned nodes of the RA-tree.
3. Click a highlighted road segment in panel 1. Panel 2 shows which of its buckets and blocks are opened or skipped.
4. Turn off **Skipping by identifier intervals** in panel 1 to compare the cost of both settings. Turn it on again afterwards.

### 🔄 Scenario 3: Updating ADSs

1. Open the DO interface and click **Append next batch** in panel 3. The DO updates both trees and publishes a new version.
2. Panel 1 shows the updated dataset and trees, and panel 2 shows the appended trajectories. Panels 3 and 4 show the update cost.
3. Open the blockchain interface. Panel 2 shows the new block, panel 3 shows the new tuple, and the log in panel 4 shows the publication. Click the new block to show its transaction in panel 4.

### 🚨 Scenario 4: Detecting a Malicious SP

1. Issue a query with at least one result in the client interface. The attack *stale* also requires a second version, so append a batch first.
2. In panel 4 of the SP interface, select one or more attacks and click **Answer with selected attacks**.
3. The same panel shows the verdict of the client, the reason for it, and what each attack changed.

| Attack | Action of the SP |
|---|---|
| 🕒 **Tamper** | Shifts a timestamp of a returned trajectory |
| ❌ **Drop** | Removes a result |
| 🙈 **Hide** | Skips the blocks of a result by forging their identifier intervals |
| 🎭 **Forge** | Changes an attribute in a TA-tree leaf |
| ⏪ **Stale** | Returns an answer from the previous version |

## 📊 Data

### Sample Data

`data/sample` contains synthetic data for testing, i.e., a road network with 400 intersections and 729 road segments and 5,600 trajectories over seven days. Its roads do not exist and thus do not appear on the basemap. Version 1 holds 4,800 trajectories. The other 800 are appended in four batches.

### Datasets

| Dataset | Period | Trajectories | Version 1 | Batch | Intersections | Road segments | Folder |
|---|---|---:|---:|---|---:|---:|---|
| **Xi'an** | Oct 1-7, 2018 | 9,699 | 7,223 | 3 hours | 3,946 | 6,167 | `data/xian` |
| **Chengdu** | October 2018 | 148,651 | 111,488 | 1 hour | 5,725 | 8,831 | `data/chengdu` |
| **Geolife** | 2008-2009 | 23,023 | 17,267 | 2 weeks | 237,210 | 258,682 | `data/geolife` |

The trajectories are counted after map matching and cleaning. Only the sample data is included in this repository.

- 🚕 **Xi'an and Chengdu** are from DiDi: https://outreach.didichuxing.com/
- 🌏 **Geolife** is from Microsoft: https://www.microsoft.com/en-us/download/details.aspx?id=52367

### Data Format

Each dataset has two files in its folder. A dataset appears in the interfaces when its folder contains both files. The datasets are defined in `vary_demo/config.py`.

`network.json` is the road network. The position of an intersection in `nodes` is its identifier, and each road segment connects two intersections.

```
{"nodes": [[longitude, latitude], ...],
 "edges": [[segment, intersection, intersection], ...]}
```

`trajectories.json` is the list of map-matched trajectories. `v` lists the intersections of a trajectory, and `t` lists their timestamps in Unix seconds.

```
[{"v": [v0, v1, ...], "t": [t0, t1, ...]}, ...]
```

Consecutive intersections must be connected by a road segment, and timestamps must not decrease. For the three datasets, trajectories that have fewer than three intersections or take less than 60 seconds were removed beforehand. When a dataset is loaded, trajectories with an average speed outside 2-120 km/h are dropped.

## 🧪 Experimental Settings

**Implementation.** VARY is implemented in Python 3.11.5 and uses SHA-256 as the hash function. The contract is written in Solidity and compiled with version 0.8.24. It runs on a local Ethereum chain (py-evm 0.12.1b1 through eth-tester 0.14.0b1 and web3 8.0.0).

**Hardware.** The reported times are measured on a machine with an Intel Core i9-12900H CPU and 32 GB of memory.

**Parameters.**

| Parameter | Value |
|---|---:|
| Maximum number of vertices per skeleton leaf (θ) | 64 |
| Number of attribute buckets (K) | 8 |
| Number of identifiers per block (β) | 32 |

Each bucket covers about the same number of trajectories in version 1, and the bucket boundaries stay fixed afterwards.

**Attributes.** The average speed is stored in both trees, and the trip length and the duration are stored in the TA-tree.

**Query.** The client and SP interfaces in the paper and the comparison in Scenario 2 use the following query on version 1 of Chengdu, which has 111,488 trajectories. Times are in UTC+8.

| Range | Value |
|---|---|
| S | 2.5 km x 2.5 km, from (104.046946, 30.648695) to (104.073054, 30.671305) |
| T | Oct 10, 2018, 07:15-09:15 |
| A | 30-45 km/h |

**Updates.** The DO and blockchain interfaces in the paper show Chengdu after two batches of 14 and 23 trajectories are appended. Version 3 has 111,525 trajectories.
