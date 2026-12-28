"""Hills, obstacles and levels: the tracks are possible for the car, and the simulator treats them right."""

import numpy as np
import pytest

from amazing_race.driving.controller import Controller
from amazing_race.driving.lane_detector import LaneDetector
from amazing_race.sim.autopilot import ground_truth_autopilot
from amazing_race.sim.config import CameraConfig, SimConfig, real_car_config
from amazing_race.sim.simulator import Simulator
from amazing_race.sim.terrain import Terrain
from amazing_race.sim.track import LEVELS, OBSTACLES_FROM_LEVEL, Track

ALL = Track.available()
HILLY = [n for n in ALL if Track.load(n).hills]
WITH_OBSTACLES = [n for n in ALL if Track.load(n).level >= OBSTACLES_FROM_LEVEL and Track.load(n).obstacles]
DT = 0.04


def put(sim, at):
    """The car on the middle line at this part of the lap."""
    i = int(at * len(sim.track.centerline))
    x, y = sim.track.centerline[i]
    for state in (sim.state, sim.car.state):
        state.x, state.y, state.heading = float(x), float(y), float(sim.track.heading[i])
    sim._index = i


# ------------------------------------------------------------------------------------------------- the tracks
def test_every_level_has_tracks():
    levels = Track.by_level()
    assert set(levels) == set(LEVELS) and all(levels.values()) and len(ALL) >= 8


def test_easy_tracks_are_flat_and_empty():
    for name in Track.by_level()[1]:
        sim = Simulator(name)
        assert sim.terrain is None and not sim.track.obstacles


@pytest.mark.parametrize("name", HILLY)
def test_hills_are_not_too_steep(name):
    assert 0.03 < Track.load(name).steepest <= Track.MAX_GRADE


@pytest.mark.parametrize("name", WITH_OBSTACLES)
def test_there_is_room_to_pass_every_obstacle(name):
    track = Track.load(name)
    for ob in track.obstacles:
        offset = track.locate(ob.x, ob.y).offset
        assert track.width / 2 + abs(offset) - ob.size / 2 >= Track.MIN_PASSAGE
    x, y, _ = track.start_pose()
    assert all(np.hypot(ob.x - x, ob.y - y) > 0.25 for ob in track.obstacles)


# ------------------------------------------------------------------------------------------------- driving
@pytest.mark.parametrize("name", HILLY)
def test_the_ex4_driver_finishes_a_lap_over_the_hills(name):
    """Only with the camera picture, and without leaving the track."""
    sim = Simulator(name, obstacles=False, config=SimConfig(seed=1, camera=CameraConfig(noise_seed=1)))
    detector, controller = LaneDetector(), Controller()
    frame, state = sim.reset()
    while state.lap < 1 and state.time < 30:
        command = controller.step(detector.detect(frame), DT)
        frame, state = sim.step(command.wheel, command.speed, DT)
    assert state.lap == 1 and state.departures == 0


@pytest.mark.parametrize("name", WITH_OBSTACLES)
def test_a_lap_around_the_obstacles_is_possible(name, monkeypatch):
    """With an autopilot that knows where they are, and goes to the other side of each one."""
    sim = Simulator(name)
    monkeypatch.setattr(sim, "_picture", lambda: None)         # not needed here, and much faster
    state, n = sim.state, len(sim.track.centerline)
    places = [sim.track.locate(ob.x, ob.y) for ob in sim.track.obstacles]
    side = 0.0
    while state.lap < 1 and state.time < 60:
        near = [p for p in places if (p.index - sim._index + 20) % n * sim.track.SPACING < 0.7]
        goal = 0.0
        if near:
            goal = -np.copysign(max(0.0, 0.065 - abs(near[0].offset)), near[0].offset)
        side += np.clip(goal - side, -0.01, 0.01)
        wheel, speed = ground_truth_autopilot(sim, lookahead=0.15, base_speed=35, side=side)
        sim.step(wheel, speed, DT)
    assert state.lap == 1 and state.collisions == 0 and state.departures == 0


def test_an_obstacle_stops_the_car_and_it_can_drive_back():
    sim = Simulator("slalom")
    put(sim, 0.06)
    for _ in range(100):
        wheel, speed = ground_truth_autopilot(sim)
        _, state = sim.step(wheel, speed, DT)
    assert state.collision and state.collisions == 1 and state.speed_mps == 0
    x, y = state.x, state.y
    for _ in range(25):
        sim.step(50, -40, DT)
    assert np.hypot(state.x - x, state.y - y) > 0.1 and not state.collision


# ------------------------------------------------------------------------------------------------- physics
def test_slower_up_faster_down():
    def speed_after_half_a_second(at):
        sim = Simulator("hill")
        put(sim, at)
        sim.car.state.speed = 0.36
        for _ in range(12):
            sim.step(50, 30, DT)
        return sim.state.speed_mps
    up, down = speed_after_half_a_second(0.11), speed_after_half_a_second(0.21)
    assert up < 0.30 and down > 0.42


def test_the_steepest_hill_needs_more_than_speed_16():
    """What docs/DRIVER_API.md tells the students."""
    def moves(speed):
        sim = Simulator("two_hills", obstacles=False)
        put(sim, 0.097)
        assert sim.terrain.grade(sim.state.x, sim.state.y, sim.state.heading) > 0.075
        for _ in range(12):
            sim.step(50, speed, DT)
        return sim.state.speed_mps
    assert moves(12) < 0 < moves(20)


# ------------------------------------------------------------------------------------------------- the picture
def test_without_height_the_hill_picture_is_the_flat_picture():
    sim = Simulator("oval")
    st = sim.state
    flat = sim.render(noise=False)
    hills = sim.camera.render_hills(sim.texture, sim.origin, sim.floor_color, Terrain(sim.track), st.x, st.y, st.heading)
    assert np.abs(flat.astype(int) - hills).mean() < 0.1


def test_a_hill_hides_an_obstacle_behind_it():
    def orange(height):
        sim = Simulator("hill", obstacles=True)
        sim.track.obstacles = [sim.track._make_obstacle({"at": 0.27, "size": 0.04})]
        sim.terrain.height *= height
        put(sim, 0.10)
        b, g, r = (c.astype(int) for c in np.moveaxis(sim.render(noise=False), 2, 0))
        return int(((r > 150) & (b < 40)).sum())
    assert orange(0.0) > 20 and orange(1.6) == 0


def test_the_real_car_has_no_hills():
    with pytest.raises(ValueError, match="never measured"):
        Simulator("hill", config=real_car_config(1))
