"""Run the Round 3 timing matrix or its independent controls."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

ROUND = Path(__file__).resolve().parent
sys.path.insert(0, str(ROUND.parent))
from experiment import CASES as ORIGINAL, REPO, simulate, verify_console, workload_inputs

CASES = (*ORIGINAL, "gapbs-pr-college-8")
CONTROLS = ("mru", "srrip-rank-budget")
NEW = ("tie-mru", "tie-tag-mru", "adaptive-tie-mru")
ARCHIVE = ("srrip", "rescue", "rescue-early", "fixed-history", "pair-rrip", "oracle-tie")
POLICIES = (*ARCHIVE, *CONTROLS, *NEW)


def complete(path, case):
    try:
        verify_console(path / "console.log", case.rsplit("-", 1)[0])
        return all((path / name).stat().st_size > 0 for name in ("stats.txt", "trace.log.gz"))
    except (ValueError, FileNotFoundError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gem5", type=Path, default=REPO / "build/RISCV/gem5.opt")
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--policy", choices=(*NEW, *CONTROLS), action="append")
    parser.add_argument("--jobs", type=int, default=6)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    root = ROUND / "runs"
    cases = tuple(dict.fromkeys(args.case or CASES))
    policies = tuple(dict.fromkeys(args.policy or (*NEW, *CONTROLS)))
    inputs = workload_inputs(cases, root / "inputs")
    gem5 = args.gem5.resolve()

    def run(job):
        case, policy = job
        if not complete(root / policy / case, case):
            simulate(case, gem5, inputs, root / policy, policy)

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(run, ((c, p) for c in cases for p in policies)))


if __name__ == "__main__":
    main()
