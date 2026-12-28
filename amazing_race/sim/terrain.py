"""Hills: the height of the ground, how steep it is, and what the camera sees on a road that is not flat.

A hill is a smooth bump on the road (a cosine), given in the track file by its place, length and height. Next to the
road the ground goes back down to the floor.

The camera follows the ray of every pixel until it meets the ground. This is done for a few pixels only (GRID). Between
them 1 / distance is interpolated: on a flat road it changes in a straight line from row to row, so nothing is lost.
"""

import math

import cv2
import numpy as np

CELL = 0.01                      # one point of the height map [m]
SHOULDER = 0.02                  # the hill is as high as the road until here, next to the boundary line [m]
GRID = (8, 3)                    # the ray of every 8th column and every 3rd row is followed [px]
NEAREST, FARTHEST = 0.03, 3.0    # the part of the ray that is checked [m]
STEPS = 32
MAX_GRADE_SEEN = 0.45            # rays that go up more steeply than this never meet a hill


class Terrain:
    """The height of the ground everywhere on a track with hills."""

    def __init__(self, track):
        """Make the height map from the hills of the track."""
        self.profile = height_profile(len(track.centerline), track.SPACING, track.hills)
        half = track.width / 2 + SHOULDER
        edge = track.width * track.MIN_CLEARANCE / 0.30 / 2      # half of the way to the next part of the road
        low, high = track.centerline.min(axis=0) - edge - 0.05, track.centerline.max(axis=0) + edge + 0.05
        w, h = np.ceil((high - low) / CELL).astype(int) + 1
        self.x0, self.y0 = float(low[0]), float(low[1])
        # for every cell: the nearest point of the middle line and the distance to it
        cells = np.stack(np.meshgrid(self.x0 + np.arange(w) * CELL, self.y0 + np.arange(h) * CELL), axis=-1)
        nearest = np.zeros((h, w), int)
        for row in range(h):
            d = ((cells[row][:, None] - track.centerline[None, ::2]) ** 2).sum(axis=2)
            nearest[row] = d.argmin(axis=1) * 2
        away = np.linalg.norm(cells - track.centerline[nearest], axis=2)
        down = np.clip((away - half) / (edge - half), 0, 1)
        height = self.profile[nearest] * (0.5 + 0.5 * np.cos(np.pi * down))
        self.height = cv2.GaussianBlur(height.astype(np.float32), (5, 5), 0)

    def heights(self, x, y):
        """The height of the ground at many places [m] (2-D arrays, float32)."""
        return cv2.remap(self.height, (x - self.x0) * (1 / CELL), (y - self.y0) * (1 / CELL), cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=0)

    def height_at(self, x: float, y: float) -> float:
        """The height of the ground at one place [m]."""
        col, row = (x - self.x0) / CELL, (y - self.y0) / CELL
        i, j = math.floor(col), math.floor(row)
        h, w = self.height.shape
        if not (0 <= i < w - 1 and 0 <= j < h - 1):
            return 0.0
        u, v, z = col - i, row - j, self.height
        return float((z[j, i] * (1 - u) + z[j, i + 1] * u) * (1 - v) + (z[j + 1, i] * (1 - u) + z[j + 1, i + 1] * u) * v)

    def grade(self, x: float, y: float, heading: float) -> float:
        """How steep the ground is in the direction `heading`: 0.08 = 8 cm up on every meter; negative = down."""
        c, s, d = math.cos(heading), math.sin(heading), 0.02
        return (self.height_at(x + d * c, y + d * s) - self.height_at(x - d * c, y - d * s)) / (2 * d)


def height_profile(count: int, spacing: float, hills) -> np.ndarray:
    """The height of the road at every point of the middle line [m]."""
    length = count * spacing
    s = np.arange(count) * spacing
    total = np.zeros(count)
    for hill in hills:
        from_top = np.abs((s - hill["at"] * length + length / 2) % length - length / 2)
        inside = from_top < hill["length"] / 2
        total += inside * hill["height"] * (0.5 + 0.5 * np.cos(2 * np.pi * from_top / hill["length"]))
    return total


