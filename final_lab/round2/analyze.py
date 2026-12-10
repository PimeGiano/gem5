"""Join online tie decisions to later accesses from the same gem5 run."""

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import configparser
import gzip
import json
from pathlib import Path
import re
import sys
from typing import NamedTuple

ROUND = Path(__file__).resolve().parent
sys.path.insert(0, str(ROUND.parent))
from trace_io import READ_RE, VICTIM_RE, stats, write_csv
from experiment import CASES, verify_console

BASELINE, PREDICTION = "srrip", "prediction"
PURE = "pure-eta"
MODES = (BASELINE, PURE, PREDICTION)
PURE_EVENT = re.compile(
    r"^\s*\d+: system\.l2cache\.replacement_policy: FinalLabPure "
    r"set=(\d+) ways=(\d+) usable=(\d+) lru=(\d+) way=(\d+)$"
)
ONLINE = re.compile(
    r"^\s*(\d+): system\.l2cache\.replacement_policy: FinalLabOnline "
    r"ordinal=(\d+) set=(\d+) ties=(\d+) usable=(\d+) "
    r"baseline_way=(\d+) chosen_way=(\d+) baseline=(0x[0-9a-f]+|0) "
    r"chosen=(0x[0-9a-f]+|0) baseline_eta=(\d+) chosen_eta=(\d+) known=([01])$"
)


class Decision(NamedTuple):
    tick: int
    ordinal: int
    set_id: int
    ties: int
    usable: int
    baseline_way: int
    chosen_way: int
    baseline_block: int
    chosen_block: int
    baseline_eta: int
    chosen_eta: int
    known: int


def decision_record(line):
    match = ONLINE.match(line)
    if match is None:
        raise ValueError(f"Malformed online decision: {line.strip()}")
    return Decision(*(int(value, 0) for value in match.groups()))


def next_use(positions, block, ordinal):
    accesses = positions.get(block, ())
    index = bisect_right(accesses, ordinal)
    return accesses[index] if index < len(accesses) else None


def rank_change(decision, positions, start_ordinal):
    trace_ordinal = decision.ordinal - start_ordinal
    baseline = next_use(positions, decision.baseline_block, trace_ordinal)
    chosen = next_use(positions, decision.chosen_block, trace_ordinal)
    if baseline is None and chosen is None:
        label = "neither_seen_again"
    elif chosen is None or (baseline is not None and chosen > baseline):
        label = "later_in_trace"
    else:
        label = "earlier_in_trace"
    return label, baseline, chosen


def collect_trace(path, ways, mode, roi):
    positions = defaultdict(list)
    reads = 0
    tag_misses = 0
    ties = Counter()
    decisions = []
    pending = None
    start_ordinal = None if roi else 0
    pure = Counter()
    with gzip.open(path, "rt") as trace:
        for line in trace:
            match = READ_RE.match(line)
            if match:
                _, block, _, _, hit = match.groups()
                reads += 1
                positions[int(block, 0)].append(reads)
                tag_misses += hit == "0"
            elif (match := VICTIM_RE.match(line)):
                set_id, way, _, tied = map(int, match.groups())
                if mode == PURE or not 1 <= tied <= ways or pending is not None:
                    raise ValueError(f"Inconsistent victim annotation in {path}")
                ties[tied] += 1
                if mode != BASELINE and tied > 1:
                    pending = (set_id, way, tied)
            elif match := PURE_EVENT.match(line):
                _, candidates, usable, lru, chosen = map(int, match.groups())
                if (mode != PURE or candidates != ways or not 0 <= usable <= ways
                        or not 0 <= lru < ways or not 0 <= chosen < ways
                        or (usable < 2 and lru != chosen)):
                    raise ValueError(f"Invalid pure ETA decision in {path}: {line}")
                pure["full_set"] += 1
                if usable >= 2:
                    pure["eligible"] += 1
                    pure["changed"] += lru != chosen
            elif "FinalLabOnline" in line:
                decision = decision_record(line)
                if start_ordinal is None:
                    start_ordinal = decision.ordinal - reads
                if (
                    pending != (decision.set_id, decision.baseline_way, decision.ties)
                    or start_ordinal < 0 or decision.ordinal - start_ordinal != reads
                    or not 0 <= decision.chosen_way < ways
                    or not 0 <= decision.usable <= decision.ties
                ):
                    raise ValueError(f"Unmatched online annotation in {path}: {line}")
                pending = None
                decisions.append(decision)
    if not reads or pending is not None:
        raise ValueError(f"Incomplete trace {path}")
    return positions, reads, tag_misses, ties, decisions, start_ordinal, pure


