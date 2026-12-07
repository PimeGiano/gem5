"""Small reusable SVG drawing primitives."""

from html import escape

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
