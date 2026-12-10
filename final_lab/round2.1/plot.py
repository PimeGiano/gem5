"""Plot the one-bit strategies against equal-budget 3-bit SRRIP-FP."""

import csv

from run import ROUND
from experiment import CASE_LABELS
from charts import Figure, MUTED


def main():
    result = ROUND / "results"
    with (result / "performance.csv").open() as source:
        rows = {(r["case"], r["policy"]): r for r in csv.DictReader(source)}
    cases = list(dict.fromkeys(case for case, _ in rows))
    labels = {"rescue": "3 -> 2 hit", "rescue-early": "2 -> 1 hit"}
    colors = {"rescue": "#18796c", "rescue-early": "#9b4c7d"}
    active = [policy for policy in labels if any((case, policy) in rows for case in cases)]
    top = 120
    bottom = top + 35 * len(cases)
    figure = Figure(1120, bottom + 87, "One-bit tie breakers vs. 3-bit SRRIP-FP",
                    "Equal state budget | zero means equal to 3-bit SRRIP-FP | lower is better")
    metrics = (("cycles_vs_3bit_pct", "CPU cycles (%)"),
               ("miss_rate_vs_3bit_pp", "L2 demand miss rate (percentage points)"))
    for panel, (field, title) in enumerate(metrics):
        left = 166 + 475 * panel
        center = left + 207
        width = 182
        values = [float(rows[case, policy][field]) for case in cases for policy in active
                  if (case, policy) in rows]
        limit = max(0.05, max(map(abs, values), default=0))
        figure.text(left, 98, title, weight=700)
        for tick in (-1, -0.5, 0, 0.5, 1):
            x = center + width * tick
            figure.line(x, top - 10, x, bottom, "#536c7a" if tick == 0 else "#dce4e8")
            figure.text(x, bottom + 20, f"{limit * tick:+.2f}" if tick else "0",
                        anchor="middle", size=12, color=MUTED)
        for i, case in enumerate(cases):
            y = top + 35 * i
            if panel == 0:
                figure.text(left - 12, y + 13, CASE_LABELS[case], anchor="end", weight=700)
            for j, policy in enumerate(active):
                if (case, policy) not in rows:
                    continue
                value = float(rows[case, policy][field])
                x = center + width * value / limit
                figure.rect(min(x, center), y + j * 11, max(1, abs(x - center)), 8,
                            colors[policy])
    figure.legend(165, bottom + 63, [labels[p] for p in active], [colors[p] for p in active], 175)
    figure.save(result / "comparison.svg")


if __name__ == "__main__":
    main()
