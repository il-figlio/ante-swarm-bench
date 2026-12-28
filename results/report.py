#!/usr/bin/env python3
"""Build races.csv, hub/runs.csv and report.html from the captured runs. Standard library only, no network.

    python3 results/report.py           write them
    python3 results/report.py --check   fail if they are out of date
"""
import csv
import gzip
import io
import json
import statistics
import sys
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMES = {"ante": "Ante", "nanocode": "nanocode", "codex": "Codex CLI", "claude-code": "Claude Code", "pi": "Pi", "hermes": "Hermes",
         "ante-pi": "Ante-Pi", "ante-hermes": "Ante-Hermes", "ante-hermes-lean": "Ante-Hermes, lean", "hermes-prepared": "Hermes, prepared"}
ORDER = ["ante", "nanocode", "codex", "claude-code", "pi", "hermes"]
JOBS = {"fleet-fix": "Fix a CLI", "log-triage": "Triage logs", "mixed": "Four jobs mixed", "cold-start": "Cold start", "subagents": "Subagents"}
WHY = {"timeout": "hit the time limit", "oom_killed": "killed, out of memory", "check_failed": "failed the check", "agent_error": "stopped on an error",
       "descendant_leak": "left a process running"}
RACE_COLUMNS = ["race", "created", "job", "agents", "harness", "ran", "passed", "not_run", "memory_per_agent_mb", "peak_memory_mb", "cpu_s_median",
                "first_request_s_median", "wall_s_median", "failures", "source"]
HUB_COLUMNS = ["run_id", "started", "date", "matrix_id", "harness", "harness_version", "model", "effort", "cells", "passed", "attempted", "total_secs",
               "peak_instance_rss_kb", "peak_process_tree_rss_kb", "cancelled", "checks"]


def load(path):
    return json.loads(gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_text())


def lane_rows(doc: dict, recovered: dict) -> list[dict]:
    race, out = doc["race"], []
    for lane in sorted(race["lanes"], key=ORDER.index):
        head = {"race": race["id"], "created": race["created"], "job": race["preset"], "agents": race["size"], "harness": lane}
        done = [rep["lanes"][lane]["result"] for rep in race["reps"] if (rep["lanes"].get(lane) or {}).get("result")]
        agents = [a for a in doc["agents"].get(lane, {}).get("1", []) if a]
        old = recovered.get(race["id"], {}).get(lane)
        if done:  # one repetition per race so far; a series would need its own table
            assert len(done) == 1, f"{race['id']} has {len(done)} repetitions"
            r = done[0]
            out.append(head | {"ran": r["attempts"] - (r["not_run"] or 0), "passed": r["passes"], "not_run": r["not_run"] or 0,
                "memory_per_agent_mb": r["mem_per_agent_mb"], "peak_memory_mb": r["agents_mem_mb_peak"], "cpu_s_median": r["cpu_s_median"],
                "first_request_s_median": r["first_request_s_median"], "wall_s_median": r["wall_s_median"], "failures": r["failures"] or {}, "source": "race summary"})
        elif agents:  # early races kept each agent's record but no summary
            ran = [a for a in agents if a["failure"] != "infra"]
            failures = {}
            for a in ran:
                if not a["passed"]:
                    failures[a["failure"]] = failures.get(a["failure"], 0) + 1
            out.append(head | {"ran": len(ran), "passed": sum(a["passed"] for a in ran), "not_run": len(agents) - len(ran),
                "wall_s_median": round(statistics.median(w), 4) if (w := [a["agent"]["wall_s"] for a in ran if a["agent"]["wall_s"] is not None]) else None,
                "failures": failures, "source": "agent records"})
        elif old:
            out.append(head | {"ran": old["attempts"], "passed": old["passes"], "not_run": 0, "wall_s_median": old["wall_s_median"], "failures": {}, "source": "lane ledger"})
        else:
            out.append(head | {"failures": {}, "source": "no result"})
    return out


def table(columns, rows) -> str:
    f = io.StringIO()
    w = csv.DictWriter(f, columns, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: " ".join(f"{a}:{b}" for a, b in sorted(v.items())) if isinstance(v := r.get(k), dict) else v for k in columns})
    return f.getvalue()


def mb(mib):
    """The bench records MiB under names ending in _mb. The report shows decimal MB and GB."""
    v = None if mib is None else mib * 2 ** 20 / 1e6
    return "–" if v is None else f"{v / 1000:.1f} GB" if v >= 1000 else f"{v:.0f} MB" if v >= 10 else f"{v:.1f} MB"


