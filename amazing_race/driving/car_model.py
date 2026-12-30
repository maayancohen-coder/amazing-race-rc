"""What the Ex4 driver believes about its car: the numbers that it was written and tuned with.

They are a copy, on purpose. The simulator (sim/real_car.py) was measured again later and moves differently; the driver has
to stay the program that drives the real car in Ex4.
"""

import math

import numpy as np

from amazing_race.sim.real_car import CAMERA_HEIGHT, LENS       # the camera is the same

# steering byte -> curvature of the rear axle's path [1/m], + = right. Straight at 0x70 (112).
_BYTES = [1, 32, 64, 90, 112, 125, 135, 155, 165, 175, 192, 207]
_CURVE = [-6.14, -5.40, -4.46, -2.29, 0.0, 0.86, 1.71, 4.71, 5.71, 6.86, 8.71, 9.50]


def curvature(steer_byte: float) -> float:
    """The measured curvature [1/m] at this steering byte."""
    return float(np.interp(steer_byte, _BYTES, _CURVE))


# speed = K * (throttle - T0 - C * |curvature|) ^ P, throttle = byte - 0x80. The motor is weak: in a tight curve the
# scrubbing wheels take most of its force, so the same throttle that gives 10 cm/s on a straight gives 2 cm/s there.
K, T0, C, P = 0.0001863, 8.35, 0.388, 2.571
MEASURED_THROTTLE = 28.0         # highest throttle ever recorded; above it the line is continued straight ...
TOP_SPEED = 1.2                  # ... up to this [m/s] (a guess: never measured)
TAU_UP, TAU_DOWN = 0.32, 0.40    # how fast the speed follows [s]
SERVO_TAU = 0.05                 # how fast the front wheels turn [s]


def steady_speed(throttle: float, curve: float) -> float:
    """Speed after a while at this throttle (byte - 0x80, negative = reverse) and curvature [1/m]."""
    force = abs(throttle) - T0 - C * abs(curve)
    if force <= 0:
        return 0.0
    limit = MEASURED_THROTTLE - T0
    if force <= limit:
        speed = K * force ** P
    else:
        speed = K * limit ** P * (1 + P * (force - limit) / limit)
    return math.copysign(min(speed, TOP_SPEED), throttle)
