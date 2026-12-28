"""One heat: the world, the drivers and the rules, one step of simulated time after the other.

    heat = Heat("oval", drivers, laps=3)
    while heat.step():
        show(heat.pictures, heat.world, heat.results)
    winner = heat_winner(heat.results)
"""

import math
import time
from concurrent.futures import ThreadPoolExecutor

from amazing_race.api import Command, Observation
from amazing_race.race.driver_process import ANSWER_SECONDS, DriverError
from amazing_race.race.rules import CarResult
from amazing_race.sim.world import World

DT = 1 / 25                      # one step [simulated s]
ANSWER_LIMIT = 0.040             # what a driver has for one frame [real s] (FR-15)
PUT_BACK_AFTER = 3.0             # off the track, standing, or pointing the wrong way [simulated s] (FR-33)
STANDING = 0.005                 # slower than this is standing [m/s]


class Heat:
    """A race from the start to the end. The drivers are started DriverProcess objects, one for every car."""

    def __init__(self, track: str, drivers, laps: int = 3, time_limit: float = 120.0, style: str = None,
                 front: int = 0, seed: int = None, answer_limit: float = ANSWER_LIMIT, detector=None):
        """front: the car that starts in front. laps None = drive until the time is over (time trial).
        detector: a vision.Detector; None = the drivers get empty lists."""
        self.world = self._make_world(track, style, len(drivers), front, seed)
        self.drivers = drivers
        self.laps, self.time_limit, self.answer_limit = laps, time_limit, answer_limit
        self.results = [CarResult(laps) for _ in drivers]
        self.commands = [Command() for _ in drivers]
        self.driving = [True] * len(drivers)
        self.frame, self.time = 0, 0.0                # time: simulated, since the start [s]
        self._stuck = [0.0] * len(drivers)            # how long the car is off the track or standing [s]
        self._index = [c._index for c in self.world.cars]
        n, spacing = len(self.world.track.centerline), self.world.track.SPACING
        for result, i in zip(self.results, self._index):
            result.distance = (i - n if i > n / 2 else i) * spacing       # the car behind starts before the line
        self.pictures = self.world.pictures()
        self.detector = detector
        self._yolo = ThreadPoolExecutor(len(drivers))
        self.seen = [self._detect(p) for p in self.pictures]         # (opponents, obstacles) of every car
        for i, driver in enumerate(drivers):
            try:
                driver.reset()
            except DriverError as error:
                self._fail(i, error)

    def _make_world(self, *options) -> World:
        return World(*options)

    @property
    def over(self) -> bool:
        """All the cars finished or failed, or the time is over."""
        return not any(self.driving) or self.time >= self.time_limit - 1e-9

    def step(self) -> bool:
        """The drivers decide, the cars move, the rules are checked. False = the heat is over."""
        if self.over:
            return False
        self._ask_drivers()
        if not any(self.driving):
            return False
        # YOLO works while the next pictures are drawn, or a frame would take too long. So the boxes that the drivers get
        # belong to the picture before theirs; only at the start they belong to the same one. It does not work at the
        # same time as the drivers: it would take the processor from them and make them late
        later = [self._yolo.submit(self._detect, p) for p in self.pictures]
        self._move(DT)
        if self.over:
            return False
        self.pictures = self.world.pictures()
        self.seen = [job.result() for job in later]
        return True

    def _move(self, dt: float, raw=None):
        """Move the cars and check the rules. raw: see World.advance."""
        contact = self.world.advance([(c.wheel, c.speed) for c in self.commands], dt, raw)
        self.frame += 1
        self.time += dt
        if contact is not None:
            for i, result in enumerate(self.results):
                result.contacts += 1
                result.penalties += contact.from_behind == i
        for i in range(len(self.drivers)):
            if self.driving[i]:
                self._check(i, dt)

    # ------------------------------------------------------------------------------------------------- drivers
    def _ask_drivers(self):
        """Both drivers get their picture at the same moment and work at the same time."""
        # the first picture is not limited: many libraries need a moment at their first use
        limit = ANSWER_SECONDS if self.frame == 0 else self.answer_limit
        waiting = []
        for i, driver in enumerate(self.drivers):
            if self.driving[i]:
                try:
                    driver.ask(Observation(self.pictures[i], self.time, DT, *self.seen[i]))
                    waiting.append(i)
                except DriverError as error:
                    self._fail(i, error)
        end = time.monotonic() + limit
        for i in waiting:
            try:
                command = self.drivers[i].answer(end - time.monotonic())
            except DriverError as error:
                self._fail(i, error)
                continue
            if command is None:
                self.results[i].late_frames += 1
            else:
                self.commands[i] = command

    def _detect(self, picture) -> tuple:
        """(opponents, obstacles) in the picture of one car."""
        return ([], []) if self.detector is None or picture is None else self.detector.detect(picture)

    def _fail(self, i: int, error: Exception):
        """The driver is out of the heat (FR-16)."""
        self.results[i].error = str(error)
        self._stop(i)

    def _stop(self, i: int):
        """This car does not drive any more in this heat: take it off the track, it must not block the other one."""
        self.driving[i] = False
        self.results[i].drove_for = self.time
        self.world.remove(i)

    # --------------------------------------------------------------------------------------------------- rules
    def _check(self, i: int, dt: float):
        """Laps, distance, off the track, the finish line."""
        car, result = self.world.cars[i], self.results[i]
        state = car.state
        direction = self.world.track.heading[car._index]
        wrong_way = math.cos(state.heading - direction) < 0          # after a contact a car can point backwards
        stuck = state.lane_departure or wrong_way or self._stands(i)
        self._stuck[i] = self._stuck[i] + dt if stuck else 0.0
        if not (state.lane_departure or wrong_way):
            car._last_good = car._index
        if self._stuck[i] >= PUT_BACK_AFTER - 1e-9:
            car.put_back()
            self._stuck[i] = 0.0
        n = len(self.world.track.centerline)
        moved = (car._index - self._index[i] + n // 2) % n - n // 2
        self._index[i] = car._index
        result.distance += moved * self.world.track.SPACING
        result.lap_times = list(state.lap_times)
        result.off_track, result.put_back, result.obstacles_hit = state.departures, state.rescues, state.collisions
        result.drove_for = self.time
        if self.laps is not None and state.lap >= self.laps:
            result.finish_time = self.time
            self._stop(i)

    def _stands(self, i: int) -> bool:
        return abs(self.world.cars[i].state.speed_mps) < STANDING

    def close(self):
        """Free the world. The drivers stay, for the next heat."""
        self.world.close()
        self._yolo.shutdown(wait=False)