def secs(v):
    return "–" if v is None else f"{round(v) // 60}m {round(v) % 60}s" if v >= 60 else f"{v:.1f} s" if v >= 1 else f"{v:.2f} s"


def day(iso):
    y, m, d = iso[:10].split("-")
    return f"{int(d)} {'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[int(m) - 1]} {y}"


def th(cells):
    return "<thead><tr>" + "".join(f'<th scope=col{" class=l" if c in ("When", "Harnesses", "What went wrong") else ""}>{escape(c)}</th>' for c in cells) + "</tr></thead>"


def bar(share, text, own=False):
    return f'<td class="b{" own" if own else ""}"><b>{text}</b><i style="width:{share * 100:.1f}%"></i></td>'


def races_html(rows):
    by = {}
    for r in rows:
        by.setdefault((r["agents"], r["created"], r["race"], r["job"]), {})[r["harness"]] = r
    body = ""
    for (n, created, _, job), lanes in sorted(by.items(), key=lambda kv: (-kv[0][0], kv[0][1])):
        body += f'<tr><th scope=row>{n}<small>{escape(JOBS.get(job, job))}, {day(created)}</small></th>'
        for h in ORDER:
            r = lanes.get(h)
            if not r or r.get("ran") is None:
                body += f'<td class=none>{"not entered" if not r else "no result"}</td>'
            elif not r["ran"]:
                body += "<td class=none>not run</td>"
            else:
                body += bar(r["passed"] / r["ran"], f'{r["passed"]}<small>/{r["ran"]}</small>', h == "ante")
        body += "</tr>"
    return f'<table class=grid>{th(["Agents"] + [NAMES[h] for h in ORDER])}<tbody>{body}</tbody></table>'


def detail_html(rows):
    by, out = {}, ""
    for r in rows:
        if r["source"] == "race summary":
            by.setdefault((r["created"], r["race"]), []).append(r)
    for (created, rid), lanes in sorted(by.items(), reverse=True):
        body = ""
        for r in lanes:
            ranked = r["ran"] and r["passed"] >= r["ran"] / 2
            why = ", ".join(f"{n} {WHY.get(k, k)}" for k, n in sorted(r["failures"].items(), key=lambda kv: -kv[1]))
            body += (f'<tr{"" if ranked else " class=dim"}><th scope=row>{NAMES[r["harness"]]}</th><td>{r["passed"]} of {r["ran"]}</td><td>{mb(r["memory_per_agent_mb"])}</td>'
                     f'<td>{mb(r["peak_memory_mb"] if r["memory_per_agent_mb"] else None)}</td><td>{secs(r["cpu_s_median"])}</td><td>{secs(r["first_request_s_median"])}</td><td>{secs(r["wall_s_median"])}</td><td class=l>{why or "–"}</td></tr>')
        n = lanes[0]["agents"]
        out += (f'<section class=race><h3>{n} agent{"s" * (n > 1)}: {escape(JOBS.get(lanes[0]["job"], lanes[0]["job"]))} <small>{day(created)} · {rid}</small></h3><div class=scroll><table>'
                f'{th(["Harness", "Passed", "Memory per agent", "Memory, all agents", "CPU per agent", "First request", "Time per agent", "What went wrong"])}<tbody>{body}</tbody></table></div></section>')
    return out


def density_html(d):
    levels = sorted({l["level"] for h in d["harnesses"] for l in h["levels"]})
    body = ""
    for h in d["harnesses"]:
        at = {l["level"]: l for l in h["levels"]}
        body += f'<tr><th scope=row>{NAMES[h["id"]]}<small>{escape(h["version"])}</small></th>' + "".join(
            bar(at[n]["max_alive"] / n, f'{at[n]["max_alive"]}<small>{at[n]["passed"]} passed</small>', h["id"] == "ante") if n in at else "<td class=none>stopped</td>" for n in levels if n >= 32) + "</tr>"
    return f'<table class=grid>{th(["Asked for"] + [str(n) for n in levels if n >= 32])}<tbody>{body}</tbody></table>'


