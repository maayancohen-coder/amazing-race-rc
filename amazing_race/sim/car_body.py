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
# The real car, drawn from the videos in which another car is seen: a shiny jeep with dark windows that get narrower to the
# top, and on its roof the big grey box with the camera and the radio. Parts with a layer: higher ones are drawn over lower ones.
# More numbers at the end: how much shorter the top is at the back, at the front, and on each side.
LIGHTER, BUMPER, BOX, BOX_DARK = "lighter", (52, 50, 48), (98, 94, 90), (66, 62, 60)
_REAL_PARTS = [
    *((x - 0.0095, x + 0.0095, y - 0.003, y + 0.003, 0.0, 0.0185, DARK) for x in (0.0, 0.06) for y in (-0.0155, 0.0155)),
    (-0.019, 0.079, -0.0165, 0.0165, 0.008, 0.0250, PAINT, 1),
    (-0.0195, 0.0795, -0.0168, 0.0168, 0.006, 0.0095, BUMPER, 2),
    (-0.0192, 0.0792, -0.0167, 0.0167, 0.0232, 0.0246, LIGHTER, 2),           # the light on the edge of the paint
    (-0.014, 0.054, -0.0155, 0.0155, 0.025, 0.036, GLASS, 3, 0.006, 0.014, 0.003),
    (-0.009, 0.041, -0.0128, 0.0128, 0.036, 0.038, PAINT, 4),
    (-0.004, 0.038, -0.0160, 0.0160, 0.038, 0.056, BOX, 5),
    (-0.0043, -0.004, -0.0100, 0.0100, 0.043, 0.050, BOX_DARK, 6),
    (-0.0198, -0.0195, -0.0158, -0.0100, 0.015, 0.0205, RED, 6), (-0.0198, -0.0195, 0.0100, 0.0158, 0.015, 0.0205, RED, 6),
    (-0.0198, -0.0195, -0.0045, 0.0045, 0.0115, 0.0145, WHITE, 6),            # number plate
    (0.0795, 0.0798, -0.0155, -0.0095, 0.015, 0.020, WHITE, 6), (0.0795, 0.0798, 0.0095, 0.0155, 0.015, 0.020, WHITE, 6),
]
# corners of a box: bit 0 = x, bit 1 = y, bit 2 = z. Every side is listed counter-clockwise, seen from outside
_SIDES = np.array([[0, 4, 6, 2], [1, 3, 7, 5], [0, 1, 5, 4], [2, 6, 7, 3], [4, 5, 7, 6]])


def _corner(part, i):
    """Corner i of a part."""
    back, front, side = part[8:] if len(part) > 8 and i >> 2 else (0.0, 0.0, 0.0)
    x = part[1] - front if i & 1 else part[0] + back
    y = part[3] - side if i >> 1 & 1 else part[2] + side
    return [x, y, part[4 + (i >> 2)]]


@lru_cache(maxsize=2)
def car_points(real: bool = False) -> np.ndarray:
    """All the corners of the car in its own frame, (n, 3). real: the look of the real car."""
    return np.array([_corner(part, i) for part in (_REAL_PARTS if real else _PARTS) for i in range(8)])


class CarBody:
    """Another car, ready to be drawn: the corners of car_points() in the frame of the car that looks at it."""

    def __init__(self, points: np.ndarray, color: tuple, real: bool = False):
        """`color` = the paint (BGR)."""
        self.points, self.color, self.real = points, color, real
        self.middle = tuple(points[:, :2].mean(axis=0))

    def shadow(self) -> np.ndarray:
        """Four points on the ground: the area under the car, a little larger than the car."""
        body = self.points[8 * len(_WHEELS):8 * len(_WHEELS) + 4]            # its lower corners
        middle = body.mean(axis=0)
        ground = middle + (body[[0, 1, 3, 2]] - middle) * 1.12
        ground[:, 2] = self.points[:, 2].min()
        return ground

    def faces(self):
        """(layer, indexes of four corners, color) of every side. A higher layer is drawn over a lower one."""
        for n, part in enumerate(_REAL_PARTS if self.real else _PARTS):
            color = part[6] or self.color
            if color == LIGHTER:
                color = tuple(int(c + (255 - c) * 0.35) for c in self.color)
            for k, side in enumerate(_SIDES):
                if n < len(_WHEELS):                   # only the outer side of a wheel is in front of the body
                    layer = 3 if k == (3 if part[2] > 0 else 2) else 0
                elif self.real:
                    if part[1] - part[0] < 0.001 and k != (0 if part[0] < 0 else 1):
                        continue                       # lights and plate: only their outer side
                    if part[7] == 2 and k == 4:
                        continue                       # the top of a stripe is inside the body
                    layer = part[7]
                else:
                    layer = 1 if n == len(_WHEELS) else 2
                yield layer, side + 8 * n, color
