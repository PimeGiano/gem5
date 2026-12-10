"""Generate timing, coverage, and ranking figures for the second report."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROUND = Path(__file__).resolve().parent
sys.path.insert(0, str(ROUND.parent))
from charts import Figure, MUTED
from experiment import CASES, CASE_LABELS

BASELINE = "srrip"
MODES = (BASELINE, "pure-eta", "prediction")
LABELS = ("SRRIP", "Pure ETA", "SRRIP + ETA")
COLORS = ("#34516d", "#bd6b46", "#18796c")


def performance(rows, out, metric):
    cases = [case for case in CASES if all((case, mode) in rows for mode in MODES)]
    if not cases:
        return
    left, right, top = 177, 782, 111
    end = top + 47 * len(cases)
    if metric == "cycles":
        title = "CPU cycles"
        subtitle = "Bars show cycle change from SRRIP | exact cycles on the right | lower is better"
        values = {(case, mode): 100 * (rows[case, mode][metric] /
                  rows[case, BASELINE][metric] - 1) for case in cases for mode in MODES}
        limit = max(0.5, max(abs(value) for value in values.values())) * 1.05
        ticks = [-limit, -limit / 2, 0, limit / 2, limit]
        output = "01-cpu-cycles.svg"
    else:
        title = "L2 demand miss rate"
        subtitle = "Demand misses divided by demand accesses | lower is better"
        values = {(case, mode): 100 * (rows[case, mode][metric] or 0)
                  for case in cases for mode in MODES}
        ticks = [0, 25, 50, 75, 100]
        output = "02-l2-miss-rate.svg"
    f = Figure(1190, end + 75, title, subtitle)

    def scale(value):
        return left + (right - left) * (value - ticks[0]) / (ticks[-1] - ticks[0])

    for value in ticks:
        x = scale(value)
        f.line(x, top - 15, x, end - 10, "#435766" if value == 0 else "#dce4e8")
        f.text(x, end + 11, f"{value:.1f}%", color=MUTED, anchor="middle")
    for index, (label, color) in enumerate(zip(LABELS, COLORS)):
        f.text(804 + 120 * index, top - 12, label, size=13, color=color)
    for index, case in enumerate(cases):
        y = top + 47 * index
        f.text(left - 12, y + 19, CASE_LABELS[case], anchor="end", weight=700)
        for j, mode in enumerate(MODES):
            value = values[case, mode]
            x, zero = scale(value), scale(0)
            f.rect(min(x, zero), y + j * 11, max(abs(x - zero), 1), 8, COLORS[j])
            raw = rows[case, mode][metric]
            label = "n/a" if raw is None else (f"{raw:,}" if metric == "cycles" else f"{raw:.3%}")
            f.text(804 + 120 * j, y + 19, label, size=13, color=COLORS[j])
    f.legend(left, end + 52, LABELS, COLORS, 175)
    f.save(out / output)


def coverage(rows, out):
    cases = [case for case in CASES if (case, "prediction") in rows]
    if not cases:
        return
    end = 113 + len(cases) * 43
    f = Figure(970, end + 90, "When is the forecast able to break a tie?",
               "Fraction of actual full-set ties | denominator is specific to each run")
    left, width, top = 177, 680, 113
    colors = ("#dce4e8", "#f0c477", "#79b4ba", "#18796c")
    keys = ("baseline_unknown_or_expired", "no_usable_alternative", "rank_kept", "changed")
    for value in (0, 25, 50, 75, 100):
        x = left + width * value / 100
        f.line(x, 91, x, end - 10)
        f.text(x, end + 10, f"{value}%", color=MUTED, anchor="middle")
    for i, case in enumerate(cases):
        row = rows[case, "prediction"]
        data = Counter(row["tie_breaking"])
        data[keys[0]] = data["baseline_unknown"] + data["baseline_expired"]
        data[keys[2]] = data["eligible"] - data["changed"]
        total = row["tie_count"]
        y, x = top + 43 * i, left
        f.text(left - 12, y + 15, CASE_LABELS[case], anchor="end", weight=700)
        for key, color in zip(keys, colors):
            segment = width * data[key] / total if total else 0
            f.rect(x, y, segment, 22, color)
            x += segment
        f.text(left + width + 7, y + 15, f'{data["changed"] / total:.1%}' if total else "n/a", size=12)
    f.legend(35, end + 56, ("Default unavailable", "No usable alternative", "Kept default", "Changed"),
             colors, 218)
    f.save(out / "03-hybrid-coverage.svg")


def rankings(rows, out):
    cases = [case for case in CASES if (case, "prediction") in rows]
    if not cases:
        return
    end = 113 + len(cases) * 43
    f = Figure(970, end + 90, "After a change, which victim returns first?",
               "Prediction mode | changed choices only | lookahead within that run's trace")
    left, width, top = 177, 680, 113
    colors = ("#18796c", "#c5684f", "#aebac6")
    keys = ("later_in_trace", "earlier_in_trace", "unresolved")
    for value in (0, 25, 50, 75, 100):
        x = left + width * value / 100
        f.line(x, 91, x, end - 10)
        f.text(x, end + 10, f"{value}%", anchor="middle", color=MUTED)
    for i, case in enumerate(cases):
        counts = Counter(rows[case, "prediction"]["tie_breaking"])
        counts["unresolved"] = counts["neither_seen_again"] + counts["unknown_address"]
        y, x = top + i * 43, left
        f.text(left - 12, y + 15, CASE_LABELS[case], anchor="end", weight=700)
        total = counts["changed"]
        for key, color in zip(keys, colors):
            segment = width * counts[key] / total if total else 0
            f.rect(x, y, segment, 22, color)
            if segment >= 50:
                f.text(x + segment / 2, y + 15, f"{counts[key] / total:.1%}",
                       anchor="middle", size=12, color="#ffffff" if key != "unresolved" else "#142b38")
            x += segment
        f.text(left + width + 7, y + 15, f"{total:,}", size=12)
    f.legend(40, end + 56, ("Chosen returns later", "Chosen returns earlier", "Unresolved"), colors, 220)
    f.save(out / "04-hybrid-ranking.svg")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", type=Path, default=ROUND / "results/analysis.json")
    args = parser.parse_args()
    rows = {(row["case"], row["policy"]): row for row in json.loads(args.analysis.read_text())}
    output = args.analysis.parent
    performance(rows, output, "cycles")
    performance(rows, output, "l2_demand_miss_rate")
    coverage(rows, output)
    rankings(rows, output)


if __name__ == "__main__":
    main()
