"""Bake an ASCII MSDF from the pinned TrueType font's vector contours.

Uses the existing local NumPy and fontTools runtime (verified with NumPy
2.4.6 and fontTools 4.69.1). No raster mask, downloads or native build needed.
"""
from base64 import b64encode
from math import cos, radians

try:
    import numpy as np
    from fontTools.pens.basePen import BasePen
    from fontTools.ttLib import TTFont
except ImportError as exc:
    raise SystemExit('Atlas generation needs NumPy and fontTools from the local hexGenieOS Python runtime.') from exc


TILE = 48
COLUMNS = 16
RANGE = 4
BOUNDS = [0.125, 0.02083333, 0.875, 0.97916667]
# Each sharp junction shares a channel and separates the other two channels.
COLORS = (3, 6, 5)
CORNER_COSINE = cos(radians(25))
Y, X = np.mgrid[:TILE, :TILE].astype(float) + 0.5


def flatten_quadratic(start, control, end):
    """Flatten in atlas coordinates with at most .025 texel sagitta."""
    middle = (start + 2 * control + end) / 4
    if np.linalg.norm(middle - (start + end) / 2) <= .025:
        return [start, end]
    left = flatten_quadratic(start, (start + control) / 2, middle)
    right = flatten_quadratic(middle, (control + end) / 2, end)
    return left[:-1] + right


class OutlinePen(BasePen):
    def __init__(self, glyph_set, scale, offset):
        super().__init__(glyph_set)
        self.scale = scale
        self.offset = offset
        self.contours = []

    def point(self, value):
        return np.array(value, dtype=float) * self.scale + self.offset

    def _moveTo(self, point):
        self.start = self.current = self.point(point)
        self.contour = []

    def _lineTo(self, point):
        end = self.point(point)
        if not np.array_equal(self.current, end):
            self.contour.append([self.current, end])
        self.current = end

    def _qCurveToOne(self, control, end):
        control, end = self.point(control), self.point(end)
        self.contour.append(flatten_quadratic(self.current, control, end))
        self.current = end

    def _closePath(self):
        if not np.array_equal(self.start, self.current):
            self.contour.append([self.current, self.start])
        if self.contour:
            self.contours.append(self.contour)


def edge_groups(contour):
    """Use one color between corners, including adjacent smooth curves."""
    corners = []
    for i, edge in enumerate(contour):
        previous = contour[i - 1]
        a = previous[-1] - previous[-2]
        b = edge[1] - edge[0]
        if np.dot(a, b) < CORNER_COSINE * np.linalg.norm(a) * np.linalg.norm(b):
            corners.append(i)
    if not corners:
        return [(contour, 7)]
    if len(corners) == 1:
        first = corners[0]
        contour = contour[first:] + contour[:first]
        if len(contour) == 1:
            edge = contour[0]
            middle = len(edge) // 2
            contour = [edge[:middle + 1], edge[middle:]]
        # A contour with just one corner has two different colors along its
        # tangents and a smooth transition along the opposite arc.
        corners = [0, max(1, len(contour) // 2)]
    groups = []
    for i, start in enumerate(corners):
        end = corners[(i + 1) % len(corners)]
        edges = contour[start:end] if end > start else contour[start:] + contour[:end]
        color = COLORS[1 if i == len(corners) - 1 and i % 3 == 0 else i % 3]
        groups.append((edges, color))
    return groups


def raster_msdf(contours):
    distance = np.full((3, TILE, TILE), np.inf)
    signed = np.zeros_like(distance)
    nearest = np.full((TILE, TILE), np.inf)
    winding = np.zeros((TILE, TILE), dtype=int)
    for contour in contours:
        for edges, color in edge_groups(contour):
            for edge in edges:
                for i, (a, b) in enumerate(zip(edge, edge[1:])):
                    dx, dy = b - a
                    length = float(np.hypot(dx, dy))
                    if length == 0:
                        continue
                    x, y = X - a[0], Y - a[1]
                    side = (dy * x - dx * y) / length  # TrueType ink is on the right.
                    projection = (dx * x + dy * y) / length**2
                    t = np.clip(projection, 0, 1)
                    squared = (x - dx * t)**2 + (y - dy * t)**2
                    nearest = np.minimum(nearest, squared)
                    winding += ((a[1] <= Y) & (Y < b[1]) & (side < 0))
                    winding -= ((b[1] <= Y) & (Y < a[1]) & (side > 0))

                    # Extend the tangent only at a color boundary. Those
                    # signed pseudo-distances preserve corner intersections
                    # during bilinear filtering instead of rounding them.
                    extend = ((i == 0 and edge is edges[0]) & (projection < 0)
                              | (i == len(edge) - 2 and edge is edges[-1]) & (projection > 1))
                    candidate = np.where(extend, side, np.copysign(np.sqrt(squared), side))
                    for channel in range(3):
                        if color & (1 << channel):
                            closer = squared < distance[channel]
                            signed[channel] = np.where(closer, candidate, signed[channel])
                            distance[channel] = np.minimum(squared, distance[channel])

    # A remote edge extension can win a channel near a different contour.
    # Check the median against the true outline for those ambiguous pixels.
    # Keep the independent signed distances around well-resolved corners.
    actual = np.where(winding != 0, 1, -1) * np.sqrt(nearest)
    median = np.median(signed, axis=0)
    clash = ((median >= 0) != (actual >= 0)) | (np.abs(median - actual) > 1.25)
    signed = np.where(clash[None, :, :], actual, signed)
    signed = np.where(np.abs(actual)[None, :, :] >= RANGE / 2, actual, signed)
    return np.rint(np.clip(.5 + signed / RANGE, 0, 1) * 255).astype('uint8').transpose(1, 2, 0)


def build_msdf_atlas(font_path):
    with TTFont(font_path, recalcBBoxes=False, recalcTimestamp=False) as font:
        glyphs = font.getGlyphSet()
        cmap = font.getBestCmap()
        # Common baseline and monospaced origin, with five texels above the
        # tallest accent and below the lowest descender of the pinned font.
        scale = (TILE - 10) / (870 - (-180))
        offset = np.array([(TILE - 600 * scale) / 2, 5 + 180 * scale])
        atlas = np.zeros((TILE * 8, TILE * COLUMNS, 3), dtype=np.uint8)
        for code in range(33, 127):
            pen = OutlinePen(glyphs, scale, offset)
            glyphs[cmap[code]].draw(pen)
            if not pen.contours:
                raise ValueError(f'No vector outline for ASCII {code}')
            x, y = code % COLUMNS * TILE, code // COLUMNS * TILE
            atlas[y:y + TILE, x:x + TILE] = raster_msdf(pen.contours)
    height, width, _ = atlas.shape
    return dict(width=width, height=height, columns=COLUMNS, tile=TILE, range=RANGE,
                bounds=BOUNDS, rgb=b64encode(atlas.tobytes()).decode('ascii'))
