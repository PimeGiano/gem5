"""Validate Round 3 timing and selection traces, then export comparisons."""

import argparse
from collections import Counter
import configparser
import csv
import gzip
from math import expm1, fsum, log
from pathlib import Path
import re

from run import ARCHIVE, CASES, NEW, POLICIES, ROUND, complete
from experiment import REAL_CASES
from trace_io import VICTIM_RE, stats, write_csv

MODES = {"tie-mru": 4, "adaptive-tie-mru": 5, "tie-tag-mru": 6}
SAMPLE = re.compile(r"FinalLabRankSample set=(\d+)$")
EXPIRE = re.compile(r"FinalLabPairExpire set=(\d+)$")
FEEDBACK = re.compile(r"FinalLabRankFeedback set=(\d+) vote=(-?\d+) score=(-?\d+)$")
CHOICE = re.compile(r"FinalLabRankChoice set=(\d+) baseline=(\d+) way=(\d+) "
                    r"base_rank=(\d+) rank=(\d+) score=(-?\d+)$")


def sampled(cache_set):
    return 0 <= cache_set < 256 and cache_set % 8 == cache_set // 8 % 8


def audit(path, ways, adaptive):
    totals = Counter()
    scores = {}
    last = None
    with gzip.open(path, "rt") as source:
        for line in source:
            if match := VICTIM_RE.match(line):
                cache_set, way, rrpv, ties = map(int, match.groups())
                if not (0 <= cache_set < 256 and 0 <= way < ways
                        and 0 <= rrpv <= 3 and 1 <= ties <= ways):
                    raise ValueError(f"Invalid RRIP choice in {path}: {line}")
                last = cache_set, way, ties
                totals["full_set"] += 1
                totals["ties"] += ties > 1
            elif match := SAMPLE.search(line):
                if not (adaptive and last and last[0] == int(match[1]) and last[2] > 1
                        and sampled(last[0])):
                    raise ValueError(f"Invalid sample in {path}: {line}")
                totals["samples"] += 1
            elif match := FEEDBACK.search(line):
                cache_set, vote, score = map(int, match.groups())
                region = cache_set // 32
                if not adaptive or not sampled(cache_set) or vote not in (-1, 1) or not -7 <= score <= 7:
                    raise ValueError(f"Invalid feedback in {path}: {line}")
                if region in scores and score != min(7, max(-7, scores[region] + vote)):
                    raise ValueError(f"Invalid score transition in {path}: {line}")
                scores[region] = score
                totals["resolved"] += 1
                totals["mru_first"] += vote < 0
            elif match := EXPIRE.search(line):
                if not adaptive or not sampled(int(match[1])):
                    raise ValueError(f"Invalid expiry in {path}: {line}")
                totals["expired"] += 1
            elif match := CHOICE.search(line):
                cache_set, first, chosen, old_rank, rank, score = map(int, match.groups())
                if not (last and last[:2] == (cache_set, first) and last[2] > 1
                        and 0 <= chosen < ways and chosen != first and 0 <= rank < old_rank < ways):
                    raise ValueError(f"Override must pick a more recent tied way in {path}: {line}")
                if ((adaptive and (score < 2 or scores.get(cache_set // 32, score) != score))
                        or (not adaptive and score != 0)):
                    raise ValueError(f"Override lacks supporting evidence in {path}: {line}")
                totals["changes"] += 1
                last = None
    return {key: totals[key] for key in (
        "full_set", "ties", "samples", "resolved", "mru_first", "expired", "changes",
    )}


def measure(case, policy):
    path = ROUND / "runs" / policy / case
    if not complete(path, case):
        raise ValueError(f"Missing completed run {path}")
    cfg = configparser.ConfigParser(interpolation=None)
    with (path / "config.ini").open() as source:
        cfg.read_file(source)
    rp = cfg["system.l2cache.replacement_policy"]
    l2 = cfg["system.l2cache"]
    ways = int(case.rsplit("-", 1)[1])
    if (l2.getint("assoc") != ways or l2.getint("size") != 16384 * ways
            or cfg.getint("system", "cache_line_size") != 64 or l2["prefetcher"] != "Null"):
        raise ValueError(f"Unexpected cache geometry: {path}")
    if policy == "mru":
        valid = rp["type"] == "MRURP"
    elif policy == "srrip-rank-budget":
        valid = rp["type"] == "BRRIPRP" and rp.getint("num_bits") == 1 + ways.bit_length()
    else:
        valid = (rp["type"] == "RescueRRIPRP" and rp.getint("num_bits") == 2
                 and rp.getint("promotion_from") == MODES[policy])
    if not valid or (policy != "mru" and (rp.getboolean("hit_priority") or rp.getint("btp") != 100)):
        raise ValueError(f"Unexpected replacement policy: {path}")
    s = stats(path / "stats.txt")
    misses = s["system.l2cache.demandMisses::total"]
    accesses = s["system.l2cache.demandAccesses::total"]
    if not accesses or not 0 <= misses <= accesses:
        raise ValueError(f"Invalid L2 demand counters: {path}")
    decisions = None
    if policy in NEW:
        decisions = audit(path / "trace.log.gz", ways, policy == "adaptive-tie-mru")
        if decisions["full_set"] != s["system.l2cache.replacements"]:
            raise ValueError(f"Full-set events differ from gem5 replacement counter: {path}")
    return {"case": case, "policy": policy, "cycles": s["system.cpu.numCycles"],
            "misses": misses, "accesses": accesses, "miss_rate": misses / accesses,
            "instructions": s["simInsts"], "roi": cfg.getboolean("system", "exit_on_work_items"),
            "source": str(path.relative_to(ROUND.parent))}, decisions


def archived():
    with (ROUND.parent / "round2.3/results/comparison.csv").open() as source:
        rows = csv.DictReader(source)
        return {(r["case"], r["policy"]): {
            **{key: r[key] for key in ("case", "policy", "source")},
            **{key: int(r[key]) for key in ("cycles", "misses", "accesses", "instructions")},
            "miss_rate": float(r["miss_rate"]), "roi": r["roi"] == "True",
        } for r in rows if r["policy"] in ARCHIVE}


def summarize(data, cases):
    public = {*REAL_CASES, "gapbs-pr-college-8"}
    groups = (("all", cases), ("public", [c for c in cases if c in public]),
              ("control", [c for c in cases if c not in public]))
    comparisons = []
    for group, subset in groups:
        if not subset:
            continue
        for policy in NEW:
            for baseline in ("srrip", "srrip-rank-budget", "pair-rrip", "fixed-history",
                             "rescue-early", "best-old", "mru"):
                if baseline == "best-old":
                    pairs = [(data[c, policy], min((data[c, p] for p in ARCHIVE if p != "oracle-tie"),
                                                   key=lambda row: row["cycles"])) for c in subset]
                else:
                    pairs = [(data[c, policy], data[c, baseline]) for c in subset]
                cycles = 100 * expm1(fsum(log(a["cycles"] / b["cycles"]) for a, b in pairs) / len(pairs))
                miss_rate = 100 * fsum(a["miss_rate"] - b["miss_rate"] for a, b in pairs) / len(pairs)
                wins = sum(a["cycles"] < b["cycles"] and a["miss_rate"] < b["miss_rate"] for a, b in pairs)
                comparisons.append({"group": group, "policy": policy, "baseline": baseline,
                                    "cases": len(pairs), "cycles_change_pct": cycles,
                                    "miss_rate_change_pp": miss_rate, "both_win": wins})
    return comparisons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--out", type=Path, default=ROUND / "results")
    args = parser.parse_args()
    cases = tuple(dict.fromkeys(args.case or CASES))
    data, decisions = archived(), []
    for case in cases:
        base = data[case, "srrip"]
        for policy in POLICIES:
            if policy not in ARCHIVE:
                data[case, policy], audit_row = measure(case, policy)
                if audit_row is not None:
                    decisions.append({"case": case, "policy": policy, **audit_row})
            row = data[case, policy]
            if row["roi"] != base["roi"] or (row["roi"] and row["instructions"] != base["instructions"]):
                raise ValueError(f"Instruction stream / ROI mismatch: {case}/{policy}")
            row["cycle_ratio"] = row["cycles"] / base["cycles"]
    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / "comparison.csv", [data[c, p] for c in cases for p in POLICIES])
    write_csv(args.out / "decisions.csv", decisions)
    write_csv(args.out / "summary.csv", summarize(data, cases))


if __name__ == "__main__":
    main()
