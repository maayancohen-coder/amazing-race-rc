"""The room around the mat, for the realistic simulator: chairs, tables, walls and people as upright panels.

The camera is 3.5 cm above the floor, so near things (a desk 25 cm from the mat) move a lot against far ones, and
their dark lower edges are exactly what can be mistaken for a line of the track. A fixed background picture cannot
show that. Every panel is a vertical rectangle: two floor points, a bottom and a top height, and a texture.

Nothing here is copied from the videos (they show people): it is drawn, with the measured colors.
"""

import math

import cv2
import numpy as np

BINS = 2880                      # directions around the car (0.125 degrees each)


def _wall(rng, w=512, h=128, things=()):
    """White wall with a grey skirting board (bottom) and things on it: (x0, x1, y0, y1, color), fractions."""
    img = np.zeros((h, w, 3), np.float32)
    img[:] = np.linspace(212, 172, h)[:, None, None] * np.array([0.95, 1.0, 0.96])
    img *= cv2.GaussianBlur(rng.normal(1, 0.9, (h, w)).astype(np.float32), (0, 0), 40)[..., None]     # not evenly lit
    for x0, x1, y0, y1, color in things:
        cv2.rectangle(img, (int(x0 * w), int((1 - y1) * h)), (int(x1 * w), int((1 - y0) * h)), color, -1)
    img[int(h * 0.965):] = (92, 98, 100)
    return np.clip(img, 1, 255).astype(np.uint8)


# The other textures have holes: a black pixel (0, 0, 0) is not there. SCALE pixels per meter.
SCALE = 160


def _sheet(width, height):
    img = np.zeros((round(height * SCALE), round(width * SCALE), 3), np.uint8)

    def box(x0, x1, z0, z1, color):
        """A filled rectangle; meters from the left lower corner."""
        a, b = (round(x0 * SCALE), round((height - z1) * SCALE)), (round(x1 * SCALE) - 1, round((height - z0) * SCALE) - 1)
        cv2.rectangle(img, a, b, color, -1)
    return img, box


def _chairs(rng, length, back: bool):
    """A row of black chairs, seen from the front. back: the rear legs and the backs, else the front legs and the seats."""
    img, box = _sheet(length, 0.86)
    at = 0.05
    while at + 0.46 < length:
        dark = tuple(int(c) for c in rng.integers(24, 46) * np.array([1.0, 0.95, 0.97]))
        inset = 0.03 if back else 0.0
        for x in (at + inset, at + 0.43 - inset):
            box(x, x + 0.022, 0.0, 0.86 if back else 0.44, dark)
        if back:
            box(at, at + 0.45, 0.58, 0.86, dark)
            box(at, at + 0.45, 0.20, 0.215, dark)
        else:
            box(at - 0.01, at + 0.47, 0.42, 0.46, tuple(c + 14 for c in dark))
        at += 0.5 + float(rng.uniform(0.0, 0.12)) + (0.35 if rng.random() < 0.2 else 0.0)
    return img


def _tables(rng, length):
    """Dark tables in a row."""
    img, box = _sheet(length, 0.75)
    at = 0.0
    while at + 1.3 < length:
        dark = tuple(int(c) for c in rng.integers(30, 44) * np.array([1.0, 0.95, 0.95]))
        box(at, at + 1.3, 0.71, 0.75, (92, 98, 104))
        box(at + 0.02, at + 1.28, 0.64, 0.71, dark)
        for x in (at + 0.03, at + 1.21):
            box(x, x + 0.06, 0.0, 0.70, dark)
        at += 1.36
    return img


