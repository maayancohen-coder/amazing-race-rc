"""One track with one or two cars and one clock (FR-21). Each car is a Simulator; the world moves them together."""

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

import numpy as np

from amazing_race.sim.config import CameraConfig, SimConfig, real_car_config
from amazing_race.sim.simulator import Simulator
from amazing_race.sim.track import Track

COLORS = [(40, 60, 225), (215, 120, 30)]     # of the cars, BGR: red, blue (FR-24)
COLOR_NAMES = ["Red", "Blue"]
GRID_GAP = 0.30                  # the second car starts this far behind the first one [m]


@dataclass
class Contact:
    """The cars started to touch each other in this step."""

    time: float
    from_behind: int = None      # the car that hit the other one from behind; None = side by side or head on


class World:
    """The cars, in the order of their colors. `front` starts on the start line, the other one behind it."""

    def __init__(self, track: str, style: str = None, cars: int = 1, front: int = 0, seed: int = None,
                 real: bool = False):
        """style None = the colors that belong to the track. A seed makes a run repeatable.
        real: the cars move and see like the real car of Ex4 (flat tracks only), not like the ideal one."""
        if cars not in (1, 2):
            raise ValueError("A world has one or two cars")
        style = style or Track.load(track).best_style or "white"
        self.cars = []
        for i in range(cars):
            noise = None if seed is None else seed * 2 + i
            if real:
                # the rules of the race put a car back, not the simulator
                config = replace(real_car_config(noise), rescue_after=0.0)
            else:
                config = SimConfig(seed=seed, camera=CameraConfig(noise_seed=noise))
            car = Simulator(track, style, config=config, share=self.cars[0] if i else None)
            car.color = COLORS[i]
            car.camera.coarse_room = real
            self.cars.append(car)
        self.track = self.cars[0].track
        self.on_track = [True] * cars        # a car that finished is taken off the track
        self.time = 0.0
        self.touching = False
        if cars == 2:
            if real:                         # a fair race: both cars have the same battery
                self.cars[1].car.real.battery = self.cars[0].car.real.battery
            back = self.cars[1 - front]
            start = len(self.track.centerline) - int(GRID_GAP / self.track.SPACING)
            back.place(start)
            back._index = back._last_good = start
        self._meet()
        self._pool = ThreadPoolExecutor(cars)

    def _meet(self):
        """Tell every car which other cars it can see."""
        for i, car in enumerate(self.cars):
            car.others = [c for k, c in enumerate(self.cars) if k != i and self.on_track[k]]

    def remove(self, i: int):
        """Take a car off the track (it finished, or its driver is out)."""
        self.on_track[i] = False
        self._meet()

    def add(self, i: int):
        """Put a car on the track again, standing, where nothing is in the way."""
        self.on_track[i] = True
        self._meet()
        car = self.cars[i]
        where = car._last_good
        while not car._free(where):
            where = (where + 1) % len(car.track.centerline)
        car.place(where)
        car._last_good, car._off_time = where, 0.0

    def pictures(self, old: list = None, wanted=None) -> list:
        """What every car sees now; None for a car that is not on the track. In parallel, to be fast enough.
        wanted: draw only these cars; the others keep their old picture."""
        def draw(i):
            if not self.on_track[i]:
                return None
            if wanted is None or i in wanted or old[i] is None:
                return self.cars[i]._picture()
            return old[i]
        return list(self._pool.map(draw, range(len(self.cars))))

    def advance(self, commands, dt: float, raw=None):
        """Move all the cars `dt` seconds. commands: (wheel, speed) of every car; raw: the bytes of every car that came
        over the network, for real cars. Returns a Contact or None."""
        before = [(c.car.state.x, c.car.state.y, c.car.state.heading) for c in self.cars]
        for i, car in enumerate(self.cars):
            if self.on_track[i]:
                car.advance(*commands[i], dt, raw[i] if raw else None)
        self.time += dt
        return self._contact(before) if all(self.on_track) and len(self.cars) == 2 else None

    # ------------------------------------------------------------------------------------------------- contact
    def _overlap(self, margin: float = 0.0):
        """(how deep, direction x, y from car 0 to car 1) of the two nearest circles of the bodies; None = apart."""
        a, b = (c.car.state for c in self.cars)
        size, best = self.cars[0].cfg.car.width, None
        for d in Simulator.BODY:
            ax, ay = a.x + d * math.cos(a.heading), a.y + d * math.sin(a.heading)
            for e in Simulator.BODY:
                dx, dy = b.x + e * math.cos(b.heading) - ax, b.y + e * math.sin(b.heading) - ay
                far = math.hypot(dx, dy)
                if far < size + margin and (best is None or size - far > best[0]):
                    best = size - far, dx / max(far, 1e-9), dy / max(far, 1e-9)
        return best

    def _is_ahead(self, i: int) -> bool:
        """The other car is in front of car i (not beside it or behind it)."""
        me, other = self.cars[i].car.state, self.cars[1 - i].car.state
        middle = 0.03
        dx = other.x + middle * math.cos(other.heading) - me.x - middle * math.cos(me.heading)
        dy = other.y + middle * math.sin(other.heading) - me.y - middle * math.sin(me.heading)
        fwd, left = dx * math.cos(me.heading) + dy * math.sin(me.heading), -dx * math.sin(me.heading) + dy * math.cos(me.heading)
        return fwd > abs(left)

    def _contact(self, before):
        """The cars cannot drive through each other (FR-23): stop the one that came from behind, or push both apart."""
        hit = self._overlap()
        if hit is None:
            # like with obstacles: one contact lasts until the cars are really apart
            self.touching = self.touching and self._overlap(Simulator.AWAY) is not None
            return None
        ahead = [self._is_ahead(0), self._is_ahead(1)]
        behind = ahead.index(True) if ahead.count(True) == 1 else None
        deep, ux, uy = hit
        for i, sign in ((0, -1), (1, 1)):
            if behind is not None and i != behind:
                continue
            car, move = self.cars[i], deep if behind is not None else deep / 2
            st = car.car.state
            st.x += sign * ux * move
            st.y += sign * uy * move
            if behind is not None:
                st.speed = min(st.speed, max(0.0, 0.8 * self.cars[1 - i].car.state.speed))
            elif all(ahead):
                st.speed = 0.0                            # head on
            if car._touches(st.x, st.y, st.heading):
                st.x, st.y, st.heading = before[i]        # not into an obstacle
            car.state.x, car.state.y, car.state.heading, car.state.speed_mps = st.x, st.y, st.heading, st.speed
        new, self.touching = not self.touching, True
        return Contact(self.time, behind) if new else None

    def render_topdown(self, size: int = 300):
        """The map with all the cars on the track, each in its color."""
        first = self.cars[0]
        picture = first.map_picture(size)
        for i, car in enumerate(self.cars):
            if self.on_track[i]:
                first.draw_on_map(picture, car.state, car.color)
        return picture

    def close(self):
        """Stop the drawing threads."""
        self._pool.shutdown(wait=False)


def side_by_side(pictures) -> np.ndarray:
    """The pictures of all the cars in one; black for a car that is not on the track."""
    shape = next((p.shape for p in pictures if p is not None), (360, 640, 3))
    return np.hstack([np.zeros(shape, np.uint8) if p is None else p for p in pictures])