class HillView:
    """The rays of one camera, prepared once; look() gives what they meet from one position."""

    def __init__(self, camera):
        """`camera` = a FisheyeCamera."""
        self.cfg = camera.cfg
        tan = np.tan(np.clip(camera.elevation, -1.5, 1.5))
        flat = np.cos(np.clip(camera.elevation, -1.5, 1.5))
        self.seen = ~camera.outside_lens
        rows = np.flatnonzero((self.seen & (tan < MAX_GRADE_SEEN)).any(axis=1))
        self.top = int(rows[0]) // GRID[1] * GRID[1]                         # nothing above this row can be ground
        # below this row there is ground in every pixel, also on the steepest hill: no need to draw the room
        self.room_rows = int(np.flatnonzero((self.seen & (tan > -0.35)).any(axis=1))[-1]) + 1
        self.steps = np.geomspace(NEAREST, FARTHEST, STEPS).astype(np.float32)
        h, w = camera.elevation.shape
        cols = np.unique(np.minimum(np.arange(0, w + GRID[0], GRID[0]), w - 1))
        rows = np.unique(np.minimum(np.arange(self.top, h + GRID[1], GRID[1]), h - 1))
        pick = np.ix_(rows, cols)                                            # the direction of these rays, length 1:
        self.fwd = (flat * np.cos(camera.azimuth))[pick].astype(np.float32)
        self.left = (flat * np.sin(camera.azimuth))[pick].astype(np.float32)
        self.up = np.sin(camera.elevation)[pick].astype(np.float32)
        u, v = np.meshgrid(np.interp(np.arange(w), cols, np.arange(len(cols))),
                           np.interp(np.arange(self.top, h), rows, np.arange(len(rows))))
        self.fine = cv2.convertMaps(u.astype(np.float32), v.astype(np.float32), cv2.CV_16SC2)

    def look(self, terrain, x, y, heading):
        """From a car at (x, y): (inverse distance, side x, side y) of every pixel below self.top, and the slope [rad]."""
        x, y = float(x), float(y)            # not NumPy numbers: they would turn all the pictures into float64
        slope = math.atan(terrain.grade(x, y, heading))
        a, b = math.cos(slope), math.sin(slope)
        c, s = math.cos(heading), math.sin(heading)
        lift = self.cfg.height_above_ground
        reach = self.cfg.forward_offset * a - lift * b
        eye = x + reach * c, y + reach * s, terrain.height_at(x, y) + self.cfg.forward_offset * b + lift * a

        ahead, rise = self.fwd * a - self.up * b, self.fwd * b + self.up * a
        size = np.maximum(np.sqrt(ahead * ahead + self.left * self.left), 1e-4)
        dx, dy, tan = (ahead * c - self.left * s) / size, (ahead * s + self.left * c) / size, rise / size
        steps = self.steps[:, None]
        flat = dx.ravel(), dy.ravel(), tan.ravel()
        gap = eye[2] + steps * flat[2] - terrain.heights(eye[0] + steps * flat[0], eye[1] + steps * flat[1])
        below = gap < 0
        first = below.argmax(axis=0)
        pick = np.arange(first.size)
        met = below[first, pick]
        g1, d1 = gap[first, pick], self.steps[first]
        before = np.maximum(first - 1, 0)
        g0, d0 = gap[before, pick], self.steps[before]
        inverse = np.where(first > 0,
                           # between two steps the gap / distance is a straight line in 1 / distance
                           (1 / d0 * (-g1 / d1) + 1 / d1 * (g0 / d0)) / np.maximum(g0 / d0 - g1 / d1, 1e-9), 0)
        close = -flat[2] / max(lift, 1e-3)                        # nearer than the first step: the road is flat there
        inverse = np.where(met & (first == 0), np.maximum(close, 1 / NEAREST), inverse)
        # rays that meet nothing: how far they are from the ground at the far end, so that the edge is smooth
        inverse = np.where(met, inverse, -gap[-1] / FARTHEST / lift).reshape(dx.shape).astype(np.float32)
        inverse, dx, dy = (cv2.remap(a, *self.fine, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                           for a in (inverse, dx, dy))
        return inverse, dx, dy, eye, slope
