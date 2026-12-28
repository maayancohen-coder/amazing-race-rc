"""An autopilot that knows the true position (from Ex4 sim/run_sim.py). Only for testing the simulator, never a driver."""

import math

import numpy as np

from amazing_race.sim.simulator import Simulator


def ground_truth_autopilot(sim: Simulator, lookahead: float = 0.25, base_speed: float = 60.0, side: float = 0.0):
    """Pure-pursuit on the true middle line, or `side` meters to the left of it. Returns (wheel, speed) in %."""
    track, st, car_cfg = sim.track, sim.state, sim.cfg.car
    i = track.locate(st.x, st.y, hint=sim._index).index
    j = (i + int(lookahead / track.SPACING)) % len(track.centerline)
    tx, ty = track.centerline[j] + side * track.normal_left[j]
    dx, dy = tx - st.x, ty - st.y
    c, s = math.cos(st.heading), math.sin(st.heading)
    fwd, left = dx * c + dy * s, -dx * s + dy * c
    curvature = 2 * left / max(fwd ** 2 + left ** 2, 1e-6)
    steer = math.atan(curvature * car_cfg.wheelbase)
    wheel = 50.0 - math.degrees(steer) / car_cfg.max_steer * 50.0

    ahead = track.curvature[[(i + k) % len(track.centerline) for k in range(0, 120, 10)]]
    sharpness = min(1.0, float(np.abs(ahead).max()) * 0.2)   # 0 on straights, 1 at radius 0.2 m
    speed = base_speed * (1.0 - 0.45 * sharpness)
    return wheel, speed
