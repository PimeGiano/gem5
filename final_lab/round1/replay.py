"""Compare SRRIP tie breaking on the same L2 data-request stream."""

import argparse
import configparser
import gzip
import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROUND = Path(__file__).resolve().parent
sys.path.insert(0, str(ROUND.parent))
from trace_io import READ_RE, VICTIM_RE, stats, write_csv
from experiment import CASES, REAL_CASES, verify_console
POLICIES = ("SRRIP", "SRRIP+recency", "SRRIP+oracle tie", "MIN")
@dataclass
class Way:
    block: int
    last: int
    next_use: int
    rrpv: int = 2


@dataclass
class Outcome:
    misses: bytearray
    ties: Counter
    opportunities: Counter
    examples: dict


def future_uses(blocks):
    """Record the next index of this block, or a sentinel larger than any index."""
    next_seen = {}
    result = [len(blocks)] * len(blocks)
    for index in range(len(blocks) - 1, -1, -1):
        block = blocks[index]
        result[index] = next_seen.get(block, len(blocks))
        next_seen[block] = index
    return result


def replay(blocks, sets, ways, policy, next_use):
    cache = [[] for _ in range(sets)]
    misses = bytearray(len(blocks))
    ties = Counter()
    opportunities = Counter()
    examples = {}
    for index, block in enumerate(blocks):
        entries = cache[block % sets]
        hit = next((entry for entry in entries if entry.block == block), None)
        if hit is not None:
            hit.last = index
            hit.next_use = next_use[index]
            hit.rrpv = max(0, hit.rrpv - 1)  # hit_priority=False (FP)
            continue

        misses[index] = 1
        incoming = Way(block, index, next_use[index])
        if len(entries) < ways:
            entries.append(incoming)  # first invalid way
            continue

        if policy == "MIN":
            victim = max(range(ways), key=lambda way: entries[way].next_use)
        else:
            highest = max(entry.rrpv for entry in entries)
            candidates = [way for way, entry in enumerate(entries) if entry.rrpv == highest]
            ties[len(candidates)] += 1
            if policy == "SRRIP+oracle tie":
                victim = max(candidates, key=lambda way: entries[way].next_use)
            elif policy == "SRRIP+recency":
                victim = min(candidates, key=lambda way: entries[way].last)
            else:
                victim = candidates[0]
                all_next = max(entry.next_use for entry in entries)
                tied_next = max(entries[way].next_use for way in candidates)
                can_improve = entries[victim].next_use < tied_next
                restricted = tied_next < all_next
                kind = f"{'better_tie' if can_improve else 'same_tie'}_" \
                       f"{'restricted' if restricted else 'unrestricted'}"
                opportunities[kind] += 1
                if kind not in examples:
                    examples[kind] = {
                        "request": index + 1,
                        "set": block % sets,
                        "incoming_block": block,
                        "highest_rrpv": highest,
                        "default_way": victim,
                        "ways": [
                            {
                                "way": way,
                                "block": entry.block,
                                "rrpv": entry.rrpv,
                                "next_request": (
                                    entry.next_use + 1 if entry.next_use < len(blocks)
                                    else None
                                ),
                            } for way, entry in enumerate(entries)
                        ],
                    }
            for entry in entries:
                entry.rrpv += 3 - highest

        entries[victim] = incoming
    return Outcome(misses, ties, opportunities, examples)


def verify_toy_sequence():
    blocks = [ord(symbol) - ord("A") for symbol in "ABCDEABCE"]
    next_use = future_uses(blocks)
    actual = {
        policy: sum(replay(blocks, 1, 4, policy, next_use).misses)
        for policy in POLICIES
    }
    expected = dict(zip(POLICIES, (8, 8, 5, 5)))
    if actual != expected:
        raise RuntimeError(f"Toy sequence mismatch: expected {expected}, got {actual}")
    return actual


def load_geometry(path):
    config = configparser.ConfigParser(interpolation=None)
    with path.open() as source:
        config.read_file(source)
    block_size = config.getint("system", "cache_line_size")
    size = config.getint("system.l2cache", "size")
    ways = config.getint("system.l2cache", "assoc")
    set_count, remainder = divmod(size, ways * block_size)
    policy = config["system.l2cache.replacement_policy"]
    tags = config["system.l2cache.tags.indexing_policy"]
    if (
        remainder or set_count <= 0 or set_count & (set_count - 1)
        or tags["type"] != "TaggedSetAssociative"
        or policy["type"] != "BRRIPRP" or policy.getint("num_bits") != 2
        or policy.getboolean("hit_priority") or policy.getint("btp") != 100
        or config["system.l2cache"]["prefetcher"] != "Null"
    ):
        raise ValueError(f"Unsupported replay geometry or replacement policy: {path}")
    return block_size, set_count, ways, size


