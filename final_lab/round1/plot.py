"""Draw three SVG figures from the experiment results using the Python stdlib."""

import argparse
import json
from pathlib import Path

from replay import ROUND, POLICIES
from charts import Figure, MUTED
from experiment import CASES, CASE_LABELS

POLICY_COLORS = ("#34516d", "#82a0b9", "#14796e", "#cc673d")
TIE_COLORS = ("#33495e", "#527391", "#468c9d", "#25a29b", "#559f63",
              "#93ad59", "#d6ad50", "#dd774b")


def plot_ties(cases, out):
    end = 110 + len(cases) * 41
    f = Figure(940, end + 91, "How many ways tie for eviction?",
               "Instrumented gem5 | full-set selections | highest pre-aging RRPV")
    left, width, first = 170, 650, 110
    for percent in (0, 25, 50, 75, 100):
        x = left + width * percent / 100
        f.line(x, 92, x, end - 10)
        f.text(x, end + 11, f"{percent}%", color=MUTED, anchor="middle")
    for index, case in enumerate(cases):
        y = first + index * 41
        total = sum(case["live_ties"].values())
        f.text(left - 12, y + 15, CASE_LABELS[case["case"]], anchor="end", weight=700)
        x = left
        for candidates, count in case["live_ties"].items():
            bar_width = width * count / total
            f.rect(x, y, bar_width, 21, TIE_COLORS[int(candidates) - 1])
            x += bar_width
        f.text(left + width + 9, y + 15, f'{case["live_tie_fraction"]:.1%}' if total else "no replacements", size=13)
    f.text(830, 95, "2+ ways", size=12, color=MUTED)
    f.text(30, end + 57, "Ways tied", size=13, weight=700)
    f.legend(170, end + 57, range(1, 9), TIE_COLORS, 77)
    f.save(out / "01-gem5-ties.svg")


def plot_rates(cases, out):
    width = max(780, 146 * len(cases))
    f = Figure(120 + width, 450, "What does a different victim save?",
               "Identical demand-read trace | misses per 100 requests | lower is better")
    left, base, height = 88, 343, 240
    for percent in (0, 25, 50, 75, 100):
        y = base - height * percent / 100
        f.line(left, y, left + width, y)
        f.text(left - 12, y + 4, str(percent), color=MUTED, anchor="end")
    step = width / len(cases)
    for index, case in enumerate(cases):
        center = left + step * (index + 0.5)
        f.text(center, base + 23, CASE_LABELS[case["case"]], anchor="middle", weight=700)
        for series, policy in enumerate(POLICIES):
            rate = case["misses"][policy] / case["requests"]
            x, y = center + (series - 2) * 28, base - height * rate
            f.rect(x + 2, y, 24, base - y, POLICY_COLORS[series])
    f.legend(89, 420, POLICIES, POLICY_COLORS, 187)
    f.save(out / "02-replay-miss-rate.svg")


def plot_windows(cases, out):
    f = Figure(960, 155 + 53 * len(cases),
               "Do the savings persist through the measured run?",
               "Five equal-read windows | misses saved per 1,000 reads | cache state is continuous")
    left, top, width, step = 155, 112, 770, 53
    for index in range(5):
        x = left + (index + 0.5) * width / 5
        f.text(x, 95, f"Window {index + 1}", anchor="middle", weight=700)
    extent = max(1, max(abs(w["oracle_saved_per_1000_reads"])
                        for case in cases for w in case["windows"]))
    for index, case in enumerate(cases):
        y = top + index * step
        f.text(left - 12, y + 20, CASE_LABELS[case["case"]], anchor="end", weight=700)
        for column, window in enumerate(case["windows"]):
            x = left + column * width / 5
            value = window["oracle_saved_per_1000_reads"]
            f.rect(x, y, width / 5 - 4, 35, "#eaf1f1")
            length = (width / 5 - 4) * abs(value) / extent
            f.rect(x, y + 33, length, 3, "#14796e" if value >= 0 else "#bf6045")
            f.text(x + width / 10, y + 21, f"{value:+.1f}", anchor="middle")
    f.save(out / "03-workload-windows.svg")


def plot_screening(rows, out):
    if not rows:
        return
    f = Figure(1050, 155 + 44 * len(rows), "Which published workloads benefit from a better tie break?",
               "Fixed L2 read stream | misses saved per 1,000 reads | all screened inputs")
    left, right, top = 205, 820, 106
    values = [row["oracle_saved_per_1000_reads"] for row in rows]
    lower, upper = min(0, min(values)), max(0, max(values))
    span = max(1, upper - lower)
    lower -= 0.10 * span
    upper += 0.10 * span

    def x_at(value):
        return left + (right - left) * (value - lower) / (upper - lower)

    x_zero = x_at(0)
    f.line(x_zero, top - 16, x_zero, top + 44 * len(rows) - 11, "#627787")
    for index, (row, value) in enumerate(zip(rows, values)):
        y = top + index * 44
        x = x_at(value)
        f.text(left - 14, y + 15, CASE_LABELS[row["case"]], anchor="end", weight=700)
        f.rect(min(x, x_zero), y, max(1, abs(x - x_zero)), 20,
               "#14796e" if value >= 0 else "#bf6045")
        f.text(right + 18, y + 15, f'{value:+.2f} / 1k  ({row["oracle_saved_misses"]:+,})',
               size=13)
    f.text(205, top + 44 * len(rows) + 11,
           "(SRRIP misses − oracle-tie misses) ÷ captured reads × 1,000", color=MUTED)
    f.save(out / "04-real-workload-screening.svg")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", type=Path, default=ROUND / "results/analysis.json")
    args = parser.parse_args()
    report = json.loads(args.analysis.read_text())
    by_name = {case["case"]: case for case in report["cases"]}
    cases = [by_name[name] for name in CASES if name in by_name]
    out = args.analysis.parent
    if cases:
        plot_ties(cases, out)
        plot_rates(cases, out)
        plot_windows(cases, out)
    plot_screening(report.get("real_screening", []), out)


if __name__ == "__main__":
    main()
