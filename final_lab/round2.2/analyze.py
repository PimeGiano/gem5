"""Audit pair learning and compare same-geometry RRIP policies."""

import argparse
import configparser
from collections import Counter
import gzip
from math import expm1, fsum, log
from pathlib import Path
import re

from run import BITS, CASES, HISTORY, POLICIES, PRESSURE, REAL_CASES, ROUND, archived
from experiment import verify_console
from trace_io import VICTIM_RE, stats, write_csv

SAMPLE = re.compile(r"FinalLabPairSample set=(\d+) first=(\d+) second=(\d+)$")
LEARN = re.compile(r"FinalLabPairLearn set=(\d+) low=(\d+) high=(\d+) sooner=(\d+) score=(-?\d+)$")
EXPIRE = re.compile(r"FinalLabPairExpire set=(\d+)$")
CHOICE = re.compile(r"FinalLabPairChoice set=(\d+) baseline=(\d+) way=(\d+) "
                    r"first=(\d+) second=(\d+) score=(\d+) rrpv=(\d+)$")
EARLY_CHOICE = re.compile(r"FinalLabRescueChoice set=(\d+) baseline=(\d+) way=(\d+) rrpv=(\d+)$")


def sampled(cache_set):
    return 0 <= cache_set < 256 and cache_set % 8 == cache_set // 8 % 8


def audit(path, policy, ways):
    counts = Counter()
    scores = {}
    last = None
    with gzip.open(path, "rt") as trace:
        for line in trace:
            if match := VICTIM_RE.match(line):
                cache_set, way, rrpv, ties = map(int, match.groups())
                if not (0 <= cache_set < 256 and 0 <= way < ways and 1 <= ties <= ways
                        and 0 <= rrpv < 2 ** BITS.get(policy, 2)):
                    raise ValueError(f"Invalid SRRIP candidate: {path}: {line}")
                last = cache_set, way, ties
                counts["full_set"] += 1
                counts["ties"] += ties > 1
            elif match := SAMPLE.search(line):
                cache_set, a, b = map(int, match.groups())
                if (policy != "pair-rrip" or not sampled(cache_set) or not last
                        or last[0] != cache_set or last[2] <= 1
                        or a == b or not (0 <= a < 4 and 0 <= b < 4)):
                    raise ValueError(f"Invalid sample: {path}: {line}")
                counts["sampled_pairs"] += 1
            elif match := LEARN.search(line):
                cache_set, low, high, sooner, score = map(int, match.groups())
                if (policy != "pair-rrip" or not sampled(cache_set) or not 0 <= low < high < 4
                        or sooner not in (low, high) or not -7 <= score <= 7):
                    raise ValueError(f"Invalid feedback: {path}: {line}")
                key = low, high
                if key in scores:
                    expected = min(7, max(-7, scores[key] + (1 if sooner == low else -1)))
                    if score != expected:
                        raise ValueError(f"Incorrect evidence update: {path}: {line}")
                scores[key] = score
                counts["resolved_pairs"] += 1
            elif match := EXPIRE.search(line):
                if policy != "pair-rrip" or not sampled(int(match[1])):
                    raise ValueError(f"Invalid timeout: {path}: {line}")
                counts["expired_pairs"] += 1
            elif match := CHOICE.search(line):
                cache_set, baseline, chosen, a, b, score, rrpv = map(int, match.groups())
                if (not last or last[:2] != (cache_set, baseline) or last[2] <= 1 or rrpv != 3
                        or not 0 <= chosen < ways or chosen == baseline
                        or not (0 <= a < 4 and 0 <= b < 4) or a == b):
                    raise ValueError(f"Invalid override: {path}: {line}")
                key = min(a, b), max(a, b)
                if policy == "pair-rrip":
                    if score < 2 or (key in scores and scores[key] * (1 if a < b else -1) != score):
                        raise ValueError(f"Unsupported override: {path}: {line}")
                elif policy != "fixed-history" or score != a - b or score <= 0:
                    raise ValueError(f"Unexpected fixed override: {path}: {line}")
                counts["changed"] += 1
            elif match := EARLY_CHOICE.search(line):
                cache_set, baseline, chosen, rrpv = map(int, match.groups())
                if (policy != "rescue-early" or not last or last[:2] != (cache_set, baseline)
                        or last[2] <= 1 or rrpv != 3 or not 0 <= chosen < ways or chosen == baseline):
                    raise ValueError(f"Invalid single-bit override: {path}: {line}")
                counts["changed"] += 1
    return {name: counts[name] for name in (
        "full_set", "ties", "sampled_pairs", "resolved_pairs", "expired_pairs", "changed",
    )}


