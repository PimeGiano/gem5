"""Read the common gem5 trace records and exported statistics."""

import csv
import re

READ_RE = re.compile(
    r"^\s*(\d+): system\.l2cache: FinalLabRead block=(0x[0-9a-f]+|0)"
    r" pc=(0x[0-9a-f]+|0) has_pc=([01]) tag_hit=([01])$"
)
VICTIM_RE = re.compile(
    r"^\s*\d+: system\.l2cache\.replacement_policy: FinalLabVictim "
    r"set=(\d+) way=(\d+) rrpv=(\d+) ties=(\d+)$"
)


def stats(path):
    requested = {
        "simInsts", "simTicks", "hostSeconds", "system.cpu.numCycles",
        "system.l2cache.demandMisses::total", "system.l2cache.demandAccesses::total",
        "system.l2cache.replacements",
    }
    found = {}
    text = path.read_text()
    roi = "Begin Simulation Statistics : FinalLabROI"
    if roi in text:
        text = text.split(roi, 1)[1].split("End Simulation Statistics", 1)[0]
    for line in text.splitlines():
        columns = line.split()
        if len(columns) >= 2 and columns[0] in requested:
            found[columns[0]] = float(columns[1]) if columns[0] == "hostSeconds" else int(columns[1])
    if found.keys() != requested:
        raise ValueError(f"Missing statistics in {path}: {requested - found.keys()}")
    return found


def write_csv(path, rows):
    with path.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
