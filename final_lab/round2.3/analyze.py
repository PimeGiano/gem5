"""Export live metrics, reference alignment and exact fixed-stream miss rates."""

import argparse
from collections import Counter
import configparser
import gzip
from pathlib import Path
import re
import sys

from run import CASES, EXTRA, ORACLES, POLICIES, ROUND, SEARCH, archive, complete, demand_keys
from trace_io import VICTIM_RE, stats, write_csv

sys.path.append(str(ROUND.parent / "round1"))
from replay import future_uses, replay, verify_toy_sequence

ALIGN = re.compile(r"FinalLabOracleAlign set=(\d+) status=(exact|resync|unmatched) skipped=(\d+)$")
CHOICE = re.compile(r"FinalLabOracleChoice set=(\d+) base=(\d+) way=(\d+)$")


def read_run(case, policy, path):
    if not complete(path, case):
        raise ValueError(f"Run incomplete: {path}")
    cfg = configparser.ConfigParser(interpolation=None)
    with (path / "config.ini").open() as file:
        cfg.read_file(file)
    ways = int(case.rsplit("-", 1)[1])
    l2 = cfg["system.l2cache"]
    rp = cfg["system.l2cache.replacement_policy"]
    expected = "ReuseTieRRIPRP" if policy in ORACLES else (
        "BRRIPRP" if policy == "srrip" else "RescueRRIPRP")
    if (l2.getint("assoc") != ways or l2.getint("size") != 16384 * ways
            or rp["type"] != expected or rp.getint("num_bits") != 2
            or rp.getint("btp") != 100 or rp.getboolean("hit_priority")
            or l2["prefetcher"] != "Null"
            or cfg.getint("system", "cache_line_size") != 64):
        raise ValueError(f"Mismatched config: {path}")
    if policy in ORACLES and (rp.getboolean("oracle_all") != (policy == "oracle-all")
                              or not rp["oracle_input"]):
        raise ValueError(f"Mismatched oracle: {path}")
    modes = {"rescue": 3, "rescue-early": 2, "fixed-history": 1, "pair-rrip": 0}
    if policy in modes and rp.getint("promotion_from") != modes[policy]:
        raise ValueError(f"Mismatched history policy: {path}")
    s = stats(path / "stats.txt")
    accesses = s["system.l2cache.demandAccesses::total"]
    misses = s["system.l2cache.demandMisses::total"]
    if not 0 <= misses <= accesses or not accesses:
        raise ValueError(f"Invalid counters: {path}")
    return {"case": case, "policy": policy, "cycles": s["system.cpu.numCycles"],
            "misses": misses, "accesses": accesses, "miss_rate": misses / accesses,
            "instructions": s["simInsts"], "roi": cfg.getboolean("system", "exit_on_work_items")}


def alignment(path, ways, policy):
    counts = Counter()
    last_victim = None
    with gzip.open(path, "rt") as source:
        for line in source:
            if match := VICTIM_RE.match(line):
                cache_set, way, _, tied = map(int, match.groups())
                last_victim = cache_set, way, tied
            elif match := ALIGN.search(line):
                cache_set, status, skip = match.groups()
                skips = int(skip)
                if not (0 <= int(cache_set) < 256 and 0 <= skips < 16
                        and bool(skips) == (status == "resync")):
                    raise ValueError(f"Invalid oracle alignment: {line}")
                counts[status] += 1
                counts["reference_skipped"] += skips
            elif match := CHOICE.search(line):
                cache_set, first, second = map(int, match.groups())
                if not (0 <= cache_set < 256 and 0 <= first < ways
                        and 0 <= second < ways and first != second
                        and last_victim and last_victim[:2] == (cache_set, first)
                        and (policy == "oracle-all" or last_victim[2] >= 2)):
                    raise ValueError(f"Invalid oracle choice: {line}")
                counts["overrides"] += 1
                last_victim = None
    accesses = counts["exact"] + counts["resync"] + counts["unmatched"]
    if not accesses or accesses != sum(1 for _ in demand_keys(path)):
        raise ValueError(f"Oracle alignment coverage mismatch: {path}")
    return {key: counts[key] for key in ("exact", "resync", "unmatched", "reference_skipped", "overrides")} | {
        "exact_fraction": counts["exact"] / accesses,
        "matched_fraction": (counts["exact"] + counts["resync"]) / accesses,
    }


def fixed_stream(path, ways):
    with path.open() as source:
        keys = [int(line, 16) for line in source]
    # Move the security bit above the set index so replay keeps the same sets.
    blocks = [((key >> 1) & 255) | ((key & 1) << 8) | ((key >> 9) << 9) for key in keys]
    future = future_uses(blocks)
    results = []
    for name, policy in (("srrip", "SRRIP"), ("oracle-tie", "SRRIP+oracle tie"),
                         ("oracle-all", "MIN")):
        misses = sum(replay(blocks, 256, ways, policy, future).misses)
        results.append({"policy": name, "accesses": len(blocks), "misses": misses,
                        "miss_rate": misses / len(blocks)})
    if any(row["misses"] < results[-1]["misses"] for row in results[:-1]):
        raise ValueError(f"MIN exceeded a comparator on {path}")
    return results


def search_results():
    results = []
    for case in EXTRA:
        runs = [read_run(case, policy, ROUND / "search" / policy / case) for policy in SEARCH]
        baseline = runs[0]
        for run in runs:
            results.append({**run, "cycle_change_pct": 100 * (run["cycles"] / baseline["cycles"] - 1),
                            "miss_rate_change_pp": 100 * (run["miss_rate"] - baseline["miss_rate"])})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extra", choices=EXTRA, action="append", default=[])
    parser.add_argument("--case", choices=(*CASES, *EXTRA), action="append")
    parser.add_argument("--search-only", action="store_true")
    parser.add_argument("--out", type=Path, default=ROUND / "results")
    args = parser.parse_args()
    out = args.out
    out.mkdir(exist_ok=True, parents=True)
    if args.search_only:
        write_csv(out / "search.csv", search_results())
        return
    verify_toy_sequence()
    root = ROUND / "runs"
    results, timings, offline = [], [], []
    for case in dict.fromkeys(args.case or (*CASES, *args.extra)):
        baseline = None
        for policy in POLICIES:
            path = root / policy / case
            if not complete(path, case):
                path = archive(case, policy) or ROUND / "search" / policy / case
            row = read_run(case, policy, path)
            if baseline is None:
                baseline = row
            if (row["roi"] != baseline["roi"] or (row["roi"] and
                    row["instructions"] != baseline["instructions"])):
                raise ValueError(f"Mismatched instruction stream or ROI: {path}")
            results.append({**row, "cycle_ratio": row["cycles"] / baseline["cycles"],
                            "source": str(path.relative_to(ROUND.parent))})
            if policy in ORACLES:
                timings.append({"case": case, "policy": policy, **alignment(
                    path / "trace.log.gz", int(case.rsplit("-", 1)[1]), policy)})
        offline.extend({"case": case, **row} for row in fixed_stream(
            root / "reference" / f"{case}.hex", int(case.rsplit("-", 1)[1])))
    write_csv(out / "comparison.csv", results)
    write_csv(out / "oracle_alignment.csv", timings)
    write_csv(out / "fixed_stream.csv", offline)


if __name__ == "__main__":
    main()
