"""Independently verify the stable-4 forecast snapshots and count hot misses."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from analyze import BASELINE, ONLINE, PREDICTION, READ_RE, ROUND, decision_record
from microbench import GROUPS, PATTERNS, ROUNDS


def audit_trace(path, policy):
    pattern = PATTERNS["stable"].split()
    snapshots = {}
    previous = {}
    total_reads = 0
    misses = Counter()
    interval = 0
    checked = 0
    with gzip.open(path, "rt") as trace:
        for line in trace:
            if read := READ_RE.match(line):
                _, raw_address, pc, has_pc, hit = read.groups()
                if has_pc != "1" or pc != "0x1000c":
                    raise ValueError("The stable trace must come from one known PC.")
                symbol = pattern[(total_reads // GROUPS) % len(pattern)]
                misses[symbol] += hit == "0"
                total_reads += 1
                if policy == PREDICTION:
                    address = int(raw_address, 0)
                    key = address // 64 % 4096
                    if key in previous and previous[key][0] == address:
                        duration = min(65535, total_reads - previous[key][1])
                        interval = (3 * interval + duration + 2) // 4 if interval else duration
                    snapshots[address] = total_reads + interval if interval else 0
                    previous[key] = (address, total_reads)
            elif policy == PREDICTION and ONLINE.match(line):
                decision = decision_record(line)
                if (
                    not decision.known or decision.ordinal != total_reads
                    or decision.baseline_eta != snapshots[decision.baseline_block]
                    or decision.chosen_eta != snapshots[decision.chosen_block]
                ):
                    raise ValueError(f"Unexpected forecast snapshot: {decision}")
                checked += 2
    if total_reads != len(pattern) * GROUPS * ROUNDS or (policy == PREDICTION and not checked):
        raise ValueError(f"Incomplete stable trace: {path}")
    return {
        "reads": total_reads, "hot_tag_misses": sum(misses[symbol] for symbol in "ABCD"),
        "cold_tag_misses": sum(misses[symbol] for symbol in "EFGHIJKL"),
        "eta_snapshots_verified": checked,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=ROUND / "runs")
    parser.add_argument("--out", type=Path, default=ROUND / "results/stable-4-audit.json")
    args = parser.parse_args()
    result = {
        "stable4": {
            mode: audit_trace(args.runs / mode / "stable-4" / "trace.log.gz", mode)
            for mode in (BASELINE, PREDICTION)
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
