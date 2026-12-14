"""Shared workload definitions and gem5 launcher for the course project."""

from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import time

from microbench import make_benchmarks

LAB = Path(__file__).resolve().parent
REPO = LAB.parent
ASSETS = LAB / "workloads/assets"
CONTROL_CASES = ("stable-4", "stable-8", "mixed-4", "mixed-8", "npb-is-8")
REAL_CASES = (
    "npb-is-8", "stream-8", "embench-ud-8", "gapbs-pr-email-8",
    "gapbs-pr-gnutella-8", "gapbs-bfs-gnutella-8", "gapbs-cc-gnutella-8",
    "zstd-source-8",
)
CASES = tuple(dict.fromkeys((*CONTROL_CASES, *REAL_CASES)))
CASE_LABELS = {
    "stable-4": "Stable 4-way", "stable-8": "Stable 8-way",
    "mixed-4": "Mixed 4-way", "mixed-8": "Mixed 8-way",
    "npb-is-8": "NPB IS", "stream-8": "STREAM", "embench-ud-8": "Embench UD",
    "gapbs-pr-email-8": "PR / Email", "gapbs-pr-gnutella-8": "PR / Gnutella",
    "gapbs-bfs-gnutella-8": "BFS / Gnutella", "gapbs-cc-gnutella-8": "CC / Gnutella",
    "zstd-source-8": "Zstandard",
}



@dataclass(frozen=True)
class Workload:
    binary: Path
    arguments: tuple[str, ...] = ()
    roi: bool = False


def workload_inputs(cases, input_dir):
    names = {case.rsplit("-", 1)[0] for case in cases}
    inputs = {}
    if names & {"stable", "mixed"}:
        inputs.update({key: Workload(path) for key, path in make_benchmarks(input_dir).items()})
    for name, filename in (
        ("npb-is", "npb_is_s"), ("stream", "stream_s"), ("embench-ud", "em_ud_x16")
    ):
        inputs[name] = Workload(REPO / "lab2/bench" / filename)
    for name, program, dataset, options in (
        ("gapbs-pr-email", "pr", "email-eu-core", ("-i", "40")),
        ("gapbs-pr-gnutella", "pr", "gnutella08", ("-i", "40")),
        ("gapbs-pr-college", "pr", "college-msg", ("-i", "40")),
        ("gapbs-bfs-email", "bfs", "email-eu-core", ("-r", "0")),
        ("gapbs-cc-email", "cc", "email-eu-core", ()),
        ("gapbs-bfs-gnutella", "bfs", "gnutella08", ("-r", "0")),
        ("gapbs-cc-gnutella", "cc", "gnutella08", ()),
    ):
        inputs[name] = Workload(
            ASSETS / f"gapbs-{program}",
            ("-f", str(ASSETS / f"{dataset}.el"), "-n", "1", "-v", *options),
            roi=True,
        )
    inputs["zstd-source"] = Workload(
        ASSETS / "zstd-roi",
        (str(REPO / "src/arch/riscv/isa/decoder.isa"),),
        roi=True,
    )
    return {name: inputs[name] for name in names}


def verify_console(path, workload):
    text = path.read_text()
    if "exiting with last active thread context" not in text:
        raise ValueError(f"Run did not complete normally: {path}")
    if workload == "npb-is":
        expected = r"Verification\s*=\s*SUCCESSFUL"
    elif workload == "stream":
        expected = r"Solution Validates"
    elif workload.startswith(("gapbs-", "zstd-")):
        expected = r"Verification\s*:\s*PASS"
    else:
        return
    if not re.search(expected, text):
        raise ValueError(f"Workload self-check failed: {path}")
    if workload.startswith(("gapbs-", "zstd-")) and not (
        text.count("FinalLab ROI begin") == text.count("FinalLab ROI end") == 1
    ):
        raise ValueError(f"Expected a single measured work item: {path}")


def simulate(case, gem5, inputs, root, policy="srrip", debug_flags="CacheRepl",
             oracle_input=None):
    name, ways = case.rsplit("-", 1)
    out = root / case
    out.mkdir(parents=True, exist_ok=True)
    workload = inputs[name]
    command = [
        str(gem5), f"--outdir={out}", "--remote-gdb-port=0",
        f"--debug-flags={debug_flags}", "--debug-activate=system.l2cache",
        "--debug-file=trace.log.gz", str(LAB / "system.py"),
        "--ways", ways, "--policy", policy,
    ]
    if workload.roi:
        command.append("--roi")
    if oracle_input is not None:
        command.extend(("--oracle-input", str(oracle_input)))
    command.extend((str(workload.binary), *workload.arguments))
    console = out / "console.log"
    start = time.monotonic()
    with console.open("w") as log:
        subprocess.run(command, cwd=REPO, stdout=log, stderr=subprocess.STDOUT, check=True)
    verify_console(console, name)
    print(f"{case}/{policy}: {time.monotonic() - start:.1f}s ({out})", flush=True)
