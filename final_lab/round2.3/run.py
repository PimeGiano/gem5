"""Run the original workload matrix and screen new public configurations."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from pathlib import Path
import re
import sys

ROUND = Path(__file__).resolve().parent
sys.path.insert(0, str(ROUND.parent))
from experiment import CASES, REPO, simulate, verify_console, workload_inputs

EXTRA = ("gapbs-bfs-email-8", "gapbs-cc-email-8", "gapbs-bfs-email-4",
         "gapbs-pr-gnutella-4", "gapbs-bfs-gnutella-4", "gapbs-cc-gnutella-4", "npb-is-4",
         "gapbs-pr-college-4", "gapbs-pr-college-8")
METHODS = ("rescue", "rescue-early", "fixed-history", "pair-rrip")
ORACLES = ("oracle-tie", "oracle-all")
POLICIES = ("srrip", *METHODS, *ORACLES)
SEARCH = ("srrip", "fixed-history", "pair-rrip")
DEMAND = re.compile(r"system\.l2cache: FinalLabDemand key=(0x[0-9a-f]+|0)$")


def complete(path, case):
    try:
        verify_console(path / "console.log", case.rsplit("-", 1)[0])
        return (path / "trace.log.gz").stat().st_size > 0 and (path / "stats.txt").stat().st_size > 0
    except (FileNotFoundError, ValueError):
        return False


def archive(case, policy):
    if policy in METHODS:
        for folder in ("round2.2", "round2.1"):
            path = ROUND.parent / folder / "runs" / policy / case
            if complete(path, case):
                return path
    return None


def demand_keys(path):
    with gzip.open(path, "rt") as source:
        for line in source:
            if match := DEMAND.search(line):
                yield int(match[1], 0)


def build_reference(root, case):
    reference = root / "reference" / f"{case}.hex"
    reference.parent.mkdir(parents=True, exist_ok=True)
    with reference.open("w") as destination:
        count = 0
        for key in demand_keys(root / "srrip" / case / "trace.log.gz"):
            destination.write(f"{key:x}\n")
            count += 1
    if not count:
        raise ValueError(f"Empty demand reference for {case}")
    return reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gem5", type=Path, default=REPO / "build/RISCV/gem5.opt")
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--case", choices=(*CASES, *EXTRA), action="append")
    parser.add_argument("--search", action="store_true", help="Screen extra cases using existing binary")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    root = ROUND / ("search" if args.search else "runs")
    cases = tuple(dict.fromkeys(args.case or (EXTRA if args.search else CASES)))
    inputs = workload_inputs(cases, root / "inputs")
    gem5 = args.gem5.resolve()

    def run(case, policy, reference=None):
        if not complete(root / policy / case, case):
            simulate(case, gem5, inputs, root / policy, policy, oracle_input=reference)

    def run_case(case):
        if args.search:
            for policy in SEARCH:
                run(case, policy)
            return
        run(case, "srrip")
        reference = build_reference(root, case)
        for policy in ORACLES:
            run(case, policy, reference)
        for policy in METHODS:
            pilot = ROUND / "search" / policy / case
            if not archive(case, policy) and not complete(pilot, case):
                run(case, policy)

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(run_case, cases))


if __name__ == "__main__":
    main()
