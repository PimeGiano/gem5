"""Run the RRIP history experiment on the original and pressure-test caches."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import sys

ROUND = Path(__file__).resolve().parent
sys.path.insert(0, str(ROUND.parent))
from experiment import REPO, REAL_CASES, simulate, workload_inputs

PRESSURE = ("gapbs-pr-email-2", "gapbs-pr-gnutella-2", "gapbs-bfs-gnutella-2",
            "gapbs-cc-gnutella-2", "zstd-source-2")
CASES = (*REAL_CASES, *PRESSURE)
BITS = {"srrip": 2, "srrip-3bit": 3, "srrip-4bit": 4, "srrip-8bit": 8}
HISTORY = {"rescue-early": 2, "fixed-history": 1, "pair-rrip": 0}
POLICIES = (*BITS, *HISTORY)


def archived(case, policy):
    candidate = ROUND.parent / "round2.1/runs" / policy / case
    if candidate.is_dir():
        return candidate
    if policy == "srrip":
        candidate = ROUND.parent / "round2/runs/srrip" / case
        if candidate.is_dir():
            return candidate
        candidate = ROUND.parent / "round1/runs" / case
        if candidate.is_dir():
            return candidate
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gem5", type=Path, default=REPO / "build/RISCV/gem5.opt")
    parser.add_argument("--out", type=Path, default=ROUND / "runs")
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--policy", choices=POLICIES, action="append")
    parser.add_argument("--jobs", type=int, default=5)
    parser.add_argument("--reuse-archive", action="store_true")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    out = args.out.resolve()
    cases = dict.fromkeys(args.case or CASES)
    policies = dict.fromkeys(args.policy or POLICIES)
    inputs = workload_inputs(cases, out / "inputs")
    gem5 = args.gem5.resolve()
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        jobs = [pool.submit(simulate, case, gem5, inputs, out / policy, policy)
                for case in cases for policy in policies
                if not (args.reuse_archive and archived(case, policy))]
        for job in as_completed(jobs):
            job.result()


if __name__ == "__main__":
    main()