def load_trace(path, block_size, sets, ways):
    blocks, tag_misses, ticks = [], bytearray(), []
    live_ties, pcs, accessed_sets = Counter(), Counter(), Counter()
    with gzip.open(path, "rt") as trace:
        for line in trace:
            if "FinalLabRead" in line:
                match = READ_RE.match(line)
                if match is None:
                    raise ValueError(f"Unrecognized read record: {line.strip()}")
                tick, address, pc, has_pc, tag_hit = match.groups()
                address = int(address, 0)
                if address % block_size:
                    raise ValueError(f"Unaligned block in {path}: {address:#x}")
                block = address // block_size
                blocks.append(block)
                ticks.append(int(tick))
                tag_misses.append(tag_hit == "0")
                if has_pc == "1":
                    pcs[pc] += 1
                accessed_sets[block % sets] += 1
            elif "FinalLabVictim" in line:
                match = VICTIM_RE.match(line)
                if match is None:
                    raise ValueError(f"Unrecognized victim record: {line.strip()}")
                set_id, way, rrpv, ties = map(int, match.groups())
                if not (0 <= set_id < sets and 0 <= way < ways and 0 <= rrpv <= 3
                        and 1 <= ties <= ways):
                    raise ValueError(f"Inconsistent replacement record: {line.strip()}")
                live_ties[ties] += 1
    if not blocks:
        raise ValueError(f"No demand reads in {path}")
    if any(earlier > later for earlier, later in zip(ticks, ticks[1:])):
        raise ValueError(f"Read records out of timestamp order in {path}")
    return blocks, tag_misses, ticks, live_ties, pcs, accessed_sets


def fraction_removed(baseline, replay_misses, minimum):
    return (baseline - replay_misses) / (baseline - minimum) if baseline > minimum else None


def analyze(case):
    verify_console(case / "console.log", case.name.rsplit("-", 1)[0])
    block_size, sets, ways, cache_size = load_geometry(case / "config.ini")
    blocks, tag_misses, ticks, live_ties, pcs, accessed_sets = load_trace(
        case / "trace.log.gz", block_size, sets, ways
    )
    sim_stats = stats(case / "stats.txt")
    next_use = future_uses(blocks)
    outcomes = {
        policy: replay(blocks, sets, ways, policy, next_use) for policy in POLICIES
    }
    totals = {policy: sum(outcome.misses) for policy, outcome in outcomes.items()}
    if totals["MIN"] > min(totals.values()):
        raise RuntimeError(f"MIN exceeded an online comparator for {case.name}")
    baseline = outcomes["SRRIP"]
    live_count = sum(live_ties.values())
    unique_blocks = set(blocks)
    distinct_per_set = Counter(block % sets for block in unique_blocks)
    windows = []
    window_count = min(5, len(blocks))
    for window in range(window_count):
        start = len(blocks) * window // window_count
        stop = len(blocks) * (window + 1) // window_count
        window_misses = {
            policy: sum(outcome.misses[start:stop]) for policy, outcome in outcomes.items()
        }
        oracle_saved = window_misses["SRRIP"] - window_misses["SRRIP+oracle tie"]
        windows.append({
            "case": case.name, "window": window + 1, "requests": stop - start,
            "first_tick": ticks[start], "last_tick": ticks[stop - 1], **window_misses,
            "oracle_saved_misses": oracle_saved,
            "oracle_saved_per_1000_reads": 1000 * oracle_saved / (stop - start),
            "oracle_gap_closed": fraction_removed(window_misses["SRRIP"],
                                                 window_misses["SRRIP+oracle tie"],
                                                 window_misses["MIN"]),
        })
    return {
        "case": case.name, "block_size": block_size, "sets": sets, "ways": ways,
        "measurement": ("roi" if "FinalLab ROI begin" in
                        (case / "console.log").read_text() else "whole-program"),
        "cache_bytes": cache_size, "requests": len(blocks),
        "unique_blocks": len(unique_blocks), "sets_accessed": len(accessed_sets),
        "sets_with_more_distinct_blocks_than_ways": sum(
            count > ways for count in distinct_per_set.values()
        ),
        "max_distinct_blocks_in_a_set": max(distinct_per_set.values()),
        "pc_known": sum(pcs.values()), "top_pcs": pcs.most_common(5),
        "live_tag_misses": sum(tag_misses),
        "read_outcome_disagreements": sum(
            live != offline for live, offline in zip(tag_misses, baseline.misses)
        ),
        "live_ties": dict(sorted(live_ties.items())),
        "live_tie_fraction": 1 - live_ties[1] / live_count if live_count else None,
        "replay_ties": dict(sorted(baseline.ties.items())),
        "opportunities": dict(sorted(baseline.opportunities.items())),
        "examples": baseline.examples,
        "misses": totals, "oracle_gap_closed": fraction_removed(
            totals["SRRIP"], totals["SRRIP+oracle tie"], totals["MIN"]
        ),
        "stats": sim_stats,
        "windows": windows,
    }


