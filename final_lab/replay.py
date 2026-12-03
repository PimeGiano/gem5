"""Compare SRRIP tie breaking on the same L2 data-request stream."""

import argparse
import configparser
import csv
import gzip
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

LAB = Path(__file__).resolve().parent
POLICIES = ("SRRIP", "SRRIP+recency", "SRRIP+oracle tie", "MIN")
READ_RE = re.compile(
    r"^\s*(\d+): system\.l2cache: FinalLabRead block=(0x[0-9a-f]+|0)"
    r" pc=(0x[0-9a-f]+|0) has_pc=([01]) tag_hit=([01])$"
)
VICTIM_RE = re.compile(
    r"^\s*\d+: system\.l2cache\.replacement_policy: FinalLabVictim "
    r"set=(\d+) way=(\d+) rrpv=(\d+) ties=(\d+)$"
)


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
    if not blocks or not live_ties:
        raise ValueError(f"No demand reads or full-set victim samples in {path}")
    if any(earlier > later for earlier, later in zip(ticks, ticks[1:])):
        raise ValueError(f"Read records out of timestamp order in {path}")
    return blocks, tag_misses, ticks, live_ties, pcs, accessed_sets


def stats(path):
    requested = {
        "simInsts", "simTicks", "hostSeconds", "system.cpu.numCycles",
        "system.l2cache.demandMisses::total", "system.l2cache.replacements",
    }
    found = {}
    for line in path.read_text().splitlines():
        columns = line.split()
        if len(columns) >= 2 and columns[0] in requested:
            found[columns[0]] = float(columns[1]) if columns[0] == "hostSeconds" else int(columns[1])
    if found.keys() != requested:
        raise ValueError(f"Missing statistics in {path}: {requested - found.keys()}")
    return found


def fraction_removed(baseline, replay_misses, minimum):
    return (baseline - replay_misses) / (baseline - minimum) if baseline > minimum else None


def analyze(case):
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
    windows = []
    for window in range(5):
        start = len(blocks) * window // 5
        stop = len(blocks) * (window + 1) // 5
        window_misses = {
            policy: sum(outcome.misses[start:stop]) for policy, outcome in outcomes.items()
        }
        windows.append({
            "case": case.name, "window": window + 1, "requests": stop - start,
            "first_tick": ticks[start], "last_tick": ticks[stop - 1], **window_misses,
        })
    return {
        "case": case.name, "block_size": block_size, "sets": sets, "ways": ways,
        "cache_bytes": cache_size, "requests": len(blocks),
        "unique_blocks": len(set(blocks)), "sets_accessed": len(accessed_sets),
        "pc_known": sum(pcs.values()), "top_pcs": pcs.most_common(5),
        "live_tag_misses": sum(tag_misses),
        "read_outcome_disagreements": sum(
            live != offline for live, offline in zip(tag_misses, baseline.misses)
        ),
        "live_ties": dict(sorted(live_ties.items())),
        "live_tie_fraction": 1 - live_ties[1] / live_count,
        "replay_ties": dict(sorted(baseline.ties.items())),
        "opportunities": dict(sorted(baseline.opportunities.items())),
        "examples": baseline.examples,
        "misses": totals, "oracle_gap_closed": fraction_removed(
            totals["SRRIP"], totals["SRRIP+oracle tie"], totals["MIN"]
        ),
        "stats": sim_stats,
        "windows": windows,
    }


def write_csv(path, rows):
    with path.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=LAB / "runs")
    parser.add_argument("--out", type=Path, default=LAB / "results")
    args = parser.parse_args()
    toy = verify_toy_sequence()
    cases = sorted(path.parent for path in args.runs.glob("*/trace.log.gz"))
    if not cases:
        parser.error(f"No gem5 traces under {args.runs}")
    results = [analyze(case) for case in cases]
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "analysis.json").write_text(
        json.dumps({"toy": toy, "cases": results}, indent=2) + "\n"
    )
    write_csv(args.out / "summary.csv", [
        {
            "case": item["case"], "ways": item["ways"], "requests": item["requests"],
            "live_tag_misses": item["live_tag_misses"], "read_outcome_disagreements":
                item["read_outcome_disagreements"],
            "live_full_set_victim_samples": sum(item["live_ties"].values()),
            "live_tie_fraction": item["live_tie_fraction"],
            **item["misses"], "oracle_gap_closed": item["oracle_gap_closed"],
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
