#!/usr/bin/env python3
"""A very small SVG builder, for the wiring sheets.

Enough to draw boxes, orthogonal wires and labels on a fixed grid, in the
manual's own colours. No dependencies, because the generated sheets are
committed and nobody should need a drawing package to rebuild them.
"""

import html

INK = "#1d2b3a"          # body text
HEAD = "#31455b"         # headings, the manual's blue
RULE = "#8a8f98"         # light rules and callouts
PAPER = "#e9e9e9"        # the background the app puts behind the embed
PANEL = "#ffffff"
FONT = "Barlow, Helvetica, Arial, sans-serif"

# Wire colours. L/N/PE follow IEC 60445; the DC side follows the machine's own
# convention - red is the switched 24 V, black is 0 V.
WIRE = {
    "L": "#8a5a2b",
    "N": "#2f6fb0",
    "PE": "#2e7d32",
    "24V": "#c0392b",
    "0V": "#1d2b3a",
    "signal": "#31455b",
    "safety": "#d98012",
    "planned": "#8a8f98",
}


class Sheet:
    def __init__(self, width, height, title, subtitle="", text_scale=1.0):
        self.w, self.h = width, height
        self.ts = text_scale          # bigger sheets want bigger type
        self.parts = []
        self.defs = []
        self.title = title
        self.subtitle = subtitle

    # ------------------------------------------------------------ primitives
    def add(self, markup):
        self.parts.append(markup)

    def rect(self, x, y, w, h, fill=PANEL, stroke=INK, width=1.6, rx=4, dash=None, opacity=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        o = f' opacity="{opacity}"' if opacity else ""
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" '
                 f'fill="{fill}" stroke="{stroke}" stroke-width="{width}"{d}{o}/>')

    def text(self, x, y, s, size=13, fill=INK, anchor="start", weight="400",
             family=FONT, spacing=None):
        ls = f' letter-spacing="{spacing}"' if spacing else ""
        size = round(size * self.ts, 1)
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}" font-size="{size}" '
                 f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{ls}>'
                 f'{html.escape(s)}</text>')

    def line(self, x1, y1, x2, y2, stroke=INK, width=1.4, dash=None, cap="round"):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                 f'stroke="{stroke}" stroke-width="{width}" stroke-linecap="{cap}"{d}/>')

    def polyline(self, points, stroke=INK, width=1.8, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        self.add(f'<polyline points="{pts}" fill="none" stroke="{stroke}" '
                 f'stroke-width="{width}" stroke-linejoin="round" stroke-linecap="round"{d}/>')

    def circle(self, x, y, r, fill=INK, stroke="none", width=1.2):
        self.add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="{width}"/>')

    # --------------------------------------------------------------- idioms
    def block(self, x, y, w, h, title, lines=(), accent=HEAD, dashed=False, note=None):
        """A labelled box. Returns (x, y, w, h) so wires can find its edges."""
        bar = round(24 * self.ts)
        self.rect(x, y, w, h, stroke=accent, width=2.0,
                  dash="7 5" if dashed else None)
        self.rect(x, y, w, bar, fill=accent, stroke=accent, width=0, rx=4)
        self.rect(x, y + bar - 10, w, 10, fill=accent, stroke=accent, width=0, rx=0)
        self.text(x + 9, y + bar - 7, title, size=13, fill="#ffffff", weight="600")
        ty = y + bar + round(18 * self.ts)
        for ln in lines:
            bold = ln.startswith("*")
            self.text(x + 9, ty, ln.lstrip("*"), size=12,
                      weight="600" if bold else "400")
            ty += round(16 * self.ts)
        if note:
            self.text(x + 9, y + h - 9, note, size=11, fill=RULE)
        return (x, y, w, h)

    def tag(self, x, y, label, kind="signal", direction="right", size=11):
        """A cable tag: where a run carries on somewhere else on the sheet."""
        colour = WIRE.get(kind, kind)
        h = 11
        if direction == "right":
            pts = f"{x},{y-h} {x+40},{y-h} {x+56},{y} {x+40},{y+h} {x},{y+h}"
            self.text(x + 64, y + 5, label, size=size, fill=colour)
        else:
            pts = f"{x},{y-h} {x-40},{y-h} {x-56},{y} {x-40},{y+h} {x},{y+h}"
            self.text(x - 64, y + 5, label, size=size, fill=colour, anchor="end")
        self.add(f'<polygon points="{pts}" fill="#ffffff" stroke="{colour}" stroke-width="1.6"/>')

    def wire(self, points, kind="signal", label=None, label_at=0.5, dash=None,
             label_side="above", size=11, width=2.0):
        colour = WIRE.get(kind, kind)
        self.polyline(points, stroke=colour, width=width, dash=dash)
        if label:
            i = max(0, min(len(points) - 2, int(label_at * (len(points) - 1))))
            (x1, y1), (x2, y2) = points[i], points[i + 1]
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            if abs(x2 - x1) >= abs(y2 - y1):
                self.text(mx, my - 6 if label_side == "above" else my + 14, label,
                          size=size, fill=colour, anchor="middle")
            else:
                self.text(mx + 7, my + 4, label, size=size, fill=colour)

    def dot(self, x, y, kind="0V"):
        self.circle(x, y, 3.4, fill=WIRE.get(kind, kind))

    def terminal(self, x, y, label, kind="signal", anchor="start", size=11):
        self.circle(x, y, 3.0, fill="#ffffff", stroke=WIRE.get(kind, kind), width=1.8)
        if label:
            dx = 7 if anchor == "start" else -7
            self.text(x + dx, y + 4, label, size=size, anchor=anchor)

    def note(self, x, y, w, title, lines, accent=RULE):
        h = 34 + 15 * len(lines)
        self.rect(x, y, w, h, fill="#f4f4f2", stroke=accent, width=1.4, rx=4)
        self.text(x + 9, y + 19, title, size=12, weight="600", fill=HEAD)
        ty = y + 38
        for ln in lines:
            self.text(x + 9, ty, ln, size=11, fill=INK)
            ty += 15
        return h

    # ---------------------------------------------------------------- output
    def render(self):
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" '
                f'viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}">')
        body = [head]
        if self.defs:
            body.append("<defs>" + "".join(self.defs) + "</defs>")
        body.append(f'<rect width="{self.w}" height="{self.h}" fill="{PAPER}"/>')
        body.extend(self.parts)
        body.append("</svg>")
        return "\n".join(body) + "\n"