def cohort_html(runs):
    groups = {}
    for r in runs:
        if r["matrix_id"] in ("shared-v2-20261030", "shared-v3-codex-20261031"):
            groups.setdefault((r["model"].split("/")[-1], r["harness"], r["cells"]), []).append(r)
    body = ""
    for model, h in sorted({k[:2] for k in groups}, key=lambda k: (k[0], ["ante", "ante-pi", "pi", "hermes", "codex"].index(k[1]))):
        body += f"<tr><th scope=row>{NAMES[h]}<small>{escape(model)}</small></th>"
        for n in (1, 8):
            g = groups[model, h, n]
            p, a = sum(r["passed"] for r in g), sum(r["attempted"] for r in g)
            body += f'{bar(p / a, f"{p}<small>/{a}</small>", h == "ante")}<td>{secs(statistics.median(r["total_secs"] for r in g))}</td><td>{mb(statistics.median(r["peak_process_tree_rss_kb"] for r in g) / 1024)}</td>'
        body += "</tr>"
    return f'<table class=grid>{th(["Harness", "Passed, 1 at a time", "Time for 32", "Peak memory, one agent", "Passed, 8 at a time", "Time for 32", "Peak memory, one agent"])}<tbody>{body}</tbody></table>'


def ledger_html(runs):
    groups = {}
    for r in runs:
        groups.setdefault(r["matrix_id"] or "no group name", []).append(r)
    body = ""
    for name, g in groups.items():
        # early runs recorded a clock time or nothing as their start, so use their date
        dates = sorted((r["started"] if "-" in (r["started"] or "") else r["date"])[:10] for r in g)
        p, a = sum(r["passed"] or 0 for r in g), sum(r["attempted"] or 0 for r in g)
        blank = sum(r["attempted"] is None for r in g)
        body += (f'<tr><th scope=row>{escape(name)}</th><td class=l>{day(dates[0])}{"" if dates[0] == dates[-1] else " to " + day(dates[-1])}</td><td>{len(g)}</td><td>{p} of {a}{f"<small>{blank} runs kept no count</small>" if blank else ""}</td>'
                 f'<td class=l>{escape(", ".join(sorted({NAMES.get(r["harness"], r["harness"]) for r in g if r["harness"]}))) or "–"}</td></tr>')
    return f'<table>{th(["Group", "When", "Runs", "Passed", "Harnesses"])}<tbody>{body}</tbody></table>'


CSS = """:root{--ink:#1b1a18;--dim:#645c53;--line:#d5cdc2;--paper:#f6f4f1;--orange:#ea5518;--tan:#c6bcaf}*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.5 "Space Grotesk",ui-sans-serif,-apple-system,"Helvetica Neue",Arial,sans-serif}
main{max-width:1120px;margin:auto;padding:48px 24px 80px}h1{font-size:clamp(34px,5vw,56px);line-height:1.05;letter-spacing:-.035em;font-weight:600;margin:0 0 16px;max-width:16ch}
h2{font-size:28px;letter-spacing:-.025em;line-height:1.15;margin:64px 0 8px}h3{font-size:18px;margin:32px 0 8px}h3 small{font-weight:400;color:var(--dim);font-size:14px}p,li{max-width:70ch}p{margin:0 0 14px}.lead{font-size:19px}
a{color:#a3380b}.fine{font-size:14px;color:var(--dim)}.scroll{overflow-x:auto;margin:16px 0}table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
th,td{padding:8px 10px;text-align:right;border-bottom:1px solid var(--line);vertical-align:top}thead th{font-weight:500;color:var(--dim);font-size:13px;vertical-align:bottom}tbody th{text-align:left;font-weight:600}th:first-child,.l{text-align:left}
th small{display:block;font-weight:400;color:var(--dim)}td small{color:var(--dim)}td>small{display:block}.grid{table-layout:fixed;min-width:760px}.grid th:first-child{width:19%}td{overflow-wrap:break-word}.race td:nth-child(2),.race tbody th{white-space:nowrap}.b b{font-weight:600;font-size:16px}.b small{font-weight:400;font-size:13px}.b b small{margin-left:3px}
.b i{display:block;height:8px;margin-top:4px;background:var(--tan);min-width:1px}.b{text-align:left}.own i{background:var(--orange)}.none{color:var(--dim);text-align:left}.dim td{color:#8a8178}.grid th,.grid td{text-align:left}
@media print{@page{margin:14mm}body{background:#fff;font-size:11px;-webkit-print-color-adjust:exact;print-color-adjust:exact}main{padding:0;max-width:none}h1{font-size:34px}h2{font-size:20px;margin-top:28px}h2,h3{break-after:avoid}.lead{font-size:13px}
table{font-size:9.5px}th,td{padding:4px 5px}thead th,.fine{font-size:9px}.grid{min-width:0}.b b{font-size:11px}.b small{font-size:9px}.race,tr{break-inside:avoid}.scroll{overflow:visible}.screen{display:none}}"""


