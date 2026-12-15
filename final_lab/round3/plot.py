"""Draw absolute miss-rate and per-case normalized CPU-cycle bars."""

import csv
from math import ceil

from run import ROUND
from charts import Figure, GRID, MUTED
from experiment import CASE_LABELS

SERIES = (
    ("srrip", "2-bit SRRIP", "#596673"),
    ("srrip-rank-budget", "Equal-bit SRRIP", "#8797a5"),
    ("rescue-early", "2→1", "#839045"),
    ("fixed-history", "Fixed history", "#7e8b85"),
    ("pair-rrip", "Previous learner", "#735fa3"),
    ("mru", "Plain MRU", "#aa634d"),
    ("tie-mru", "Tie MRU / demand", "#177d72"),
    ("tie-tag-mru", "Tie MRU / tags", "#4078a3"),
    ("adaptive-tie-mru", "Adaptive tie MRU", "#cf8b32"),
    ("oracle-tie", "Oracle guide / ties", "#b57398"),
)


def label(case):
    _, ways = case.rsplit("-", 1)
    name = CASE_LABELS.get(case, "PR / CollegeMsg" if case == "gapbs-pr-college-8" else case)
    return name.removesuffix(f" {ways}-way"), f"{ways}-way"


def draw(cases, data, field, path):
    rate = field == "miss_rate"
    factor = 100 if rate else 1
    values = {key: float(row[field]) * factor for key, row in data.items()}
    title = "L2 demand miss rate" if rate else "CPU cycles normalized to 2-bit SRRIP"
    subtitle = ("Absolute rates | oracle bar is a trace-guided timing reference" if rate else
                "Each workload's 2-bit SRRIP = 1 | oracle bar is a trace-guided timing reference")
    left, top, bottom = 66, 111, 503
    stride, bar = 117, 10
    right = left + len(cases) * stride
    figure = Figure(max(920, right + 30), 647, title, subtitle)
    limit = 100 if rate else ceil(max(values.values()) * 4) / 4
    ticks = [0, 25, 50, 75, 100] if rate else [i / 4 for i in range(ceil(4 * limit) + 1)]
    for tick in ticks:
        y = bottom - (bottom - top) * tick / limit
        figure.line(left, y, right, y, "#84949f" if not rate and tick == 1 else GRID)
        figure.text(left - 10, y + 4, f"{tick:g}%" if rate else f"{tick:g}",
                    size=12, color=MUTED, anchor="end")
    for i, case in enumerate(cases):
        center = left + stride * (i + 0.5)
        x = center - len(SERIES) * (bar + 1) / 2
        for policy, _, color in SERIES:
            height = (bottom - top) * values[case, policy] / limit
            figure.rect(x, bottom - height, bar, height, color)
            x += bar + 1
        name, ways = label(case)
        figure.text(center, bottom + 22, name, size=11, anchor="middle", weight=700)
        figure.text(center, bottom + 38, ways, size=11, anchor="middle", color=MUTED)
    for row, entries in enumerate((SERIES[:5], SERIES[5:])):
        figure.legend(left, bottom + 76 + row * 25, [x[1] for x in entries],
                      [x[2] for x in entries], 159)
    figure.save(path)


def main():
    root = ROUND / "results"
    with (root / "comparison.csv").open() as source:
        data = {(r["case"], r["policy"]): r for r in csv.DictReader(source)}
    cases = tuple(dict.fromkeys(case for case, _ in data))
    draw(cases, data, "miss_rate", root / "miss_rate.svg")
    draw(cases, data, "cycle_ratio", root / "cycles.svg")


if __name__ == "__main__":
    main()
