# Results

Every recorded swarm run, with each agent's own record. [report.html](report.html) is the readable version, also at [swarms.exe.xyz/report.html](https://swarms.exe.xyz/report.html). Print it to get a PDF.

| Path | What it holds |
|---|---|
| `races.csv` | One row per harness per race: passes, memory, CPU, times and failures |
| `races/<id>.json.gz` | The whole race: summary, statistics, replay events and every agent's record |
| `races/recovered.json` | Results for the three earliest races, copied from the lane's ledger because the public record had none |
| `single/<id>.json.gz` | 40 runs of one harness at a time, 4 to 11 November, including the nine lanes of the three earliest races |
| `capacity/<name>.json.gz` | 13 tests of how many agents one machine holds, 30 and 31 October |
| `hub/runs.csv` | One row per bench hub run, with `refused` marking runs the model gateway cut off |
| `hub/runs.json`, `hub/added.json` | The index from the public hub, and the 53 runs added on 28 December that the hub doesn't list |
| `hub/receipts/<id>.json.gz` | The full receipt and samples for that run |
| `studies/` | Published data for the density ramp, the Q4 cohort, the lean, runtime and tool replays, and the outside multi-user suite |

## Update it

```sh
python3 results/capture.py    # copies new races and runs from the public pages
python3 results/report.py     # rebuilds the CSV files and the report
```

`capture.py` reads public endpoints only and never starts a run. It shortens home folder paths to `~` and stops if it finds anything that looks like a key, an email address or a private network address. The same data always gives the same files, so a diff shows only what changed. CI runs `report.py --check`.

`single/`, `capacity/` and `hub/added.json` were added once, by hand. The lane and capacity runs went through the allow-list in `swarm/src/swarm/export.py`, and the hub runs through the same filter as its public pages. Two smoke tests of the network audit tool are not included.

## Before you quote a number

- Races and the density ramp use a scripted model. They measure what a harness costs to run, not how well it codes.
- From 24 November, every agent in a race starts at once. Before that, launches could wait when memory ran short. The two 128-agent `fleet-fix` races (19 November and 15 December) are therefore different tests. Don't compare `single/` with later races either.
- Almost every race ran once, and repeats differ a lot: see the two 256-agent `fleet-fix` races.
- In 15 Claude Sonnet 5.5 hub runs the model gateway refused requests with HTTP 402. Their low scores say nothing about the harness, so the report leaves them out of the comparison.
- Costs of a harness where fewer than half the agents passed can't be compared with the rest.
- Six races from 11 and 12 November have no summary. Their passes and times are worked out from the agent records, so memory and CPU are blank. The `source` column in `races.csv` says which rows these are.
- Memory columns ending in `_mb` are MiB (1,048,576 bytes), as the bench recorded them, and `_kb` are KiB. The report converts them to decimal MB and GB, so its figures are about 5% higher.
- Gaps in the hub numbering have no saved record.

## Raw bundles kept elsewhere

These are too large for the repository. Paths are under `https://antigma.exe.xyz/assets/swarm/`.

| File | Size | SHA-256 |
|---|---|---|
| `density/density-ante-20261030.tar.gz` | 1.5 MB | `287cd08c75dd906d8bf911ce5d405700723fe25fcce7bbe5c9738d6e90ab8547` |
| `density/density-codex-20261030.tar.gz` | 0.4 MB | `8dbb03aed5a0715b515c4434cc1fd4e70bb2c17a947148ef71ed3663bce12dbc` |
| `density/density-claude-code-20261030.tar.gz` | 0.2 MB | `b6afe5591d5b2e16168e3a4bde0549459cd5095555d7599c2bce073c10b9a985` |
| `external-receipts/harness-evals-ante-opus-20261116.tar.gz` | 11.7 MB | `4578178323ab5e317298e8d01597b629f9e4d561ffa68939f2dec6915acc525e` |
| `external-receipts/harness-evals-ante-opus-20261109.tar.gz` | 11.5 MB | `02e5093676f679dbc98d97e027c7a6917c9365fa50eff4ee9cd8bfa9763845f7` |
| `external-receipts/harness-evals-ante-sol-20261109.tar.gz` | 10.5 MB | `3458d14e3c033dab23b721ba9ff2163c6b84f6dcd85fde1d95351dd7f71c67cf` |
| `reproduction/swarm-reproduction-20261017-v3.tar.gz` | 0.4 MB | `e448d53ca6e2d35627985f059e40d2b2919e8d4e38d7591972073e69a7327df5` |