def _person(legs, jacket, shoes):
    """Somebody stands there. A drawing, not a real person: from the floor the camera hardly sees more than the legs."""
    img, box = _sheet(0.56, 1.78)

    def blob(points, color):
        p = np.array([[x * SCALE, (1.78 - z) * SCALE] for x, z in points])
        cv2.fillPoly(img, [np.round(p * 16).astype(np.int32)], color, shift=4)
    for x, out in ((0.17, -1), (0.33, 1)):
        blob([(x - .045, 0), (x + .075, 0), (x + .075, .04), (x + .06, .09), (x - .03, .09)], shoes)
        blob([(x - .03, .07), (x + .065, .07), (x + .085 - .01 * out, .5), (x + .10 - .03 * out, .95), (x - .07 - .02 * out, .95),
              (x - .05, .5)], legs)
        cv2.line(img, (round((x + .055) * SCALE), round(.95 * SCALE)), (round((x + .045) * SCALE), round(1.66 * SCALE)),
                 tuple(int(c * 0.72) for c in legs), 3)                                  # the fold of the trousers
    blob([(.13, .86), (.43, .86), (.46, 1.25), (.42, 1.48), (.33, 1.53), (.23, 1.53), (.14, 1.48), (.10, 1.25)], jacket)
    dark = tuple(max(1, int(c * 0.8)) for c in jacket)
    blob([(.10, 1.44), (.03, 1.10), (.07, .84), (.13, .84), (.12, 1.10), (.17, 1.40)], dark)
    blob([(.46, 1.44), (.53, 1.10), (.49, .84), (.43, .84), (.44, 1.10), (.39, 1.40)], dark)
    cv2.ellipse(img, (round(.28 * SCALE), round(.15 * SCALE)), (round(.075 * SCALE), round(.11 * SCALE)), 0, 0, 360, (40, 44, 52), -1)
    return img


