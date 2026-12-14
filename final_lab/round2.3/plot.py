"""Draw absolute L2 demand miss rates and SRRIP-normalized cycles."""

import csv
from math import ceil

from run import POLICIES, ROUND
from charts import Figure, MUTED, GRID
from experiment import CASE_LABELS

LABELS = ("2-bit SRRIP", "3→2", "2→1", "Fixed history", "Learned tie",
          "Oracle guide / ties", "Oracle guide / all ways")
COLORS = ("#617180", "#b38755", "#8c9e45", "#337696", "#16715f", "#a66b9e", "#dc7c40")
EXTRA_LABELS = {"gapbs-bfs-email": "BFS / Email", "gapbs-cc-email": "CC / Email",
                "gapbs-pr-college": "PR / CollegeMsg"}


def group_label(case):
    name, ways = case.rsplit("-", 1)
    label = CASE_LABELS.get(case, CASE_LABELS.get(f"{name}-8", EXTRA_LABELS.get(name, name)))
    return label.removesuffix(" 4-way").removesuffix(" 8-way"), f"{ways}-way"


def plot(data, cases, field, path):
    rate = field == "miss_rate"
    title = "L2 demand miss rate" if rate else "CPU cycles normalized to 2-bit SRRIP"
    subtitle = ("Absolute miss rates | oracle bars use fixed-reference lookahead in gem5"
                if rate else "Each workload's 2-bit SRRIP = 1 | oracle bars are trace-guided gem5 runs")
    factor = 100 if rate else 1
    maximum = max(float(row[field]) * factor for row in data.values())
    top = 113
    bottom = 510
    stride, bw = 108, 11
    left = 65
    right = left + stride * len(cases)
    figure = Figure(right + 30, 628, title, subtitle)
    limit = 100 if rate else ceil(maximum * 4) / 4
    ticks = [0, 25, 50, 75, 100] if rate else [i / 4 for i in range(ceil(limit * 4) + 1)]
    for value in ticks:
        y = bottom - (bottom - top) * value / limit
        figure.line(left, y, right, y, "#89949c" if not rate and value == 1 else GRID)
        label = f"{value:.0f}%" if rate else f"{value:g}"
        figure.text(left - 9, y + 4, label, anchor="end", size=12, color=MUTED)
    for i, case in enumerate(cases):
        center = left + stride * (i + 0.5)
        x = center - len(POLICIES) * (bw + 1) / 2
        for policy, color in zip(POLICIES, COLORS):
            height = (bottom - top) * float(data[case, policy][field]) * factor / limit
            figure.rect(x, bottom - height, bw, height, color)
            x += bw + 1
        label, ways = group_label(case)
        figure.text(center, bottom + 22, label, anchor="middle", size=11, weight=700)
        figure.text(center, bottom + 39, ways, anchor="middle", size=11, color=MUTED)
    figure.legend(left, bottom + 79, LABELS, COLORS, 146)
    figure.save(path)


def main():
    result = ROUND / "results"
    with (result / "comparison.csv").open() as source:
        data = {(r["case"], r["policy"]): r for r in csv.DictReader(source)}
    cases = tuple(dict.fromkeys(case for case, _ in data))
    plot(data, cases, "miss_rate", result / "miss_rate.svg")
    plot(data, cases, "cycle_ratio", result / "cycles.svg")


if __name__ == "__main__":
    main()
