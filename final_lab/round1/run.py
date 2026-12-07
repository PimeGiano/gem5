"""Capture SRRIP traces for the round-one oracle screening."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import sys

ROUND = Path(__file__).resolve().parent
sys.path.insert(0, str(ROUND.parent))
from experiment import CASES, REPO, simulate, workload_inputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gem5", type=Path, default=REPO / "build/RISCV/gem5.opt")
    parser.add_argument("--out", type=Path, default=ROUND / "runs")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--detailed", action="store_true", help="Include cache access details")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    cases = tuple(dict.fromkeys(args.case or CASES))
    inputs = workload_inputs(cases, ROUND / "inputs")
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [
            pool.submit(simulate, case, args.gem5.resolve(), inputs, args.out.resolve(),
                        debug_flags="Cache,CacheRepl" if args.detailed else "CacheRepl")
            for case in cases
        ]
        for future in as_completed(futures):
            future.result()


if __name__ == "__main__":
    main()
