"""Simulator: track + car + FPV camera, with lap timing and lane-departure tracking.

Usage:
    sim = Simulator("oval", style="white")
    frame, state = sim.reset()
    while True:
        frame, state = sim.step(wheel=50, speed=40)
"""

import math
from collections import deque
from dataclasses import dataclass, field

import cv2
import numpy as np

from amazing_race.sim import real_car
from amazing_race.sim.camera import FisheyeCamera
from amazing_race.sim.car import Car
from amazing_race.sim.car_body import CarBody, car_points
from amazing_race.sim.config import SimConfig
from amazing_race.sim.room import Room
from amazing_race.sim.terrain import Terrain
from amazing_race.sim.track import OBSTACLES_FROM_LEVEL, STYLES, Track
from amazing_race.sim.violations import ViolationMonitor


@dataclass
class SimState:
    """Ground truth, as known by the simulator (the controller does not see it)."""
    time: float = 0.0
    frame: int = 0
    x: float = 0.0
    y: float = 0.0
    heading: float = 0.0
    speed_mps: float = 0.0
    wheel: float = 50.0
    speed: float = 0.0
    offset: float = 0.0              # lateral offset from the middle line, left positive [m]
    distance: float = 0.0            # distance along the track from the start line [m]
    lap: int = 0                     # completed laps
    lap_times: list = field(default_factory=list)
    lap_time: float = 0.0            # time in the current lap [s]
    lane_departure: bool = False     # the car is over a solid boundary right now
    departures: int = 0              # number of lane departures so far
    collision: bool = False          # the car is touching an obstacle right now
    collisions: int = 0
    rescues: int = 0                 # times the car was put back on the road by hand (realistic simulator)
    new_violations: list = field(default_factory=list)   # violations that started in this step