def summarize_decisions(decisions, positions, start_ordinal):
    metrics = Counter()
    examples = {}
    for decision in decisions:
        if decision.baseline_eta <= decision.ordinal:
            key = "baseline_expired" if decision.baseline_eta else "baseline_unknown"
            metrics[key] += 1
        elif decision.usable < 2:
            metrics["no_usable_alternative"] += 1
        else:
            metrics["eligible"] += 1

        if decision.baseline_way == decision.chosen_way:
            continue
        metrics["changed"] += 1
        if not (
            decision.usable >= 2
            and decision.chosen_eta > decision.baseline_eta > decision.ordinal
        ):
            raise ValueError(f"Unexpected predictor override: {decision}")
        if not decision.known:
            metrics["unknown_address"] += 1
            continue
        label, baseline, chosen = rank_change(decision, positions, start_ordinal)
        metrics[label] += 1
        if baseline is not None and chosen is not None:
            metrics["both_seen_again"] += 1
            metrics[f"both_seen_{label}"] += 1
        if label not in examples and baseline is not None and chosen is not None:
            examples[label] = {
                **decision._asdict(),
                "trace_ordinal": decision.ordinal - start_ordinal,
                "baseline_next": baseline,
                "chosen_next": chosen,
            }
    return metrics, examples


def analyze_run(path, case, mode):
    verify_console(path / "console.log", case.rsplit("-", 1)[0])

    config = configparser.ConfigParser(interpolation=None)
    config.read(path / "config.ini")
    ways = config.getint("system.l2cache", "assoc")
    policy = config["system.l2cache.replacement_policy"]
    expected_type = "BRRIPRP" if mode == BASELINE else "ReuseTieRRIPRP"
    if (
        policy["type"] != expected_type or ways != int(case.rsplit("-", 1)[1])
        or policy.getint("btp") != 100 or policy.getint("num_bits") != 2
        or policy.getboolean("hit_priority")
        or config["system.l2cache"]["prefetcher"] != "Null"
        or (mode != BASELINE and policy.getboolean("use_recency"))
        or policy.getboolean("pure_eta", fallback=False) != (mode == PURE)
    ):
        raise ValueError(f"Wrong experiment configuration: {path}")
    roi = config.getboolean("system", "exit_on_work_items")
    positions, reads, tag_misses, ties, decisions, start_ordinal, pure = collect_trace(
        path / "trace.log.gz", ways, mode, roi
    )
    counters, examples = summarize_decisions(decisions, positions, start_ordinal)
    sim = stats(path / "stats.txt")
    total_ties = sum(ties.values()) - ties[1]
    victims = pure["full_set"] if mode == PURE else sum(ties.values())
    if mode == PURE:
        counters = pure
    if (
        victims != sim["system.l2cache.replacements"]
        or (mode == PREDICTION and len(decisions) != total_ties)
        or counters["changed"] > counters["eligible"]
    ):
        raise ValueError(f"Inconsistent choice counts: {path}")
    instructions = sim["simInsts"]
    cycles = sim["system.cpu.numCycles"]
    misses = sim["system.l2cache.demandMisses::total"]
    accesses = sim["system.l2cache.demandAccesses::total"]
    if not 0 <= misses <= accesses:
        raise ValueError(f"Inconsistent demand counters: {path}")
    return {
        "case": case, "policy": mode, "measurement": "roi" if roi else "whole-program",
        "read_ordinal_at_roi_begin": start_ordinal if roi else None,
        "instructions": instructions, "cycles": cycles,
        "l2_demand_misses": misses, "l2_demand_accesses": accesses,
        "l2_demand_miss_rate": misses / accesses if accesses else None,
        "l2_data_reads": reads, "data_tag_misses": tag_misses,
        "tie_count": None if mode == PURE else total_ties, "victims": victims,
        "tie_breaking": dict(counters), "histogram": dict(ties),
        "examples": examples, "host_seconds": sim["hostSeconds"],
        "history_entries": policy.getint("history_entries", fallback=0) if mode in (PREDICTION, PURE) else 0,
        "prediction_entries": policy.getint("prediction_entries", fallback=0) if mode in (PREDICTION, PURE) else 0,
    }


