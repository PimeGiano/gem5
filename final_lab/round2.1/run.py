"""Run the one-bit RRIP experiments and the equal-budget SRRIP baseline."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import sys

ROUND = Path(__file__).resolve().parent
sys.path.insert(0, str(ROUND.parent))
from experiment import CASES, REPO, simulate, workload_inputs

POLICIES = ("srrip", "srrip-3bit", "rescue", "rescue-early")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gem5", type=Path, default=REPO / "build/RISCV/gem5.opt")
    parser.add_argument("--out", type=Path, default=ROUND / "runs")
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--policy", choices=POLICIES, action="append")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    out = args.out.resolve()
    cases = dict.fromkeys(args.case or CASES)
    policies = dict.fromkeys(args.policy or POLICIES[:3])
    inputs = workload_inputs(cases, out / "inputs")
    gem5 = args.gem5.resolve()
    # Start the larger programs while the short controls are being queued.
    ordered_cases = sorted(cases, key=lambda case: case.startswith(("stable-", "mixed-")))
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        jobs = [pool.submit(simulate, case, gem5, inputs, out / policy, policy)
                for case in ordered_cases for policy in policies]
        for job in as_completed(jobs):
            job.result()


if __name__ == "__main__":
    main()
