"""Audit PageRank and the stable-4 control using detailed cache events."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import re

from replay import ROUND, load_geometry
from trace_io import READ_RE, VICTIM_RE, stats

ACCESS = re.compile(
    r"^\s*(\d+): system\.l2cache: access for (\w+) "
    r"\[([0-9a-f]+):[0-9a-f]+\].*?\b(hit|miss)\b"
)
REPLACEMENT = re.compile(
    r"^\s*\d+: system\.l2cache: Replacement victim: "
    r".*?valid: ([01]) \| set: (\S+) way: (\S+)$"
)

SHADOW_ACCESS = re.compile(r"system\.l2cache: access for (\w+) \[([0-9a-f]+):[0-9a-f]+\]")
FILL = re.compile(
    r"system\.l2cache: Block addr (0x[0-9a-f]+|0) \(ns\) moving from  to "
    r".*valid: 1 \| set: (0x[0-9a-f]+|0) way: (0x[0-9a-f]+|0)$"
)


def observed(path):
    with gzip.open(path, "rt") as trace:
        return [line for line in trace if READ_RE.match(line) or VICTIM_RE.match(line)]


def audit(ordinary, detailed):
    baseline = stats(ordinary / "stats.txt")
    detail_stats = stats(detailed / "stats.txt")
    if any(detail_stats[key] != value for key, value in baseline.items()
           if key != "hostSeconds"):
        raise ValueError("Detailed run changed the ROI statistics.")
    baseline_trace = observed(ordinary / "trace.log.gz")
    detail_trace = detailed / "trace.log.gz"
    if observed(detail_trace) != baseline_trace:
        raise ValueError("Detailed run changed the read/victim event stream.")

    block_size, sets, ways, _ = load_geometry(ordinary / "config.ini")
    counts = Counter()
    pending_read = pending_victim = None
    first_clean_hit = None
    with gzip.open(detail_trace, "rt") as trace:
        for line in trace:
            if match := READ_RE.match(line):
                if pending_read:
                    raise ValueError("Missing independent read lookup record.")
                tick, addr, _, _, hit = match.groups()
                pending_read = (int(tick), int(addr, 0), hit == "1")
            elif match := ACCESS.match(line):
                tick, command, addr, outcome = match.groups()
                if pending_read:
                    expected = (int(tick), (int(addr, 16) // block_size) * block_size,
                                outcome == "hit")
                    if pending_read != expected:
                        raise ValueError(f"Tag lookup disagrees: {line}")
                    counts["read_tag_checks"] += 1
                    pending_read = None
                if command == "CleanEvict":
                    counts["clean_evict_lookups"] += 1
                    if outcome == "hit":
                        counts["clean_evict_tag_hits"] += 1
                        if first_clean_hit is None:
                            first_clean_hit = line.strip()
            elif match := VICTIM_RE.match(line):
                if pending_victim:
                    raise ValueError("Missing independent victim placement record.")
                set_id, way, score, ties = map(int, match.groups())
                if not (0 <= set_id < sets and 0 <= way < ways and 0 <= score <= 3
                        and 1 <= ties <= ways):
                    raise ValueError(f"Invalid selection record: {line}")
                pending_victim = set_id, way
            elif match := REPLACEMENT.match(line):
                valid, set_id, way = match.groups()
                if valid == "1":
                    selected = int(set_id, 0), int(way, 0)
                    if pending_victim != selected:
                        raise ValueError(f"Victim selection disagrees: {line}")
                    counts["full_set_victim_checks"] += 1
                    pending_victim = None
    if pending_read or pending_victim or sum(counts[key] for key in
            ("read_tag_checks", "full_set_victim_checks")) != len(baseline_trace):
        raise ValueError("Some read or victim records were not checked.")
    if not counts["read_tag_checks"] or counts["full_set_victim_checks"] != baseline[
            "system.l2cache.replacements"]:
        raise ValueError("Detailed trace does not cover the measured ROI.")
    return {"case": ordinary.name, **counts, "first_clean_evict_hit": first_clean_hit}


def audit_clean_touch(path, geometry):
    """Rebuild SRRIP state from a cold-cache, read-only trace prefix."""
    block_size, sets, ways, _ = load_geometry(geometry)
    resident = [[None] * ways for _ in range(sets)]
    shadow = [[[0] * ways for _ in range(sets)] for _ in range(2)]
    counts = Counter()
    first_difference = None
    with gzip.open(path, "rt") as trace:
        for line in trace:
            access = SHADOW_ACCESS.search(line)
            if access:
                command, address = access.groups()
                block = int(address, 16) // block_size
                set_id = block % sets
                if block in resident[set_id]:
                    way = resident[set_id].index(block)
                    shadow[0][set_id][way] = max(0, shadow[0][set_id][way] - 1)
                    if command != "CleanEvict":
                        shadow[1][set_id][way] = max(0, shadow[1][set_id][way] - 1)
                    else:
                        counts["clean_evict_tag_hits"] += 1

            victim = VICTIM_RE.match(line)
            if victim:
                set_id, way, highest, tied = map(int, victim.groups())
                if None in resident[set_id]:
                    raise ValueError(f"Victim logged for a non-full shadow set: {line}")
                counts["full_set_victim_samples"] += 1
                observed = (way, highest, tied)
                for index, label in enumerate(("with_clean_touch", "without_clean_touch")):
                    scores = shadow[index][set_id]
                    maximum = max(scores)
                    prediction = (scores.index(maximum), maximum, scores.count(maximum))
                    if prediction != observed:
                        counts[f"{label}_tuple_mismatches"] += 1
                        if index == 1 and first_difference is None:
                            first_difference = {
                                "event": line.strip(),
                                "ways_block_addresses": [
                                    hex(block * block_size) for block in resident[set_id]
                                ],
                                "rrpv_with_clean_touch": shadow[0][set_id].copy(),
                                "rrpv_without_clean_touch": scores.copy(),
                                "without_clean_touch_way": prediction[0],
                            }

            fill = FILL.search(line)
            if fill:
                address, set_id, way = (int(value, 0) for value in fill.groups())
                block = address // block_size
                if set_id != block % sets:
                    raise ValueError(f"Wrong observed set for fill: {line}")
                for scores_by_set in shadow:
                    scores = scores_by_set[set_id]
                    if resident[set_id][way] is not None:
                        delta = 3 - max(scores)
                        for candidate in range(ways):
                            scores[candidate] += delta
                    scores[way] = 2
                resident[set_id][way] = block
                counts["fills"] += 1

    if not counts["full_set_victim_samples"] or first_difference is None:
        raise ValueError("The log did not include the full-set/CleanEvict evidence.")
    fields = (
        "fills", "clean_evict_tag_hits", "full_set_victim_samples",
        "with_clean_touch_tuple_mismatches", "without_clean_touch_tuple_mismatches",
    )
    return {**{field: counts[field] for field in fields}, "first_difference": first_difference}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    case = "gapbs-pr-email-8"
    parser.add_argument("--ordinary", type=Path, default=ROUND / "runs" / case)
    parser.add_argument("--detailed", type=Path, default=ROUND / "diagnostics" / case)
    parser.add_argument("--out", type=Path, default=ROUND / "results/timing-audit.json")
    args = parser.parse_args()
    result = {"pagerank_email": audit(args.ordinary, args.detailed)}
    control = ROUND / "diagnostics/stable-4"
    result["stable_4"] = audit_clean_touch(control / "cache.log.gz", control / "config.ini")
    text = json.dumps(result, indent=2) + "\n"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text)
    print(text, end="")


if __name__ == "__main__":
    main()
