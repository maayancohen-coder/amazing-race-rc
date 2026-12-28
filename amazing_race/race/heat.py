"""One heat: the world, the drivers and the rules, one step of simulated time after the other.

    heat = Heat("oval", drivers, laps=3)
    while heat.step():
        show(heat.pictures, heat.world, heat.results)
    winner = heat_winner(heat.results)
"""

import math
import time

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
                 front: int = 0, seed: int = None, answer_limit: float = ANSWER_LIMIT):
        """front: the car that starts in front. laps None = drive until the time is over (time trial)."""
        self.world = World(track, style, len(drivers), front, seed)
        self.drivers = drivers
        self.laps, self.time_limit, self.answer_limit = laps, time_limit, answer_limit
        self.results = [CarResult(laps) for _ in drivers]
        self.commands = [Command() for _ in drivers]
        self.driving = [True] * len(drivers)
        self.frame = 0
        self._stuck = [0.0] * len(drivers)            # how long the car is off the track or standing [s]
        self._index = [c._index for c in self.world.cars]
        n, spacing = len(self.world.track.centerline), self.world.track.SPACING
        for result, i in zip(self.results, self._index):
            result.distance = (i - n if i > n / 2 else i) * spacing       # the car behind starts before the line
        self.pictures = self.world.pictures()
        for i, driver in enumerate(drivers):
            try:
                driver.reset()
            except DriverError as error:
                self._fail(i, error)

    @property
    def time(self) -> float:
        """Simulated time since the start [s]."""
        return self.frame * DT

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
        contact = self.world.advance([(c.wheel, c.speed) for c in self.commands], DT)
        self.frame += 1
        if contact is not None:
            for i, result in enumerate(self.results):
                result.contacts += 1
                result.penalties += contact.from_behind == i
        for i in range(len(self.drivers)):
            if self.driving[i]:
                self._check(i)
        if self.over:
            return False
        self.pictures = self.world.pictures()
        return True

    # ------------------------------------------------------------------------------------------------- drivers
    def _ask_drivers(self):
        """Both drivers get their picture at the same moment and work at the same time."""
        # the first picture is not limited: many libraries need a moment at their first use
        limit = ANSWER_SECONDS if self.frame == 0 else self.answer_limit
        waiting = []
        for i, driver in enumerate(self.drivers):
            if self.driving[i]:
                try:
                    driver.ask(Observation(self.pictures[i], self.time, DT))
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
    def _check(self, i: int):
        """Laps, distance, off the track, the finish line."""
        car, result = self.world.cars[i], self.results[i]
        state = car.state
        direction = self.world.track.heading[car._index]
        wrong_way = math.cos(state.heading - direction) < 0          # after a contact a car can point backwards
        stuck = state.lane_departure or wrong_way or abs(state.speed_mps) < STANDING
        self._stuck[i] = self._stuck[i] + DT if stuck else 0.0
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

    def close(self):
        """Free the world. The drivers stay, for the next heat."""
        self.world.close()
