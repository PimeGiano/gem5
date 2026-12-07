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
VARIANTS = ("recency", "prediction")
COLORS = ("#6985a1", "#18796c")


def timing(rows, out):
    cases = [case for case in CASES if all((case, mode) in rows
             for mode in (BASELINE, *VARIANTS))]
    if not cases:
        return
    left, right, top = 177, 795, 111
    end = top + 46 * len(cases)
    f = Figure(1045, end + 95, "Does online tie breaking improve execution?",
               "IPC change from SRRIP for that input and configuration")
    changes = {
        (case, mode): 100 * (rows[case, mode]["ipc"] / rows[case, BASELINE]["ipc"] - 1)
        for case in cases for mode in VARIANTS
    }
    limit = max(0.5, max(abs(value) for value in changes.values())) * 1.05

    def scale(value):
        return left + (right - left) * (value + limit) / (2 * limit)

    for step in (-1, -0.5, 0, 0.5, 1):
        x = scale(limit * step)
        f.line(x, top - 15, x, end - 10, "#435766" if step == 0 else "#dce4e8")
        f.text(x, end + 11, f"{limit * step:+.1f}%", color=MUTED, anchor="middle")
    f.text(814, top - 12, "Recency", size=13, color=COLORS[0])
    f.text(925, top - 12, "Prediction", size=13, color=COLORS[1])
    for index, case in enumerate(cases):
        y = top + index * 46
        f.text(left - 12, y + 18, CASE_LABELS[case], anchor="end", weight=700)
        for j, mode in enumerate(VARIANTS):
            value = changes[case, mode]
            x, zero = scale(value), scale(0)
            f.rect(min(x, zero), y + j * 13, max(abs(x - zero), 1), 10, COLORS[j])
            precision = 3 if 0 < abs(value) < 0.1 else 2
            f.text(814 + j * 111, y + 18, f"{value:+.{precision}f}%",
                   size=13, color=COLORS[j])
    f.legend(left, end + 57, VARIANTS, COLORS, 170)
    f.save(out / "01-timing-ipc.svg")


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
    f.save(out / "02-prediction-coverage.svg")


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
    f.save(out / "03-ranking-quality.svg")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", type=Path, default=ROUND / "results/analysis.json")
    args = parser.parse_args()
    rows = {(row["case"], row["policy"]): row for row in json.loads(args.analysis.read_text())}
    output = args.analysis.parent
    timing(rows, output)
    coverage(rows, output)
    rankings(rows, output)


if __name__ == "__main__":
    main()