def page(rows, runs, density):
    races = {r["race"] for r in rows}
    agents = sum((r.get("ran") or 0) + (r.get("not_run") or 0) for r in rows)
    first, last = min(r["created"] for r in rows), max(r["created"] for r in rows)
    fix = [r for r in rows if r["agents"] == 256 and r["job"] == "fleet-fix"]
    span = {h: sorted(r["passed"] for r in fix if r["harness"] == h) for h in ("ante", "nanocode")}
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Swarm results report</title><style>{CSS}</style></head><body><main>
<p class="screen"><a href="https://swarms.exe.xyz/">Replay these races</a></p>
<h1>Swarm results report</h1>
<p class="lead">Every published run from the swarm bench: {len(races)} races with {agents:,} agent attempts from {day(first)} to {day(last)}, one density ramp, and {len(runs)} runs from the bench hub, most of them with real models.</p>
<p>The races and the density ramp use a scripted model. They show what each harness costs to run and how many fit on a small machine. They say nothing about how well a harness codes.</p>

<h2>How many agents passed</h2>
<p>Each harness gets its own machine with 2 vCPU and 8 GB and starts all its agents at once. An agent passes if it exits cleanly in time, changes only the files it may, and passes tests it never saw.</p>
<div class="scroll">{races_html(rows)}</div>
<p>Repeats differ a lot. In the {len(span["ante"])} races with 256 agents fixing a CLI, Ante passed {span["ante"][0]} and {span["ante"][-1]}, and nanocode passed {span["nanocode"][0]} and {span["nanocode"][-1]}. Read each race as one observation, not a ranking.</p>
<p class="fine">“Not run” means the runner could not start the agents, which is not the harness failing. “No result” means nothing was recorded for that lane. The three races on 11 November with only three harnesses ran on one shared machine, one harness after another.</p>

<h2>What each race cost</h2>
<p>Memory per agent is what a lane’s agents held together, divided by the number alive at the busiest moment. Grey rows are harnesses where fewer than half passed: their agents were often stopped early, so their costs can’t be compared with the others.</p>
{detail_html(rows)}
<p class="fine">Races before 13 November kept pass counts and times but no memory or CPU summary, so they are only in the table above. CPU and times are medians. A dash means the figure wasn’t recorded, or the run ended before memory could be sampled.</p>

<h2>How many fit on one machine</h2>
<p>Agents alive at once as the number asked for doubles, on 2 vCPU and 8 GB, 31 October 2026. Each session lasts about 32 seconds. The large number is how many were alive together. A ramp stops when fewer than 95% pass.</p>
<div class="scroll">{density_html(density)}</div>

<h2>Runs with real models</h2>
<p>Four small Python tasks, eight times each, 32 attempts per run and three runs per box. Peak memory counts one agent and every process it started.</p>
<div class="scroll">{cohort_html(runs)}</div>
<p class="fine">30 and 31 October 2026, GPT-6.1 at medium effort. Times and memory are the median of three runs. Codex CLI ran later as its own group with its own tools, so compare it with care.</p>

<h2>All {len(runs)} hub runs</h2>
<p>Everything published, including calibration, cancelled runs and early tests that kept less detail.</p>
<div class="scroll">{ledger_html(runs)}</div>

<h2>Where this comes from</h2>
<p>This page is built by <a href="https://github.com/il-figlio/ante-swarm-bench/tree/main/results">results/report.py</a> from the records beside it. That folder has every race and run, with each agent’s own record. The <a href="https://github.com/il-figlio/ante-swarm-bench/blob/main/docs/methodology.md">method</a> is in the same repository.</p>
<p class="fine">Independent testing, not an official Antigma benchmark. Product names belong to their owners.</p>
</main></body></html>
"""


def main():
    recovered = load(HERE / "races" / "recovered.json")
    rows = [r for f in sorted((HERE / "races").glob("*.json.gz")) for r in lane_rows(load(f), recovered)]
    rows.sort(key=lambda r: (r["created"], ORDER.index(r["harness"])))
    runs = load(HERE / "hub" / "runs.json")["runs"]
    out = {"races.csv": table(RACE_COLUMNS, rows), "hub/runs.csv": table(HUB_COLUMNS, runs), "report.html": page(rows, runs, load(HERE / "studies" / "density-results.json"))}
    stale = [n for n, text in out.items() if not (HERE / n).exists() or (HERE / n).read_text() != text]
    if "--check" in sys.argv:
        sys.exit(f"out of date, run results/report.py: {', '.join(stale)}" if stale else 0)
    for name, text in out.items():
        (HERE / name).write_text(text)
    print(f"{len({r['race'] for r in rows})} races, {len(runs)} hub runs; updated: {', '.join(stale) or 'nothing'}")


if __name__ == "__main__":
    main()
