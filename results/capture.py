#!/usr/bin/env python3
"""Copy every published run into this folder. Standard library only; reads public endpoints, never a lane or a model.

    python3 results/capture.py            fetch races and hub runs that are not here yet
    python3 results/capture.py --refresh  fetch everything again

Afterwards run results/report.py to rebuild the tables and the report.
"""
import argparse
import gzip
import json
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
RACES = "https://swarms.exe.xyz"
BENCH = "https://antigma.exe.xyz"
STUDIES = ("density-results", "cohorts-2026q4", "external-harness-evals", "lean-protocol", "lean-results", "lean-analysis",
           "shared-protocol", "runtime-protocol", "runtime-calibration", "runtime-results", "tool-results")
# Published data should hold none of these. If a source ever starts to, stop instead of committing it.
PRIVATE = re.compile(r"[\w.+-]+@[\w-]+\.[a-z]{2,}|\bsk-[\w-]{12,}|\bgh[pousr]_\w{20,}|\bAKIA\w{16}|\beyJ[\w-]{20,}\.|Bearer [\w.-]{12,}"
                     r"|-----BEGIN|\bexe[01]\.[\w.-]{16,}|(?<![\d.])(?:10|127|172|192)(?:\.\d{1,3}){3}(?![\d.])")


def get(url: str, missing_ok: bool = False):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read().decode()
        except urllib.error.HTTPError as e:
            if e.code == 404 and missing_ok:
                return None
            if e.code < 500 or attempt == 3:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == 3:
                raise


def clean(text: str, source: str) -> str:
    text = re.sub(r"/(?:home|Users)/[\w.-]+", "~", text)
    if found := PRIVATE.search(text):
        sys.exit(f"{source}: contains something that looks private ({found[0][:6]}...). Nothing was written for it.")
    return text


def write(path: Path, value, source: str):
    text = clean(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False), source)
    path.parent.mkdir(parents=True, exist_ok=True)
    # mtime=0 and no file name, so the same data always gives the same bytes
    path.write_bytes(gzip.compress(text.encode(), 9, mtime=0) if path.suffix == ".gz" else (text + "\n").encode())


def race(pool, row: dict) -> dict:
    base = f"{RACES}/api/races/{row['id']}"
    reps = [r["k"] for r in row.get("reps") or []] or [None]
    want = [(lane, rep, n) for lane in row["lanes"] for rep in reps for n in range(row["size"])]
    def agent(key):
        lane, rep, n = key
        body = get(f"{base}/lanes/{lane}/agents/{n}" + (f"?rep={rep}" if rep else ""), missing_ok=True)
        return json.loads(body) if body else None
    agents = {}
    for (lane, rep, _), found in zip(want, pool.map(agent, want)):
        agents.setdefault(lane, {}).setdefault(str(rep or 1), []).append(found)
    return {"race": json.loads(get(base)), "stats": json.loads(get(base + "/stats")), "events": get(base + "/events"), "agents": agents}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--refresh", action="store_true")
    a = p.parse_args()
    with ThreadPoolExecutor(12) as pool:
        for row in json.loads(get(RACES + "/api/races"))["races"]:
            path = HERE / "races" / f"{row['id']}.json.gz"
            if row["state"] == "done" and (a.refresh or not path.exists()):
                write(path, race(pool, row), f"race {row['id']}")
                print("race", row["id"], row["created"], row["preset"], row["size"], flush=True)
        runs = json.loads(get(BENCH + "/swarm/public/runs"))
        def receipt(run):
            path = HERE / "hub" / "receipts" / f"{run['run_id']}.json.gz"
            if a.refresh or not path.exists():
                write(path, json.loads(get(f"{BENCH}/swarm/public/runs/{run['run_id']}")), f"hub run {run['run_id']}")
        list(pool.map(receipt, runs["runs"]))
        write(HERE / "hub" / "runs.json", runs, "hub index")
        print("hub runs", len(runs["runs"]))
        for name in STUDIES:
            write(HERE / "studies" / f"{name}.json", json.loads(get(f"{BENCH}/assets/swarm/{name}.json")), name)


if __name__ == "__main__":
    main()
