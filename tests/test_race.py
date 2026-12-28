"""Two cars in one world, and every rule of the race (NFR-7)."""

import math
import time

import numpy as np
import pytest

from amazing_race.api import Command, Observation
from amazing_race.race.driver_process import DriverError, DriverProcess
from amazing_race.race.heat import DT, Heat
from amazing_race.race.match import report, run_match
from amazing_race.race.rules import CarResult, heat_winner, match_winner
from amazing_race.sim.world import COLORS, World


class Fake:
    """A driver without a process: decide(frame number) gives the command, None = late, an exception = crash."""

    def __init__(self, decide):
        self.decide, self.seen = decide, []

    def reset(self):
        self.seen = []

    def ask(self, obs):
        self.seen.append(obs)

    def answer(self, seconds):
        command = self.decide(len(self.seen) - 1)
        if isinstance(command, Exception):
            raise command
        return command


class OnTheLine(Fake):
    """Follows the middle line of its car exactly. For the rules it does not matter how."""

    def __init__(self, speed):
        super().__init__(None)
        self.speed, self.car = speed, None

    def answer(self, seconds):
        from amazing_race.sim.autopilot import ground_truth_autopilot
        return Command(ground_truth_autopilot(self.car, lookahead=0.15)[0], self.speed)


def stop(_):
    return Command(50, 0)


def heat(*drivers, track="oval", **options):
    h = Heat(track, drivers, seed=1, **options)
    h.world.pictures = lambda: [np.zeros((4, 4, 3), np.uint8)] * len(drivers)       # these drivers do not look
    for driver, car in zip(drivers, h.world.cars):
        driver.car = car
    return h


def run(h):
    while h.step():
        pass
    h.close()
    return h.results


# ---------------------------------------------------------------------------------------------- who wins (no simulator)
def done(seconds, laps=3, penalties=0, best=5.0):
    return CarResult(laps, [best] * laps, seconds, seconds, 20.0, penalties)


def running(distance, error=None, laps=0):
    return CarResult(3, [5.0] * laps, None, 60.0, distance, error=error)


@pytest.mark.parametrize("a, b, winner", [
    (done(20), done(21), 0),
    (done(20, penalties=1), done(21), 1),                       # 23 s against 21 s
    (done(50), running(17), 0),
    (running(9), running(11), 1),                               # the time is over: who got farther
    (running(11, error="crash"), running(2), 1),                # a crash loses, also from far ahead
    (done(20), done(20), None),
])
def test_heat_winner(a, b, winner):
    assert heat_winner([a, b]) == winner


def test_match_winner():
    assert match_winner([[done(20), done(21)], [done(20), done(21)]]) == 0
    assert match_winner([[done(20), done(21)], [done(25), done(21)]]) == 1                    # 1:1, less time in total
    assert match_winner([[done(20), done(21)], [running(9, "crash"), done(60)]]) == 1         # 1:1, no crash
    assert match_winner([[done(20), done(21, best=4)], [done(21), done(20)]]) == 1            # the better lap
    assert match_winner([[done(20), done(20)], [done(20), done(20)]]) is None


# ---------------------------------------------------------------------------------------------- the world
def test_the_cars_start_apart_and_the_places_can_be_swapped():
    for front in (0, 1):
        cars = World("oval", cars=2, front=front).cars
        assert cars[front].state.x > cars[1 - front].state.x + 0.25


def behind(gap, side=0.0, speed=(0.4, 0.0)):
    """Car 0 is `gap` meters behind car 1."""
    world = World("oval", cars=2, seed=1)
    a, b = world.cars
    a.place(40)
    b.place(40 + round(gap / 0.005))
    b.car.state.y += side
    b.state.y += side
    a.car.state.speed, b.car.state.speed = speed
    return world


def test_the_other_car_is_in_the_picture():
    def blue(world):
        b, _, r = (c.astype(int) for c in np.moveaxis(world.cars[0].render(noise=False), 2, 0))
        return b > r + 80
    near, far = behind(0.2), behind(0.5)
    assert blue(near).sum() > 3 * blue(far).sum() > 100
    assert abs(np.nonzero(blue(far))[1].mean() - 320) < 25
    left = behind(0.3, side=0.07)
    assert np.nonzero(blue(left))[1].mean() < 260
    near.remove(1)
    assert blue(near).sum() == 0


def test_the_box_of_a_car_is_where_the_car_is_drawn():
    """The labels for YOLO come from here."""
    sim = behind(0.3, side=0.05).cars[0]
    empty = sim.render(noise=False)
    body = sim._things(sim.state.x, sim.state.y, sim.state.heading)[0]
    clean = np.zeros_like(empty)
    x1, y1, x2, y2 = sim.camera.draw_car(clean, body)
    ys, xs = np.nonzero(clean.any(axis=2))
    assert np.allclose([x1, y1, x2, y2], [xs.min(), ys.min(), xs.max(), ys.max()], atol=2)


def test_hit_from_behind():
    world = behind(0.16)
    contacts = []
    for _ in range(40):
        contacts.append(world.advance([(50, 40), (50, 0)], DT))
        assert world._overlap(-0.005) is None                             # never through the other car
    contacts = [c for c in contacts if c]
    assert len(contacts) == 1 and contacts[0].from_behind == 0            # pushing is one contact, not many


def test_side_by_side_is_nobodys_fault():
    world = behind(0.0, side=0.05, speed=(0.3, 0.3))
    contacts = [world.advance([(20, 30), (50, 30)], DT) for _ in range(30)]
    contacts = [c for c in contacts if c]
    assert contacts and contacts[0].from_behind is None
    assert math.dist((world.cars[0].state.x, world.cars[0].state.y), (world.cars[1].state.x, world.cars[1].state.y)) > 0.035


