"""Run the second-report timing matrix."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import sys

ROUND = Path(__file__).resolve().parent
sys.path.insert(0, str(ROUND.parent))
from experiment import CASES, REPO, simulate, workload_inputs

POLICIES = ("srrip", "pure-eta", "prediction")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gem5", type=Path, default=REPO / "build/RISCV/gem5.opt")
    parser.add_argument("--out", type=Path, default=ROUND / "runs")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--policy", choices=POLICIES, action="append")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    cases = dict.fromkeys(args.case or CASES)
    inputs = workload_inputs(cases, args.out.resolve() / "inputs")
    policies = dict.fromkeys(args.policy or POLICIES)
    gem5 = args.gem5.resolve()
    out = args.out.resolve()
    # Launch the biggest runs early; microbenchmarks fill any free slots.
    ordered_cases = sorted(cases, key=lambda case: case != "npb-is-8")
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [
            pool.submit(simulate, case, gem5, inputs, out / policy, policy)
            for case in ordered_cases for policy in policies
        ]
        for future in as_completed(futures):
            future.result()


if __name__ == "__main__":
    main()