def opportunity_rows(results):
    rows = []
    for item in results:
        misses = item["misses"]
        baseline, oracle, minimum = (misses[key] for key in
                                    ("SRRIP", "SRRIP+oracle tie", "MIN"))
        saved = baseline - oracle
        steady = item["windows"][1:-1]
        central_saved = sum(w["SRRIP"] - w["SRRIP+oracle tie"] for w in steady)
        central_baseline = sum(w["SRRIP"] for w in steady)
        rows.append({
            "case": item["case"], "measurement": item["measurement"],
            "workload_type": "published" if item["case"] in REAL_CASES else "control",
            "trace_reads": item["requests"], "actual_full_set_victims": sum(item["live_ties"].values()),
            "actual_tie_fraction": item["live_tie_fraction"],
            "sets_with_more_distinct_blocks_than_ways":
                item["sets_with_more_distinct_blocks_than_ways"],
            "srrip_misses": baseline, "recency_tie_misses": misses["SRRIP+recency"],
            "oracle_tie_misses": oracle, "min_misses": minimum,
            "oracle_saved_misses": saved,
            "oracle_reduction_pct": 100 * saved / baseline if baseline else None,
            "oracle_saved_per_1000_reads": 1000 * saved / item["requests"],
            "oracle_gap_closed_pct": (100 * (saved / (baseline - minimum))
                                      if baseline > minimum else None),
            "middle_60pct_saved_misses": central_saved,
            "middle_60pct_reduction_pct": (
                100 * central_saved / central_baseline if central_baseline else None
            ),
        })
    return sorted(rows, key=lambda row: row["oracle_saved_per_1000_reads"], reverse=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=ROUND / "runs")
    parser.add_argument("--out", type=Path, default=ROUND / "results")
    parser.add_argument("--case", action="append", choices=CASES)
    args = parser.parse_args()
    verify_toy_sequence()
    cases = sorted(args.runs / case for case in CASES
                   if (args.runs / case / "trace.log.gz").exists())
    if args.case:
        cases = [case for case in cases if case.name in args.case]
        if missing := set(args.case) - {case.name for case in cases}:
            parser.error(f"No gem5 traces for {', '.join(sorted(missing))}")
    if not cases:
        parser.error(f"No gem5 traces under {args.runs}")
    results = [analyze(case) for case in cases]
    args.out.mkdir(parents=True, exist_ok=True)
    opportunities = opportunity_rows(results)
    screen = [row for row in opportunities if row["workload_type"] == "published"]
    metrics = {row["case"]: row for row in opportunities}
    (args.out / "analysis.json").write_text(json.dumps({
        "cases": results, "real_screening": screen,
    }, indent=2) + "\n")
    write_csv(args.out / "summary.csv", [
        {
            "case": item["case"], "ways": item["ways"], "requests": item["requests"],
            "live_tag_misses": item["live_tag_misses"], "read_outcome_disagreements":
                item["read_outcome_disagreements"],
            "live_full_set_victim_samples": sum(item["live_ties"].values()),
            "live_tie_fraction": item["live_tie_fraction"],
            **item["misses"],
            **{key: metrics[item["case"]][key] for key in (
                "measurement", "workload_type", "sets_with_more_distinct_blocks_than_ways",
                "oracle_saved_misses", "oracle_reduction_pct", "oracle_saved_per_1000_reads",
                "oracle_gap_closed_pct", "middle_60pct_saved_misses", "middle_60pct_reduction_pct",
            )},
        } for item in results
    ])
    write_csv(args.out / "windows.csv", [row for item in results for row in item["windows"]])
    write_csv(args.out / "ties.csv", [
        {
            "case": item["case"], "candidates": candidates,
            "gem5_full_set": item["live_ties"].get(candidates, 0),
            "replay_full_set": item["replay_ties"].get(candidates, 0),
        } for item in results for candidates in range(1, item["ways"] + 1)
    ])
    for item in results:
        print(f'{item["case"]}: {item["requests"]} requests, {item["misses"]}')


if __name__ == "__main__":
    main()