def measure(path, case, policy):
    name, ways = case.rsplit("-", 1)
    ways = int(ways)
    verify_console(path / "console.log", name)
    cfg = configparser.ConfigParser(interpolation=None)
    with (path / "config.ini").open() as source:
        cfg.read_file(source)
    l2 = cfg["system.l2cache"]
    rp = cfg["system.l2cache.replacement_policy"]
    if (l2.getint("assoc") != ways or l2.getint("size") != ways * 16384
            or cfg.getint("system", "cache_line_size") != 64
            or l2["prefetcher"] != "Null" or rp.getboolean("hit_priority")
            or rp.getint("btp") != 100 or rp.getint("num_bits") != BITS.get(policy, 2)
            or rp["type"] != ("BRRIPRP" if policy in BITS else "RescueRRIPRP")
            or rp.getint("promotion_from", fallback=-1) != HISTORY.get(policy, -1)):
        raise ValueError(f"Unexpected simulated configuration: {path}")
    s = stats(path / "stats.txt")
    access = s["system.l2cache.demandAccesses::total"]
    misses = s["system.l2cache.demandMisses::total"]
    if not 0 <= misses <= access or not access:
        raise ValueError(f"Invalid miss counters: {path}")
    decisions = audit(path / "trace.log.gz", policy, ways)
    if decisions["full_set"] != s["system.l2cache.replacements"]:
        raise ValueError(f"Replacement count mismatch: {path}")
    return {"case": case, "policy": policy, "cycles": s["system.cpu.numCycles"],
            "misses": misses, "accesses": access, "miss_rate": misses / access,
            "instructions": s["simInsts"], "roi": cfg.getboolean("system", "exit_on_work_items"),
            **decisions}


def changes(model, baseline):
    return (100 * expm1(fsum(log(a["cycles"] / b["cycles"]) for a, b in zip(model, baseline)) / len(model)),
            100 * fsum(a["miss_rate"] - b["miss_rate"] for a, b in zip(model, baseline)) / len(model))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=ROUND / "runs")
    parser.add_argument("--out", type=Path, default=ROUND / "results")
    parser.add_argument("--case", choices=CASES, action="append")
    args = parser.parse_args()
    cases = tuple(dict.fromkeys(args.case or CASES))
    measurements = {}
    for case in cases:
        for policy in POLICIES:
            path = args.runs / policy / case
            if not path.is_dir():
                path = archived(case, policy)
            if path is None:
                raise ValueError(f"Missing {case}/{policy}")
            measurements[case, policy] = measure(path, case, policy)
        policies = [measurements[case, policy] for policy in POLICIES]
        if len({row["roi"] for row in policies}) != 1 or (policies[0]["roi"]
                and len({row["instructions"] for row in policies}) != 1):
            raise ValueError(f"Different measurement regions for {case}")
    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / "comparison.csv", list(measurements.values()))
    summaries = []
    for label, group in (("8-way", REAL_CASES), ("2-way", PRESSURE)):
        subset = [case for case in group if case in cases]
        if not subset:
            continue
        for model in ("rescue-early", "fixed-history", "pair-rrip"):
            for base in (*BITS, "fastest-srrip", "fixed-history"):
                if base == model:
                    continue
                a = [measurements[case, model] for case in subset]
                if base == "fastest-srrip":
                    b = [min((measurements[case, p] for p in BITS), key=lambda row: row["cycles"])
                         for case in subset]
                else:
                    b = [measurements[case, base] for case in subset]
                cycle, miss = changes(a, b)
                wins = sum(x["cycles"] < y["cycles"] and x["miss_rate"] < y["miss_rate"]
                           for x, y in zip(a, b))
                summaries.append({"group": label, "cases": len(subset), "policy": model,
                                  "baseline": base, "cycle_change_pct": cycle,
                                  "miss_rate_change_pp": miss, "both_win": wins})
                if model == "pair-rrip":
                    print(f"{label}, vs {base}: {cycle:+.3f}% cycles, {miss:+.3f} pp miss, {wins} wins")
    write_csv(args.out / "summary.csv", summaries)


if __name__ == "__main__":
    main()
