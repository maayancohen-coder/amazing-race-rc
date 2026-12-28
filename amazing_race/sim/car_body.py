"""The shape of a car, as another car sees it: a body, a cabin, four wheels and lights.

Car frame: the middle of the rear axle is (0, 0), x = forward, y = left, z = up [m].
"""

from functools import lru_cache

import numpy as np

DARK, GLASS, RED, WHITE = (28, 28, 30), (70, 60, 50), (40, 40, 235), (225, 240, 245)
PAINT = None                     # the color of this car

# (from x, to x, from y, to y, from z, to z, color)
_WHEELS = [(x - 0.011, x + 0.011, y - 0.004, y + 0.004, 0.0, 0.022, DARK)
           for x in (0.0, 0.06) for y in (-0.016, 0.016)]
_PARTS = [
    *_WHEELS,
    (-0.019, 0.079, -0.0165, 0.0165, 0.008, 0.024, PAINT),        # body
    (0.002, 0.048, -0.013, 0.013, 0.024, 0.036, GLASS),           # cabin
    (0.006, 0.042, -0.0125, 0.0125, 0.036, 0.039, PAINT),         # roof
    (-0.0195, -0.019, -0.0150, -0.0085, 0.015, 0.021, RED),       # rear lights
    (-0.0195, -0.019, 0.0085, 0.0150, 0.015, 0.021, RED),
    (0.079, 0.0795, -0.0150, -0.0085, 0.015, 0.021, WHITE),       # front lights
    (0.079, 0.0795, 0.0085, 0.0150, 0.015, 0.021, WHITE),
]
# corners of a box: bit 0 = x, bit 1 = y, bit 2 = z. Every side is listed counter-clockwise, seen from outside
_SIDES = np.array([[0, 4, 6, 2], [1, 3, 7, 5], [0, 1, 5, 4], [2, 6, 7, 3], [4, 5, 7, 6]])


@lru_cache(maxsize=1)
def car_points() -> np.ndarray:
    """All the corners of the car in its own frame, (n, 3)."""
    return np.array([[part[0 + (i & 1)], part[2 + (i >> 1 & 1)], part[4 + (i >> 2)]]
                     for part in _PARTS for i in range(8)])


class CarBody:
    """Another car, ready to be drawn: the corners of car_points() in the frame of the car that looks at it."""

    def __init__(self, points: np.ndarray, color: tuple):
        """`color` = the paint (BGR)."""
        self.points, self.color = points, color
        self.middle = tuple(points[:, :2].mean(axis=0))

    def faces(self):
        """(layer, indexes of four corners, color) of every side. A higher layer is drawn over a lower one."""
        for n, part in enumerate(_PARTS):
            for k, side in enumerate(_SIDES):
                if n < len(_WHEELS):                   # only the outer side of a wheel is in front of the body
                    layer = 3 if k == (3 if part[2] > 0 else 2) else 0
                else:
                    layer = 1 if n == len(_WHEELS) else 2
                yield layer, side + 8 * n, part[6] or self.color
