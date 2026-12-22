"""Create grouped SVG outlines from simple horizontal CJK/Latin display text.

Requires fontTools. Supply a local font path. Deliberately leaves art direction,
color, spacing and page layout to the calling design. No network or file writes.
"""
from functools import lru_cache
from math import ceil, dist, isfinite
from xml.sax.saxutils import quoteattr

from fontTools.pens.basePen import BasePen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont


@lru_cache(maxsize=12)
def _font(path, face):
    font = TTFont(path, fontNumber=face)
    return font.getGlyphSet(), font.getBestCmap()


def _number(value):
    if not isfinite(value):
        raise ValueError("Non-finite path coordinate")
    return f"{value:.2f}".rstrip("0").rstrip(".")


class _WarpPen(BasePen):
    """Sample lines as well as curves, then map in absolute page coordinates."""
    def __init__(self, glyphs, warp, step):
        super().__init__(glyphs)
        self.warp, self.step = warp, step
        self.commands = []

    def _emit(self, op, p):
        x, y = self.warp(*p)
        self.commands.append(op + _number(x) + " " + _number(y))

    def _moveTo(self, p):
        self.start = p
        self._emit("M", p)

    def _sample(self, *points):
        controls = (self._getCurrentPoint(),) + points
        length = sum(dist(a, b) for a, b in zip(controls, controls[1:]))
        count = max(1 if len(points) == 1 else 5, ceil(length / self.step))
        for i in range(1, count + 1):
            t = i / count
            pts = controls
            while len(pts) > 1:
                pts = [((1-t)*a[0]+t*b[0], (1-t)*a[1]+t*b[1])
                       for a, b in zip(pts, pts[1:])]
            self._emit("L", pts[0])

    _lineTo = _qCurveToOne = _curveToOne = _sample

    def _closePath(self):
        if self._getCurrentPoint() != self.start:
            self._sample(self.start)
        self.commands.append("Z")

    def getCommands(self):
        return "".join(self.commands)


def line(text, font, box, color, group, *, face=0, tracking=0, warp=None, step=4):
    """Return one SVG group. Box is x,y,width,height. Tracking in thousandths of em."""
    x, y, width, height = box
    if min(width, height, step) <= 0:
        raise ValueError("Width, height and step must be positive")
    glyphs, cmap = _font(str(font), face)
    gap = tracking * glyphs.font["head"].unitsPerEm / 1000
    items, bounds, offset = [], [], 0
    for ch in text:
        if ord(ch) not in cmap:
            raise ValueError(f"Missing glyph {ch!r} U+{ord(ch):04X} in {font}")
        glyph = glyphs[cmap[ord(ch)]]
        pen = BoundsPen(glyphs)
        glyph.draw(pen)
        if pen.bounds:
            left, bottom, right, top = pen.bounds
            bounds.append((left+offset, bottom, right+offset, top))
            items.append((glyph, offset))
        offset += glyph.width + gap
    if not items:
        raise ValueError("No visible glyphs")
    left, bottom, right, top = [f(v) for f, v in zip((min, min, max, max), zip(*bounds))]
    sx, sy = width/(right-left), height/(top-bottom)
    result = [f'<g id={quoteattr(group)} fill={quoteattr(color)} fill-rule="nonzero">']
    for glyph, offset in items:
        pen = (_WarpPen(glyphs, warp, step) if warp else
               SVGPathPen(glyphs, ntos=_number))
        transform = (sx, 0, 0, -sy, x+(offset-left)*sx, y+top*sy)
        glyph.draw(TransformPen(pen, transform))
        result.append(f'<path d="{pen.getCommands()}"/>')
    return "".join(result) + "</g>"
