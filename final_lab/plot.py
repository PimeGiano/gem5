"""Draw three SVG figures from the experiment results using the Python stdlib."""

import argparse
from html import escape
import json
from pathlib import Path

from replay import LAB, POLICIES, fraction_removed

POLICY_COLORS = ("#34516d", "#82a0b9", "#14796e", "#cc673d")
TIE_COLORS = ("#33495e", "#527391", "#468c9d", "#25a29b", "#559f63",
              "#93ad59", "#d6ad50", "#dd774b")
INK = "#142b38"
MUTED = "#506472"
GRID = "#dce4e8"


class Figure:
    def __init__(self, width, height, title, subtitle):
        self.elements = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img">',
            f"<title>{escape(title)}</title>",
        ]
        self.rect(0, 0, width, height, "#ffffff")
        self.text(30, 40, title, size=24, weight=700)
        self.text(30, 65, subtitle, color=MUTED)

    def text(self, x, y, value, size=14, color=INK, anchor="start", weight=400):
        self.elements.append(
            f'<text x="{x:.2f}" y="{y:.2f}" fill="{color}" text-anchor="{anchor}" '
            f'font-family="DejaVu Sans, sans-serif" font-size="{size}" '
            f'font-weight="{weight}">{escape(str(value))}</text>'
        )

    def rect(self, x, y, width, height, color):
        self.elements.append(
            f'<rect x="{x:.2f}" y="{y:.2f}" width="{width:.2f}" '
            f'height="{height:.2f}" fill="{color}"/>'
        )

    def line(self, x1, y1, x2, y2, color=GRID, width=1):
        self.elements.append(
            f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
            f'stroke="{color}" stroke-width="{width}"/>'
        )

    def legend(self, x, y, labels, colors, spacing):
        for index, (label, color) in enumerate(zip(labels, colors)):
            left = x + index * spacing
            self.rect(left, y - 11, 12, 12, color)
            self.text(left + 18, y, label, size=13)

    def save(self, path):
        path.write_text("\n".join(self.elements + ["</svg>"]) + "\n")


def plot_ties(cases, out):
    f = Figure(900, 400, "How many ways tie for eviction?",
               "Instrumented gem5 | full-set selections | highest pre-aging RRPV")
    left, width, first = 145, 650, 110
    for percent in (0, 25, 50, 75, 100):
        x = left + width * percent / 100
        f.line(x, 92, x, 300)
        f.text(x, 320, f"{percent}%", color=MUTED, anchor="middle")
    for index, case in enumerate(cases):
        y = first + index * 41
        total = sum(case["live_ties"].values())
        f.text(left - 12, y + 15, case["case"], anchor="end", weight=700)
        x = left
        for candidates, count in case["live_ties"].items():
            bar_width = width * count / total
            f.rect(x, y, bar_width, 21, TIE_COLORS[int(candidates) - 1])
            x += bar_width
        f.text(left + width + 9, y + 15, f'{case["live_tie_fraction"]:.1%}', size=13)
    f.text(805, 95, "2+ ways", size=12, color=MUTED)
    f.text(30, 370, "Ways tied", size=13, weight=700)
    f.legend(145, 370, range(1, 9), TIE_COLORS, 77)
    f.save(out / "01-gem5-ties.svg")


def plot_rates(cases, out):
    f = Figure(900, 450, "What does a different victim save?",
               "Identical demand-read trace | misses per 100 requests | lower is better")
    left, base, height, width = 88, 343, 240, 780
    for percent in (0, 25, 50, 75, 100):
        y = base - height * percent / 100
        f.line(left, y, left + width, y)
        f.text(left - 12, y + 4, str(percent), color=MUTED, anchor="end")
    step = width / len(cases)
    for index, case in enumerate(cases):
        center = left + step * (index + 0.5)
        f.text(center, base + 23, case["case"], anchor="middle", weight=700)
        for series, policy in enumerate(POLICIES):
            rate = case["misses"][policy] / case["requests"]
            x, y = center + (series - 2) * 28, base - height * rate
            f.rect(x + 2, y, 24, base - y, POLICY_COLORS[series])
    f.legend(89, 420, POLICIES, POLICY_COLORS, 187)
    f.save(out / "02-replay-miss-rate.svg")


def plot_windows(case, out):
    f = Figure(900, 425, "How much of the SRRIP–MIN gap do ties explain?",
               "NPB IS | five equal request-count windows | continuous cache state")
    left, base, height, width = 91, 323, 220, 729
    windows = case["windows"]
    recovered = [
        fraction_removed(window["SRRIP"], window["SRRIP+oracle tie"], window["MIN"])
        for window in windows
    ]
    available = [value for value in recovered if value is not None]
    upper = max([0.12, *available])
    lower = min([0.0, *available])
    span = upper - lower
    for index in range(5):
        value = lower + span * index / 4
        y = base - height * index / 4
        f.line(left, y, left + width, y)
        f.text(left - 12, y + 4, f"{value:.0%}", color=MUTED, anchor="end")
    zero = base + height * lower / span
    for index, (window, value) in enumerate(zip(windows, recovered)):
        x = left + width * (index + 0.5) / len(windows)
        f.text(x, base + 22, f'Window {window["window"]}', anchor="middle", weight=700)
        if value is None:
            f.text(x, zero - 11, "n/a", anchor="middle")
            continue
        y = zero - height * value / span
        f.rect(x - 28, min(zero, y), 56, abs(y - zero), POLICY_COLORS[2])
        f.text(x, min(zero, y) - 10, f"{value:.1%}", anchor="middle", weight=700)
        saved = window["SRRIP"] - window["SRRIP+oracle tie"]
        f.text(x, base + 44, f"{saved:,} fewer misses", size=12, color=MUTED, anchor="middle")
    f.text(91, 404, "Gap recovered = (SRRIP − oracle tie) / (SRRIP − MIN)",
           size=13, color=MUTED)
    f.save(out / "03-npb-is-windows.svg")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", type=Path, default=LAB / "results/analysis.json")
    args = parser.parse_args()
    cases = json.loads(args.analysis.read_text())["cases"]
    cases.sort(key=lambda item: (item["case"].split("-")[0] != "stable", item["case"]))
    out = args.analysis.parent
    plot_ties(cases, out)
    plot_rates(cases, out)
    npb = next((case for case in cases if case["case"] == "npb-is-8"), None)
    if npb is not None:
        plot_windows(npb, out)


if __name__ == "__main__":
    main()
