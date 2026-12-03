"""Generate experiment inputs and capture L2 traces using the built gem5."""

import argparse
import concurrent.futures
import subprocess
import time
from pathlib import Path

from microbench import make_benchmarks

LAB = Path(__file__).resolve().parent
REPO = LAB.parent
CASES = ("stable-4", "stable-8", "mixed-4", "mixed-8", "npb-is-8")


def simulate(case, gem5, inputs, root):
    workload, ways = case.rsplit("-", 1)
    out = root / case
    out.mkdir(parents=True, exist_ok=True)
    binary = inputs[workload]
    command = [
        str(gem5), f"--outdir={out}", "--remote-gdb-port=0",
        "--debug-flags=CacheRepl", "--debug-activate=system.l2cache",
        "--debug-file=trace.log.gz", str(LAB / "system.py"),
        "--ways", ways, str(binary),
    ]
    start = time.monotonic()
    with (out / "console.log").open("w") as log:
        subprocess.run(command, cwd=REPO, stdout=log, stderr=subprocess.STDOUT, check=True)
    print(f"{case}: {time.monotonic() - start:.1f}s ({out})", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gem5", type=Path, default=REPO / "build/RISCV/gem5.opt")
    parser.add_argument("--out", type=Path, default=LAB / "runs")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--case", choices=CASES, action="append")
    args = parser.parse_args()
    inputs = make_benchmarks(LAB / "inputs")
    inputs["npb-is"] = REPO / "lab2/bench/npb_is_s"
    cases = args.case or CASES
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [
            pool.submit(simulate, case, args.gem5.resolve(), inputs, args.out.resolve())
            for case in dict.fromkeys(cases)
        ]
        for future in concurrent.futures.as_completed(futures):
            future.result()


if __name__ == "__main__":
    main()