class Room:
    """A classroom around the mat, like in the videos of the real car: rows of chairs and tables, white walls, people who
    stand around, and lamps. panels: (x0, y0, x1, y1, bottom, top, textures from large to small), meters."""

    CEILING = 2.6                # [m]
    LAMPS = 1.1                  # between two lamps [m]

    def __init__(self, mat, seed: int = 7):
        """Build everything around the mat (x0, y0, x1, y1) [m]."""
        rng = np.random.default_rng(seed)
        x0, y0, x1, y1 = mat
        self.panels = []

        def panel(ax, ay, bx, by, top, tex):
            """A thing that stands on the floor between two points."""
            sizes = [tex]
            for _ in range(3):                           # small copies for far away: thin legs do not flicker
                small = cv2.resize(sizes[-1], None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
                there = cv2.resize(sizes[-1].any(axis=2).astype(np.float32), small.shape[1::-1], interpolation=cv2.INTER_AREA)
                full = small / np.maximum(there, 1e-3)[..., None]
                sizes.append(np.where((there >= 0.4)[..., None], np.clip(full, 1, 255), 0).astype(np.uint8))
            self.panels.append((ax, ay, bx, by, 0.0, top, sizes, not tex.any(axis=2).all()))

        board = (.55, .80, .33, .72, (226, 230, 224))
        left, right, near, far = x0 - 3.2, x1 + 3.0, y0 - 5.0, y1 + 0.75
        panel(left, far, right, far, 2.6, _wall(rng, things=[(.70, .73, .11, .14, (228, 230, 226))]))
        panel(left, near, left, far, 2.6, _wall(rng))
        panel(right, far, right, near, 2.6, _wall(rng, things=[(.30, .42, .0, .78, (128, 140, 146))]))      # a door
        panel(right, near, left, near, 2.6, _wall(rng, things=[board, (.2, .42, .35, .70, (50, 46, 42))]))
        length = y1 - y0 + 3.6
        for x in (x0 - 0.85, x0 - 2.0):                  # left: two rows of chairs with tables behind them
            panel(x, y0 - 3.4, x, y0 - 3.4 + length, 0.86, _chairs(rng, length, False))
            panel(x - .40, y0 - 3.4, x - .40, y0 - 3.4 + length, 0.86, _chairs(rng, length, True))
            panel(x - .62, y0 - 3.4, x - .62, y0 - 3.4 + length, 0.75, _tables(rng, length))
        for x in (x1 + 1.2,):                            # right: one row
            panel(x + .40, y1 + .3, x + .40, y0 - 2.6, 0.86, _chairs(rng, y1 - y0 + 2.9, True))
            panel(x, y1 + .3, x, y0 - 2.6, 0.86, _chairs(rng, y1 - y0 + 2.9, False))
        panel(x1 + 2.4, y0 - 3.0, x0 - 0.4, y0 - 3.0, 0.75, _tables(rng, x1 - x0 + 2.8))
        jeans, black, beige = (112, 88, 66), (40, 38, 38), (104, 122, 134)
        white, brown, dark = (214, 222, 224), (52, 74, 98), (34, 34, 36)
        people = [(x1 + .55, y0 + .15, 0, jeans, dark, brown), (x1 + .70, y0 + .80, 0, black, (62, 52, 46), white),
                  (x0 - .30, y0 - 1.0, 1, black, dark, dark), (x0 + .55, y0 - 1.5, 1, beige, (58, 50, 44), brown),
                  (x0 - .55, y1 + .20, 0, jeans, (70, 64, 84), white)]
        for x, y, across, *clothes in people:
            tex = _person(*clothes)
            panel(x, y, x + .56 * across, y + .56 * (1 - across), 1.78, tex)
        angles = np.arange(BINS + 1) * 2 * math.pi / BINS
        self._dirs = np.cos(angles).astype(np.float32), np.sin(angles).astype(np.float32)

    def render(self, picture, x, y, heading, camera_height, azimuth_bins, tan_elevation):
        """Draw the panels into `picture` (uint8). azimuth_bins: direction of every pixel from the car's heading,
        in bins (float32); tan_elevation: tangent of its height angle. Returns where something was drawn."""
        dx, dy = self._dirs
        index = np.mod(np.rint(azimuth_bins + heading / (2 * math.pi) * BINS).astype(np.int32), BINS)
        # the directions of every column: from its first bin, this many
        first = index.min(axis=0)
        many = index.max(axis=0) - first
        around = many > BINS // 2                        # the column looks over the end of the numbers
        first[around], many[around] = 0, BINS
        hits = []
        for x0, y0, x1, y1, bottom, top, tex, holes in self.panels:
            ex, ey, px, py = x1 - x0, y1 - y0, x0 - x, y0 - y
            det = ex * dy - ey * dx
            with np.errstate(divide="ignore", invalid="ignore"):
                dist = (ex * py - ey * px) / det             # along the ray
                along = (dx * py - dy * px) / det            # 0..1 on the panel
            ok = (dist > 0.02) & (along >= 0) & (along <= 1)
            count = np.concatenate([[0], np.cumsum(ok)])
            columns = np.flatnonzero(count[np.minimum(first + many + 1, BINS + 1)] > count[first])
            if columns.size:
                hits.append((float(dist[ok].min()), columns[0], columns[-1] + 1, np.where(ok, dist, 0).astype(np.float32),
                             along.astype(np.float32), bottom, top, tex, holes))
        # near panels first: what is behind them is not drawn at all
        free = np.ones(index.shape, bool)
        for near, c0, c1, dist, along, bottom, top, tex, holes in sorted(hits, key=lambda h: h[0]):
            part, empty = index[:, c0:c1], free[:, c0:c1]
            d = dist[part]
            height = d * tan_elevation[:, c0:c1] + camera_height
            row, col = np.nonzero(empty & (d > 0) & (height >= bottom) & (height <= top))
            if not row.size:
                continue
            # about 140 pixels of the small picture for one meter at one meter
            t = tex[min(len(tex) - 1, max(0, int(round(math.log2(max(1.0, near * tex[0].shape[0] / (top - bottom) / 140))))))]
            th, tw = t.shape[:2]
            u = np.clip(along[part[row, col]] * tw, 0, tw - 1).astype(np.int32)
            v = np.clip((top - height[row, col]) / (top - bottom) * th, 0, th - 1).astype(np.int32)
            color = t[v, u]
            if holes:
                solid = color.any(axis=1)
                row, col, color = row[solid], col[solid], color[solid]
            picture[row, col + c0] = color
            free[row, col + c0] = False
        # above the walls: the ceiling with its lamps
        row, col = np.nonzero(free & (tan_elevation > 0.15))
        if row.size:
            far, where = (self.CEILING - camera_height) / tan_elevation[row, col], index[row, col]
            a, b = ((p + r[where] * far) / self.LAMPS % 1.0 - 0.5 for p, r in ((x, dx), (y, dy)))
            glow = np.exp(-(a * a + b * b) / 0.012)[:, None]
            picture[row, col] = np.array([176, 184, 178]) * (1 - glow) + 255 * glow
            free[row, col] = False
        return ~free