class Simulator:
    """The world of one race: track, car, camera, video delay, laps and violations."""

    def __init__(self, track: str = "oval", style: str = "white", obstacles: bool = None,
                 config: SimConfig = None, share: "Simulator" = None):
        """Load the track and paint it in the chosen style. obstacles: None = as the level of the track says.
        share: a simulator of the same world; this one is another car in it, on the same track (sim/world.py)."""
        self.cfg = config or SimConfig()
        if share is not None:
            self.track, self.texture, self.origin = share.track, share.texture, share.origin
            style = share.style
        else:
            self.track = Track.load(track)
            if obstacles is None:
                obstacles = self.track.level >= OBSTACLES_FROM_LEVEL
            if not obstacles:
                self.track.obstacles = []
            self.texture, self.origin = self.track.render(style, self.cfg.render)
        self.style = style
        self.others = []                                 # the other cars in the world (Simulator), for the picture
        self.color = (30, 30, 220)                       # of the car, as the others see it (BGR)
        self.floor_color = STYLES[style]["floor"]
        self.camera = FisheyeCamera(self.cfg.camera)
        self.realistic = self.cfg.camera.tint            # the real car's picture (sim/real_car.py)
        if self.realistic:
            h, w = self.texture.shape[:2]
            self.texture = self.texture[:h // 4 * 4, :w // 4 * 4]
            self._textures = (self.texture, cv2.resize(self.texture, (w // 4, h // 4), interpolation=cv2.INTER_AREA))
            self.room = Room(self.track.mat) if self.cfg.room else None
        self.terrain = share.terrain if share is not None else Terrain(self.track) if self.track.hills else None
        if self.terrain and (self.realistic or self.cfg.car.measured):
            raise ValueError("The real car was never measured on a hill: tracks with hills need the ideal car")
        self._rng = np.random.default_rng(self.cfg.seed)
        self._minimap = None
        self.reset()

    # ------------------------------------------------------------------ control
    def reset(self):
        """Put the car back on the start line and return the first picture."""
        x, y, heading = self.track.start_pose()
        self.car = Car(self.cfg.car, x, y, heading, rng=self._rng)
        self.state = SimState(x=x, y=y, heading=heading)
        self.violations = ViolationMonitor()
        self._last_good = 0
        self._index = 0
        self._blocked = False        # an obstacle stopped the car in this step
        self._passed_half = False
        self._frames = deque()       # (time, frame) for the video delay
        self._poses = deque([(-1.0, x, y, heading, 0.0)])     # realistic: (time, x, y, heading, yaw rate)
        self._broken = 0             # broken pictures still to come after a video freeze
        self._off_time = 0.0         # how long the car has been off the road or standing [s]
        self.last_dt = 1 / 25
        return self._picture(), self.state

    def _picture(self):
        """What the program receives now."""
        if self.realistic:
            return self._real_picture()
        return self._delayed(self.render())

    def frame_interval(self) -> float:
        """Time until the next picture arrives [s] (the real WiFi: uneven, sometimes a freeze)."""
        if not self.cfg.link.uneven_frames:
            return 1 / 30
        if self._rng.random() < real_car.STALLS_PER_MINUTE / 60 / 25:
            self._broken = real_car.BROKEN_FRAMES
            return float(self._rng.uniform(*real_car.STALL_SECONDS))
        return real_car.frame_interval(self._rng)

    def _pose_at(self, t):
        """Where the car was at time t (between the small motion steps)."""
        poses = self._poses
        while len(poses) > 2 and poses[1][0] <= t:
            poses.popleft()
        if len(poses) == 1 or t <= poses[0][0]:
            return poses[0][1:]
        a, b = poses[0], poses[1]
        k = min(1.0, (t - a[0]) / max(b[0] - a[0], 1e-9))
        turn = math.remainder(b[3] - a[3], 2 * math.pi)
        return a[1] + k * (b[1] - a[1]), a[2] + k * (b[2] - a[2]), a[3] + k * turn, b[4]

    def _real_picture(self):
        """The picture of the real car's camera: taken `delay` seconds ago, with the room, blur and noise."""
        x, y, heading, yaw_rate = self._pose_at(self.state.time - self.cfg.camera.delay)
        room = self.room or Room(self.track.mat)
        frame = self.camera.render_real(self._textures, self.origin, room, x, y, heading, yaw_rate, self.floor_color)
        if self.track.obstacles or self.others:
            self.camera.draw_things(frame, self._things(x, y, heading, self.state.time - self.cfg.camera.delay))
        if self._broken:
            self._broken -= 1
            frame = self.camera.compress(frame, broken=True)
        return frame

    def _delayed(self, frame):
        """Return the frame the camera took `camera.delay` seconds ago (the newest one that old)."""
        delay = self.cfg.camera.delay
        if delay <= 0:
            return frame
        now = self.state.time
        self._frames.append((now, frame))
        while len(self._frames) > 1 and self._frames[1][0] <= now - delay + 1e-9:
            self._frames.popleft()
        return self._frames[0][1]

    def _remember_pose(self, start):
        """Callback for the car's small steps: keep the poses, the picture is `delay` old."""
        clock = [start]

        def on_step(h, st):
            clock[0] += h
            last = self._poses[-1]
            rate = math.remainder(st.heading - last[3], 2 * math.pi) / h
            self._poses.append((clock[0], st.x, st.y, st.heading, rate))
        return on_step

    def step(self, wheel: float, speed: float, dt: float = 1 / 30):
        """Drive `dt` seconds with this Wheel and Speed; returns the new picture and the state."""
        self.advance(wheel, speed, dt)
        return self._picture(), self.state

    def advance(self, wheel: float, speed: float, dt: float, raw: tuple = None):
        """Drive `dt` seconds without making a picture; returns the state. raw: see Car.step."""
        wheel, speed = Car.clamp_commands(wheel, speed, self.cfg.car.max_reverse)
        st = self.state
        self.last_dt = dt
        if self.car.real is not None:
            on_step, timeout = self._remember_pose(st.time), self.cfg.link.command_timeout
            car = self.car.state
            before, was_free = (car.x, car.y, car.heading), not self._touches(car.x, car.y, car.heading)
            car = self.car.step(wheel, speed, min(dt, timeout), on_step, raw=raw)
            if dt > timeout:                # no picture, no new command: the car stops by itself
                car = self.car.step(wheel, 0.0, dt - timeout, on_step)
            self._stop_at_obstacle(before, was_free)
        else:
            car = self._drive(wheel, speed, dt)
        st.time += dt
        st.lap_time += dt
        st.frame += 1
        st.x, st.y, st.heading, st.speed_mps = car.x, car.y, car.heading, car.speed
        st.wheel, st.speed = wheel, speed

        pos = self.track.locate(car.x, car.y, hint=self._index)
        if self.realistic and abs(pos.offset) > self.track.width:       # far off this part of the road: maybe on another part of it
            pos = self.track.locate(car.x, car.y)
        self._update_laps(pos.index)
        st.offset, st.distance = pos.offset, pos.distance

        half_width = self.track.half_width_at(pos.index, pos.offset)
        half_track = half_width + self.cfg.render.line_width / 2
        outside = abs(pos.offset) + self.cfg.car.width / 2 > half_track
        if outside and not st.lane_departure:
            st.departures += 1
        st.lane_departure = outside

        # one contact lasts until the car is really away from the obstacle, or pushing it would count again and again
        hit = self._blocked or self._touches(car.x, car.y, car.heading, self.AWAY if st.collision else 0.0)
        if hit and not st.collision:
            st.collisions += 1
        st.collision = hit

        direction_error = math.atan2(math.sin(car.heading - pos.heading), math.cos(car.heading - pos.heading))
        st.new_violations = self.violations.update(
            st.time, st.frame, dt, pos.offset, half_width, self.cfg.car.width / 2,
            self.cfg.render.line_width / 2, hit, direction_error, car.speed)
        if self.cfg.rescue_after:
            self._rescue(dt, pos)
        return st

    BODY = (0.0, 0.03, 0.06)         # the car as three circles, this far in front of the rear axle [m]

    AWAY = 0.01                      # [m]

    def _touches(self, x, y, heading, margin: float = 0.0) -> bool:
        """A car at this place would touch an obstacle, or be closer to it than `margin`."""
        c, s = math.cos(heading), math.sin(heading)
        return any(math.hypot(x + d * c - ob.x, y + d * s - ob.y) < (ob.size + self.cfg.car.width) / 2 + margin
                   for ob in self.track.obstacles for d in self.BODY)

    def _drive(self, wheel, speed, dt):
        """Move the ideal car: hills change its speed, and an obstacle stops it (it can still drive back)."""
        car = self.car.state
        before = car.x, car.y, car.heading
        was_free = not self._touches(*before)
        grade = self.terrain.grade(*before) if self.terrain else 0.0
        self.car.step(wheel, speed, dt, grade=grade)
        self._stop_at_obstacle(before, was_free)
        return car

    def _stop_at_obstacle(self, before, was_free):
        """The car touched an obstacle in this step: it stands where it was before."""
        car = self.car.state
        self._blocked = was_free and self._touches(car.x, car.y, car.heading)
        if self._blocked:
            car.x, car.y, car.heading = before
            car.speed = 0.0

    RESCUE_AHEAD = 0.15              # [m]

    def _rescue(self, dt, pos):
        """The car left the road or stands still: after a while somebody puts it back, like in the real tests."""
        st = self.state
        x0, y0, x1, y1 = self.track.mat
        on_road = abs(pos.offset) <= self.track.half_width_at(pos.index, pos.offset)
        if on_road:
            self._last_good = pos.index
        if on_road and abs(st.speed_mps) > 0.002:
            self._off_time = 0.0
            return
        # still on the mat and driving: it may find the road again by itself, wait three times longer
        searching = x0 < st.x < x1 and y0 < st.y < y1 and abs(st.speed_mps) > 0.002
        self._off_time += dt / 3 if searching else dt
        if self._off_time < self.cfg.rescue_after:
            return
        self.put_back()

    def put_back(self):
        """Put the car on the middle line, near the last place where it was on the road, standing."""
        st = self.state
        # a little further along the road, or it would fail again at the same place forever
        n = len(self.track.centerline)
        i = (self._last_good + int(self.RESCUE_AHEAD / self.track.SPACING)) % n
        while not self._free(i):
            i = (i + 1) % n                 # not into an obstacle or another car
        self.place(i)
        self._update_laps(i)
        self._last_good, self._off_time = i, 0.0
        st.rescues += 1

    def _free(self, index: int) -> bool:
        """There is nothing on the middle line at this sample."""
        x, y, heading = *self.track.centerline[index], self.track.heading[index]
        return (not self._touches(x, y, heading, self.AWAY)
                and all(math.hypot(o.state.x - x, o.state.y - y) > 0.15 for o in self.others))

    def place(self, index: int):
        """Move the car to this sample of the middle line, standing. Does not count laps."""
        st, car = self.state, self.car.state
        x, y = self.track.centerline[index]
        car.x, car.y, car.heading, car.speed = float(x), float(y), float(self.track.heading[index]), 0.0
        st.x, st.y, st.heading, st.speed_mps = car.x, car.y, car.heading, 0.0
        st.offset, st.lane_departure, st.collision, self._blocked = 0.0, False, False, False
        self._poses.append((st.time, car.x, car.y, car.heading, 0.0))

    def _update_laps(self, index: int):
        """Count a lap when the start line is crossed after the car passed half of the track."""
        n = len(self.track.centerline)
        if n * 0.4 < index < n * 0.6:
            self._passed_half = True
        crossed_start = self._index > n * 0.9 and index < n * 0.1
        if crossed_start and self._passed_half:
            self.state.lap += 1
            self.state.lap_times.append(self.state.lap_time)
            self.state.lap_time = 0.0
            self._passed_half = False
        self._index = index

    # ---------------------------------------------------------------- rendering
    def _things(self, x, y, heading, when: float = None):
        """The obstacles and the other cars, for FisheyeCamera.draw_things. Where: in this car's frame.
        when: the picture was taken at this time, so the other cars are drawn where they were then; None = now."""
        c, s = math.cos(heading), math.sin(heading)
        height = self.terrain.height_at if self.terrain else None
        zero = height(x, y) if height else 0.0

        def where(px, py):
            return (px - x) * c + (py - y) * s, -(px - x) * s + (py - y) * c

        things = [(*where(ob.x, ob.y), ob.size, ob.color, height(ob.x, ob.y) - zero if height else 0.0)
                  for ob in self.track.obstacles]
        things = [t for t in things if t[0] > 0]            # the ones behind the car cannot be seen
        for other in self.others:
            ox, oy, turn = (other.state.x, other.state.y, other.state.heading) if when is None else other._pose_at(when)[:3]
            if where(ox, oy)[0] < -0.1:
                continue
            points = car_points(self.realistic) @ np.array([[math.cos(turn), math.sin(turn), 0],
                                              [-math.sin(turn), math.cos(turn), 0], [0, 0, 1]])
            wx, wy, up = points[:, 0] + ox, points[:, 1] + oy, points[:, 2].copy()
            if height:
                up += [height(a, b) - zero for a, b in zip(wx, wy)]       # the car lies on the hill
            things.append(CarBody(np.column_stack([*where(wx, wy), up]), other.color, self.realistic))
        return things

    def render(self, noise: bool = True):
        """The camera picture at the car's position now."""
        st = self.state
        things = self._things(st.x, st.y, st.heading)
        if self.terrain:
            frame = self.camera.render_hills(self.texture, self.origin, self.floor_color, self.terrain,
                                             st.x, st.y, st.heading, things)
        else:
            frame = self.camera.render(self.texture, self.origin, self.floor_color,
                                       st.x, st.y, st.heading, noise_std=0.0)
            self.camera.draw_things(frame, things)
        if noise:
            frame = self.camera.add_noise(frame)
        return frame

    HILL_COLOR = (0, 140, 255)       # BGR

    def _color_hills(self, picture, scale):
        """Hills are orange on the map: the higher, the stronger."""
        if self.terrain is None:
            return picture
        x0, y1, ppm = self.origin
        h, w = picture.shape[:2]
        x, y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        height = self.terrain.heights(x / float(ppm * scale) + float(x0), float(y1) - y / float(ppm * scale))
        strength = (0.6 * height / self.terrain.height.max())[..., None]
        return (picture * (1 - strength) + np.array(self.HILL_COLOR) * strength).astype(np.uint8)

    def map_picture(self, size: int = 300):
        """The track from above, without cars."""
        if self._minimap is None:
            h, w = self.texture.shape[:2]
            scale = size / max(h, w)
            small = cv2.resize(self.texture, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
            self._minimap = (self._color_hills(small, scale), scale)
        return self._minimap[0].copy()

    def place_on_map(self, state) -> tuple:
        """The pixel of a car on the last map_picture()."""
        x0, y1, ppm = self.origin
        scale = self._minimap[1]
        return (state.x - x0) * ppm * scale, (y1 - state.y) * ppm * scale

    def draw_on_map(self, picture, state, color):
        """Draw a car on a map_picture()."""
        cx, cy = self.place_on_map(state)
        tip = (cx + 12 * math.cos(state.heading), cy - 12 * math.sin(state.heading))
        cv2.circle(picture, (int(cx), int(cy)), 5, color, -1)
        cv2.line(picture, (int(cx), int(cy)), (int(tip[0]), int(tip[1])), color, 2)

    def render_topdown(self, size: int = 300):
        """Small map of the whole track with the car's position (for debugging and telemetry)."""
        picture = self.map_picture(size)
        self.draw_on_map(picture, self.state, (0, 0, 255) if self.state.lane_departure else (0, 200, 0))
        return picture
