"""YOLO in the race (FR-25, FR-26, FR-46), and the driver that uses it (FR-9)."""

import numpy as np
import pytest

from amazing_race.api import Command
from amazing_race.race.heat import Heat
from amazing_race.race.match import run_match
from amazing_race.sim.world import World
from amazing_race.vision.detector import Detector, _keep_best


@pytest.fixture(scope="module")
def detector():
    return Detector()


def scene(track="wavy", gap=0.35):
    """Car 0 looks at car 1. `wavy` was not used in the training."""
    world = World(track, cars=2, seed=1)
    world.cars[0].place(100)
    world.cars[1].place(100 + round(gap / world.track.SPACING))
    return world


def test_the_same_thing_is_reported_once():
    boxes = np.array([[100, 50, 40, 30], [103, 51, 40, 30], [200, 50, 40, 30]], np.float32)
    assert sorted(_keep_best(boxes, np.array([0.7, 0.9, 0.5]))) == [1, 2]
    assert _keep_best(np.zeros((0, 4), np.float32), np.zeros(0)) == []


@pytest.mark.parametrize("gap", [0.15, 0.3, 0.5])
def test_finds_the_other_car_where_it_is(detector, gap):
    world = scene(gap=gap)
    picture = world.pictures()[0]
    opponents, obstacles = detector.detect(picture)
    assert len(opponents) == 1 and not obstacles
    car = world.cars[0]
    body = car._things(car.state.x, car.state.y, car.state.heading)[0]
    truth = car.camera.draw_car(np.zeros_like(picture), body)
    box = opponents[0]
    assert np.allclose([box.x1, box.y1, box.x2, box.y2], truth, atol=6)


def test_nothing_on_an_empty_road(detector):
    world = World("serpentine", seed=1)
    n = len(world.track.centerline)
    for at in range(0, n, n // 12):
        world.cars[0].place(at)
        assert detector.detect(world.pictures()[0]) == ([], [])


def test_finds_obstacles(detector):
    world = World("slalom", seed=1)
    ob = world.track.obstacles[0]
    world.cars[0].place(world.track.locate(ob.x, ob.y).index - 60)
    opponents, obstacles = detector.detect(world.pictures()[0])
    assert not opponents and len(obstacles) >= 1 and obstacles[0].width > 25


def test_the_drivers_get_the_boxes(detector):
    class Looks:
        def reset(self):
            self.seen = []

        def ask(self, obs):
            self.seen.append(obs)

        def answer(self, seconds):
            return Command(50, 0)

    drivers = [Looks(), Looks()]
    heat = Heat("oval", drivers, laps=1, front=1, seed=1, detector=detector)
    for _ in range(3):
        heat.step()
    heat.close()
    assert all(len(o.opponents) == 1 for o in drivers[0].seen)            # car 0 starts behind
    assert all(o.opponents == [] for o in drivers[1].seen)


def test_racer_goes_around_all_obstacles():
    """On a track that YOLO did not see in training, only with the picture and the boxes."""
    _, heats, _ = run_match(["drivers/racer_driver.py"], "slalom", laps=1, time_limit=40, seed=1, answer_limit=1.9)
    result = heats[0][0]
    assert result.finish_time is not None
    assert result.obstacles_hit == result.off_track == result.put_back == 0


def test_racer_overtakes_a_slower_car():
    names, heats, winner = run_match(["drivers/racer_driver.py", "drivers/template_driver.py"], "oval", laps=1, time_limit=30,
                                     seed=1, answer_limit=1.9)
    assert names[winner] == "Racer"
    assert all(h[0].penalties == 0 for h in heats)