def test_the_cars_have_different_colors():
    assert COLORS[0] != COLORS[1]


# ---------------------------------------------------------------------------------------------- a heat
def test_time_trial_counts_laps_and_time():
    result, = run(heat(OnTheLine(50), laps=2))
    assert len(result.lap_times) == 2 and result.finish_time == pytest.approx(sum(result.lap_times))
    assert result.finish_time == pytest.approx(2 * 5.93 / 0.6, rel=0.08)          # length of the track / speed
    assert result.off_track == result.put_back == 0


def test_the_faster_car_wins_and_the_slower_one_may_finish():
    slow, fast = run(heat(OnTheLine(30), OnTheLine(45), laps=1, front=1))
    assert heat_winner([slow, fast]) == 1
    assert slow.finish_time > fast.finish_time and slow.contacts == 0


def test_the_heat_ends_when_the_time_is_over():
    result, = run(heat(OnTheLine(40), laps=None, time_limit=4))
    assert result.finish_time is None and result.drove_for == pytest.approx(4)
    assert 1.4 < result.distance < 2.0


def test_the_car_in_front_blocks_and_the_one_behind_gets_the_penalty():
    front, back = run(heat(OnTheLine(15), OnTheLine(60), laps=None, time_limit=6))
    assert back.penalties >= 1 and front.penalties == 0
    assert back.total_time == pytest.approx(6 + 3 * back.penalties)


def test_off_the_track_is_put_back_after_three_seconds():
    h = heat(Fake(lambda n: Command(50, 40)), laps=None, time_limit=30)           # straight on, also in the curve
    left = None
    while h.step():
        if left is None and h.world.cars[0].state.lane_departure:
            left = h.time
        if h.results[0].put_back:
            break
    state = h.world.cars[0].state
    assert left is not None and 2.9 <= h.time - left <= 3.1 and abs(state.offset) < 0.01


def test_standing_car_is_put_back_and_the_clock_runs():
    result, = run(heat(Fake(stop), laps=1, time_limit=7))
    assert result.put_back == 2 and result.drove_for == pytest.approx(7)


def test_a_car_that_points_the_wrong_way_is_put_back():
    driver = OnTheLine(30)
    h = heat(driver, laps=None, time_limit=4)
    car = h.world.cars[0]
    car.car.state.heading = car.state.heading = math.pi
    driver.answer = lambda s: Command(50, 10)
    run(h)
    assert car.state.rescues == 1 and math.cos(car.state.heading) > 0.9


def test_a_crash_is_a_dnf_and_the_other_car_goes_on():
    crash = Fake(lambda n: DriverError("Line 7: boom") if n == 10 else Command(50, 20))
    bad, good = run(heat(crash, OnTheLine(50), laps=1))
    assert bad.dnf and "Line 7" in bad.error and bad.drove_for == pytest.approx(10 * DT)
    assert good.finish_time is not None and heat_winner([bad, good]) == 1


def test_late_answers_keep_the_last_command():
    late = Fake(lambda n: Command(50, 30) if n == 0 else None)
    h = heat(late, laps=None, time_limit=2)
    result, = run(h)
    assert result.late_frames == 49 and result.distance > 0.5


def test_a_driver_gets_only_what_the_api_promises():
    driver = Fake(stop)
    run(heat(driver, laps=None, time_limit=0.2))
    assert vars(driver.seen[1]).keys() == {"image", "time", "dt", "opponents", "obstacles"}
    assert [round(o.time, 2) for o in driver.seen] == [0.0, 0.04, 0.08, 0.12, 0.16]


# ---------------------------------------------------------------------------------------------- with real processes
SLOW = """import time
from amazing_race.api import Command, Driver
class Slow(Driver):
    name = 'Slow'
    def step(self, obs):
        time.sleep(0.3)
        return Command(50, obs.time)
"""


def test_a_late_driver_gets_no_new_picture_until_it_answers(tmp_path):
    path = tmp_path / "slow.py"
    path.write_text(SLOW, encoding="utf-8")
    picture = np.zeros((4, 4, 3), np.uint8)
    with DriverProcess(path) as driver:
        driver.start()
        assert driver.ask(Observation(picture, 1.0, DT)) is True
        assert driver.answer(0.02) is None
        assert driver.ask(Observation(picture, 2.0, DT)) is False
        assert driver.answer(5).speed == 1.0                    # of the first picture
        driver.reset()


def test_a_hanging_driver_is_out_after_two_seconds(tmp_path):
    path = tmp_path / "hang.py"
    path.write_text(SLOW.replace("time.sleep(0.3)", "time.sleep(60)"), encoding="utf-8")
    with DriverProcess(path) as driver:
        driver.start()
        driver.ask(Observation(np.zeros((4, 4, 3), np.uint8), 0.0, DT))
        start = time.monotonic()
        with pytest.raises(DriverError, match="did not answer"):
            while time.monotonic() - start < 10:
                driver.answer(0.05)
        assert 1.8 < time.monotonic() - start < 4 and not driver.running


def test_the_same_match_twice_gives_the_same_result():
    """Two heats with two real drivers (NFR-3). No limit for an answer, so that a slow test machine changes nothing."""
    files = ["drivers/ex4_driver.py", "drivers/template_driver.py"]
    options = {"track": "oval", "laps": 1, "time_limit": 12, "seed": 3, "answer_limit": 1.9}
    first, second = run_match(files, **options), run_match(files, **options)
    assert first == second
    names, heats, winner = first
    assert names == ["Ex4 lane follower", "Template"] and len(heats) == 2
    assert "Heat 2" in report(*first)
