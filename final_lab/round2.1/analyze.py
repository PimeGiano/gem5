"""Compare 2-bit and 3-bit SRRIP-FP against the one-bit tie breakers."""

import argparse
import configparser
import gzip
from math import exp, log
from pathlib import Path
import re

from run import CASES, ROUND, POLICIES
from experiment import CASE_LABELS, verify_console
from trace_io import VICTIM_RE, stats, write_csv

HIT = re.compile(r"FinalLabRescueHit from=(\d+) new=([01])$")
CHOICE = re.compile(r"FinalLabRescueChoice set=(\d+) baseline=(\d+) way=(\d+) rrpv=(\d+)$")


def check_trace(path, ways, bits, source):
    replacements = ties = hits = marks = changes = 0
    last_victim = None
    with gzip.open(path, "rt") as trace:
        for line in trace:
            if match := VICTIM_RE.match(line):
                cache_set, way, rrpv, tied = map(int, match.groups())
                if not (0 <= way < ways and 0 <= rrpv < 2**bits and 1 <= tied <= ways):
                    raise ValueError(f"Invalid SRRIP victim in {path}: {line}")
                replacements += 1
                ties += tied > 1
                last_victim = cache_set, way, tied
            elif match := HIT.search(line):
                before, new = map(int, match.groups())
                if source != before:
                    raise ValueError(f"Unexpected hit promotion in {path}: {line}")
                hits += 1
                marks += new
            elif match := CHOICE.search(line):
                cache_set, baseline, chosen, rrpv = map(int, match.groups())
                if not (source and last_victim and last_victim[:2] == (cache_set, baseline)
                        and last_victim[2] > 1 and 0 <= chosen < ways
                        and chosen != baseline and rrpv == 2**bits - 1):
                    raise ValueError(f"Unexpected tie change in {path}: {line}")
                last_victim = None
                changes += 1
    return {"full_set": replacements, "ties": ties, "matching_hits": hits,
            "marks_set": marks, "changed_victims": changes}


def measure(path, case, policy):
    workload, suffix = case.rsplit("-", 1)
    ways = int(suffix)
    verify_console(path / "console.log", workload)
    config = configparser.ConfigParser(interpolation=None)
    with (path / "config.ini").open() as source_file:
        config.read_file(source_file)
    l2 = config["system.l2cache"]
    rp = config["system.l2cache.replacement_policy"]
    source = {"rescue": 3, "rescue-early": 2}.get(policy, 0)
    bits = 3 if policy == "srrip-3bit" else 2
    if (l2.getint("assoc") != ways or l2.getint("size") != ways * 16384
            or l2["prefetcher"] != "Null" or rp.getboolean("hit_priority")
            or rp.getint("btp") != 100 or rp.getint("num_bits") != bits
            or rp.getint("promotion_from", fallback=0) != source
            or rp["type"] != ("RescueRRIPRP" if source else "BRRIPRP")):
        raise ValueError(f"Unexpected experiment configuration: {path}")

    counters = stats(path / "stats.txt")
    audit = check_trace(path / "trace.log.gz", ways, bits, source)
    if audit["full_set"] != counters["system.l2cache.replacements"]:
        raise ValueError(f"Replacement trace count differs from gem5 statistics: {path}")
    accesses = counters["system.l2cache.demandAccesses::total"]
    misses = counters["system.l2cache.demandMisses::total"]
    if not 0 <= misses <= accesses or not accesses:
        raise ValueError(f"Unexpected L2 demand counters: {path}")
    measurement = "roi" if config.getboolean("system", "exit_on_work_items") else "whole-program"
    return {
        "case": case, "policy": policy, "measurement": measurement,
        "instructions": counters["simInsts"], "cycles": counters["system.cpu.numCycles"],
        "l2_demand_accesses": accesses, "l2_demand_misses": misses,
        "l2_demand_miss_rate": misses / accesses,
    }, {"case": case, "policy": policy, **audit}


def collect(runs, cases):
    per_case, choices = {}, []
    for case in cases:
        rows = {}
        for policy in POLICIES:
            path = runs / policy / case
            if not path.is_dir() and policy == "srrip":
                path = ROUND.parent / "round2/runs/srrip" / case
                if not path.is_dir():
                    path = ROUND.parent / "round1/runs" / case
            if policy == "rescue-early" and not path.is_dir():
                continue
            row, audit = measure(path, case, policy)
            rows[policy] = row
            choices.append(audit)

        base = rows["srrip"]
        if any(r["measurement"] != base["measurement"] for r in rows.values()):
            raise ValueError(f"Different measurement windows for {case}")
        if (base["measurement"] == "roi" or case.startswith(("stable-", "mixed-"))) and any(
                r["instructions"] != base["instructions"] for r in rows.values()):
            raise ValueError(f"Different instruction counts for {case}")
        for row in rows.values():
            for baseline, label in (("srrip", "2bit"), ("srrip-3bit", "3bit")):
                ref = rows[baseline]
                row[f"cycles_vs_{label}_pct"] = 100 * (row["cycles"] / ref["cycles"] - 1)
                row[f"miss_rate_vs_{label}_pp"] = 100 * (
                    row["l2_demand_miss_rate"] - ref["l2_demand_miss_rate"])
        per_case[case] = rows
    return per_case, choices


def rates_of_change(per_case, candidate, baseline):
    pairs = [(rows[candidate], rows[baseline]) for rows in per_case.values() if candidate in rows]
    return (100 * (exp(sum(log(a["cycles"] / b["cycles"]) for a, b in pairs) / len(pairs)) - 1),
            100 * sum(a["l2_demand_miss_rate"] - b["l2_demand_miss_rate"]
                      for a, b in pairs) / len(pairs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=ROUND / "runs")
    parser.add_argument("--out", type=Path, default=ROUND / "results")
    parser.add_argument("--case", choices=CASES, action="append")
    args = parser.parse_args()
    per_case, choices = collect(args.runs, dict.fromkeys(args.case or CASES))
    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / "performance.csv", [r for rows in per_case.values() for r in rows.values()])
    write_csv(args.out / "decisions.csv", choices)
    for case, rows in per_case.items():
        cells = [f'{p}={r["l2_demand_miss_rate"]:.3%}/{r["cycles"]:,}' for p, r in rows.items()]
        print(f"{CASE_LABELS[case]}: {' | '.join(cells)}")
    for policy in POLICIES[2:]:
        if any(policy in rows for rows in per_case.values()):
            for baseline in POLICIES[:2]:
                cycles, miss_rate = rates_of_change(per_case, policy, baseline)
                print(f"{policy} vs {baseline}: {cycles:+.3f}% cycles, {miss_rate:+.3f} pp miss rate")


if __name__ == "__main__":
    main()