def compare(results):
    fields = ("case", "policy", "measurement", "instructions", "cycles",
              "l2_demand_misses", "l2_demand_accesses", "l2_demand_miss_rate",
              "l2_data_reads", "data_tag_misses")
    reference = {row["case"]: row for row in results if row["policy"] == BASELINE}
    performance, decisions = [], []
    for row in results:
        baseline = reference.get(row["case"])
        if (baseline and (row["measurement"] == "roi" or row["case"].startswith(("stable-", "mixed-")))
                and row["instructions"] != baseline["instructions"]):
            raise ValueError(f'Different retired instruction counts for {row["case"]}')
        performance.append({
            **{field: row[field] for field in fields},
            "instruction_change": row["instructions"] - baseline["instructions"] if baseline else None,
            "cycle_change_pct": 100 * (row["cycles"] / baseline["cycles"] - 1) if baseline else None,
            "miss_rate_change_pp": (
                100 * (row["l2_demand_miss_rate"] - baseline["l2_demand_miss_rate"])
                if baseline and row["l2_demand_miss_rate"] is not None
                and baseline["l2_demand_miss_rate"] is not None else None
            ),
            "demand_miss_change": row["l2_demand_misses"] - baseline["l2_demand_misses"] if baseline else None,
        })
        if row["policy"] != BASELINE:
            details = Counter(row["tie_breaking"])
            decisions.append({
                "case": row["case"], "policy": row["policy"],
                "full_set_victims": row["victims"], "ties": row["tie_count"],
                "opportunities": row["victims"] if row["policy"] == PURE else row["tie_count"],
                **{key: (None if row["policy"] == PURE and key not in ("eligible", "changed")
                         else details[key]) for key in (
                    "eligible", "changed", "baseline_unknown", "baseline_expired",
                    "no_usable_alternative", "later_in_trace", "earlier_in_trace",
                    "neither_seen_again", "unknown_address", "both_seen_again",
                    "both_seen_later_in_trace", "both_seen_earlier_in_trace",
                )},
            })
    return performance, decisions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=ROUND / "runs")
    parser.add_argument("--out", type=Path, default=ROUND / "results")
    parser.add_argument("--case", action="append", choices=CASES)
    parser.add_argument("--baseline-runs", type=Path, default=ROUND.parent / "round1/runs",
                        help="Reuse matching round-one SRRIP runs")
    args = parser.parse_args()
    results = []
    cases = tuple(dict.fromkeys(args.case or CASES))
    for case in cases:
        if not any((args.runs / mode / case).is_dir() for mode in MODES):
            if args.case:
                parser.error(f"No simulation runs for {case}")
            continue
        for mode in MODES:
            path = args.runs / mode / case
            if not path.is_dir() and mode == BASELINE and args.baseline_runs:
                path = args.baseline_runs / case
            if path.is_dir():
                results.append(analyze_run(path, case, mode))
    if not results:
        parser.error(f"No completed cases under {args.runs}")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "analysis.json").write_text(json.dumps(results, indent=2) + "\n")
    performance, decisions = compare(results)
    write_csv(args.out / "performance.csv", performance)
    if decisions:
        write_csv(args.out / "decisions.csv", decisions)
    for row in performance:
        rate = row["l2_demand_miss_rate"]
        rate_text = f"{rate:.3%}" if rate is not None else "n/a"
        print(f'{row["case"]}/{row["policy"]}: cycles={row["cycles"]:,}, '
              f'L2 demand miss rate={rate_text}')


if __name__ == "__main__":
    main()
