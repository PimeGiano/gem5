"""Visualize both primary metrics against the original and wide baselines."""

import csv

from run import ROUND
from charts import Figure, MUTED
from experiment import CASE_LABELS


def main():
    folder = ROUND / "results"
    with (folder / "comparison.csv").open() as source:
        rows = {(r["case"], r["policy"]): r for r in csv.DictReader(source)}
    cases = list(dict.fromkeys(case for case, _ in rows))
    modes = ("srrip", "srrip-8bit")
    colors = ("#18796c", "#a95f40")
    top = 120
    bottom = top + 33 * len(cases)
    figure = Figure(1100, bottom + 82, "Learned RRIP tie breaking",
                    "Negative values indicate improvement | 2-way is a separate configuration")
    headings = ("CPU cycles (% change)", "L2 demand miss rate (percentage points)")
    for panel, (metric, heading) in enumerate(zip(("cycles", "miss_rate"), headings)):
        values = {}
        for case in cases:
            a = float(rows[case, "pair-rrip"][metric])
            for baseline in modes:
                b = float(rows[case, baseline][metric])
                values[case, baseline] = 100 * (a / b - 1 if metric == "cycles" else a - b)
        limit = max(0.05, max(map(abs, values.values())))
        left = 199 + 440 * panel
        center = left + 200
        width = 177
        figure.text(left, 98, heading, weight=700)
        for step in (-1, -0.5, 0, 0.5, 1):
            x = center + width * step
            figure.line(x, top - 10, x, bottom, "#536c7a" if step == 0 else "#dce4e8")
            figure.text(x, bottom + 17, f"{step * limit:+.2f}" if step else "0",
                        anchor="middle", size=12, color=MUTED)
        for index, case in enumerate(cases):
            y = top + 33 * index
            if panel == 0:
                workload, ways = case.rsplit("-", 1)
                label = CASE_LABELS.get(f"{workload}-8", workload)
                figure.text(left - 9, y + 13, f"{label} ({ways}w)", anchor="end", weight=700)
            for j, baseline in enumerate(modes):
                delta = width * values[case, baseline] / limit
                figure.rect(center + min(delta, 0), y + 10 * j, max(abs(delta), 1), 8, colors[j])
    figure.legend(199, bottom + 55, ("vs. 2-bit SRRIP", "vs. 8-bit SRRIP"), colors, 200)
    figure.save(folder / "comparison.svg")


if __name__ == "__main__":
    main()
