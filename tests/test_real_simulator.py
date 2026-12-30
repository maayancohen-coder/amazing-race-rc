"""The realistic simulator (sim/real_car.py, docs/real-simulator.md) keeps the numbers measured on the real car."""

import math

import numpy as np
import pytest

from amazing_race.sim import real_car
from amazing_race.sim.camera import FisheyeCamera
from amazing_race.sim.car import CarState
from amazing_race.sim.config import real_car_config
from amazing_race.sim.real_car import RealCarMotion, frame_interval, steady_speed
from amazing_race.sim.simulator import Simulator
from amazing_race.sim.track import Track


def drive(wheel, speed, seconds):
    motion, st = RealCarMotion(np.random.default_rng(0), vary=False), CarState(0.0, 0.0, 0.0)
    motion.link.steer_right_range = 0x50              # full right = byte 0xC0, where the circle was measured
    distance = turned = 0.0
    for _ in range(int(seconds / 0.04)):
        x, y, heading = st.x, st.y, st.heading
        motion.command(wheel, speed)
        motion.move(st, 0.04)
        distance += math.hypot(st.x - x, st.y - y)
        turned += math.remainder(st.heading - heading, 2 * math.pi)
    return st, distance, turned


def test_slow_turning_circles_are_the_measured_ones():
    """12 real drives of 27 and 28.12: about 9 [1/m] at full lock on both sides, when the car is slow."""
    for wheel in (100, 0):
        _, distance, turned = drive(wheel, 20, 10)
        assert 6.0 < abs(turned) / distance < 9.3
        assert (turned < 0) == (wheel == 100)                # left = counter-clockwise = positive


def test_a_fast_car_turns_wider():
    def curve(speed):
        motion, st = RealCarMotion(np.random.default_rng(0), vary=False), CarState(0.0, 0.0, 0.0, speed=speed)
        motion.command(100, 40)
        for _ in range(8):                                   # until the wheels have turned
            st.speed = speed
            motion.move(st, 0.04)
        return motion.curve
    assert curve(0.5) < 0.75 * curve(0.05)


def test_the_motor_is_weak_in_curves():
    assert 0.14 < steady_speed(22, 0) < 0.20
    assert steady_speed(22, 8.5) < 0.5 * steady_speed(22, 0)
    assert steady_speed(28, 0) == pytest.approx(0.32, abs=0.04)
    assert steady_speed(5, 0) == 0 and steady_speed(-20, 0) < 0


def test_the_speed_is_the_one_of_the_real_drives():
    """The sum of all: half throttle of the class is 5 - 17 cm/s in the middle of the real drives, not 20 - 25 like before."""
    _, distance, _ = drive(75, 30, 10)
    assert 0.05 < distance / 10 < 0.20


def test_both_cars_of_a_race_have_the_same_battery():
    from amazing_race.sim.world import World
    a, b = World("class_mat", None, 2, real=True).cars
    assert a.car.real.battery == b.car.real.battery


def test_camera_horizon_and_projection_agree():
    cam = FisheyeCamera(real_car_config(seed=0).camera)
    u, v, _ = cam.project(100.0, 0.0, 0.0)                    # a point on the floor very far straight ahead
    assert v == pytest.approx(209, abs=3)                     # the horizon row measured in the videos
    # a pixel's floor point projects back to the same pixel
    row, col = 300, 200
    u, v, _ = cam.project(cam.ground_fwd[row, col], cam.ground_left[row, col], 0.0)
    assert u == pytest.approx(col + 0.5, abs=0.6) and v == pytest.approx(row + 0.5, abs=0.6)


def test_frames_arrive_like_on_the_real_wifi():
    rng = np.random.default_rng(0)
    dt = np.array([frame_interval(rng) for _ in range(4000)])
    assert 22 < 1 / dt.mean() < 27 and 0.028 < np.median(dt) < 0.036 and dt.max() < 0.24


def test_the_picture_is_as_old_as_the_real_delay():
    cfg = real_car_config(seed=0, vary=False)
    sim = Simulator("class_mat", style="class_mat", config=cfg)
    for _ in range(40):
        sim.step(50, 40, 0.03)
    x, y, heading, _ = sim._pose_at(sim.state.time - cfg.camera.delay)
    behind = math.hypot(sim.state.x - x, sim.state.y - y)
    assert behind == pytest.approx(sim.state.speed_mps * cfg.camera.delay, rel=0.25)


def test_no_command_for_half_a_second_stops_the_car():
    sim = Simulator("class_mat", style="class_mat", config=real_car_config(seed=0, vary=False))
    for _ in range(40):
        sim.step(50, 40, 0.04)
    assert sim.state.speed_mps > 0.2
    sim.step(50, 40, 2.5)                                     # the video froze: CarLink's timeout
    assert sim.state.speed_mps < 0.02


def test_class_mat_has_its_real_size():
    track = Track.load("class_mat")
    x0, y0, x1, y1 = track.mat
    assert (x1 - x0, y1 - y0) == pytest.approx((0.70, 1.00))
    assert 2.9 < track.length < 3.3
    # the hairpins are tighter than the car can turn on the middle line: it must use the width of the road
    assert track.min_radius() < 1 / real_car.curvature(0xC0)


def test_class_mat_lines_are_the_ones_in_the_photo():
    """The solid lines used for lane departures lie on the ink of the photo that the camera sees."""
    sim = Simulator("class_mat", style="class_mat", config=real_car_config(seed=0))
    x0, y1, ppm = sim.origin
    dark = sim.texture.max(axis=2) < 120
    for line in sim.track.boundaries:
        px, py = ((line[:, 0] - x0) * ppm).astype(int), ((y1 - line[:, 1]) * ppm).astype(int)
        near = [dark[y - 4:y + 5, x - 4:x + 5].any() for x, y in zip(px, py)]
        assert np.mean(near) > 0.97


def test_same_seed_same_run():
    def run(seed):
        sim = Simulator("class_mat", style="class_mat", config=real_car_config(seed=seed))
        for _ in range(25):
            image, state = sim.step(60, 30, sim.frame_interval())
        return image, state.time
    (a, ta), (b, tb), (c, _) = run(3), run(3), run(4)
    assert ta == tb and np.array_equal(a, b) and not np.array_equal(a, c)
