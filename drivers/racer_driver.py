"""Our best driver: follows the lane like the Ex4 driver, and goes around obstacles and slower cars.

1. The boxes of YOLO say where things are; how wide a box is says how far away the thing is.
2. The middle line and both boundary lines, seen from above, say where the road is. The driver knows from its own movement
   where they must be now, and looks for them only there: so it does not lose them beside the middle line, or when
   something hides a part of them.
3. Something is in the way: drive beside the middle line, on the side with more room. No room: stay behind it.
"""

import math

import cv2
import numpy as np

from amazing_race.api import Command, Driver, Observation
from amazing_race.driving.controller import Controller
from amazing_race.driving.lane_detector import LaneDetector

# the camera of the simulator (docs/DRIVER_API.md)
FOCAL = 320 / math.radians(60)   # [px per rad]
CAMERA_HEIGHT, CAMERA_UP = 0.035, math.radians(3)        # [m], the camera looks a little up
CAMERA_AHEAD = 0.03              # in front of the rear axle [m]
WHEELBASE, FULL_LOCK = 0.06, math.radians(30)
TOP_SPEED = 1.2                  # at Speed 100 [m/s]

THING = 0.04                     # an obstacle and a car are about this wide [m]
SIDE_ROOM = 0.068                # from the middle of the thing to the middle of our car when we pass [m]
EDGE_ROOM = 0.028                # from the middle of our car to the boundary line [m]
MAX_JUMP, MAX_DOUBTS = 0.05, 12  # the lane detector sees the line this far from ours [m], for so many frames: it is right
ROWS = np.arange(0.09, 0.60, 0.01)      # the road from above: ahead ...
ROW_WEIGHT = 1 / (0.15 + ROWS)   # near is more exact
ROW_WEIGHT /= ROW_WEIGHT.sum()
COLUMNS = np.arange(-0.32, 0.321, 0.004)                # ... and left [m]
# the curves that are tried in every picture: how much the place, the slope and the bend of the line can change
TRY = np.array(np.meshgrid(np.linspace(-0.05, 0.05, 9), np.linspace(-0.45, 0.45, 13), np.linspace(-1.5, 1.5, 7))).reshape(3, -1).T
TRY_COST = 0.05 * (np.abs(TRY) / (0.05, 0.45, 1.5)).sum(axis=1)       # a smaller change is more likely
SEEN = 0.12                      # a curve that explains less than this is not the road
REACT = 0.75                     # look for things up to this far ahead [m]
WAY_BACK = 0.8                   # [m]
PASSED = 0.20                    # stay on our side for this long after the thing left the picture [m]
AROUND_SPEED = 38.0              # next to an obstacle
OVERTAKE_SPEED = 60.0            # next to a car
FOLLOW_GAP = 0.22                # behind a car when there is no room [m]


def to_floor(u, v):
    """A pixel of the road -> (ahead, left) of the rear axle in meters, on flat ground. None above the horizon."""
    x, y = u - 320, v - 180
    r = math.hypot(x, y)
    angle = r / FOCAL
    side, down, ahead = math.sin(angle) * x / max(r, 1e-6), math.sin(angle) * y / max(r, 1e-6), math.cos(angle)
    ahead, down = ahead * math.cos(CAMERA_UP) + down * math.sin(CAMERA_UP), down * math.cos(CAMERA_UP) - ahead * math.sin(CAMERA_UP)
    if down < 0.01:
        return None
    return CAMERA_AHEAD + CAMERA_HEIGHT / down * ahead, -CAMERA_HEIGHT / down * side


def to_picture(ahead, left):
    """Points on flat ground -> pixels, the other way round."""
    x, y, z = -left, CAMERA_HEIGHT, ahead - CAMERA_AHEAD
    y, z = y * math.cos(CAMERA_UP) + z * math.sin(CAMERA_UP), z * math.cos(CAMERA_UP) - y * math.sin(CAMERA_UP)
    side = np.hypot(x, y)
    r = FOCAL * np.arctan2(side, z)
    return (320 + r * x / side).astype(np.float32), (180 + r * y / side).astype(np.float32)


FROM_ABOVE = to_picture(*np.meshgrid(ROWS, COLUMNS, indexing="ij"))


def place_of(box):
    """The thing in a YOLO box -> (ahead, left) of the rear axle [m]."""
    distance = THING / max(2 * math.tan(box.width / FOCAL / 2), 1e-3)
    bearing = (box.center_x - 320) / FOCAL
    return CAMERA_AHEAD + distance * math.cos(bearing), -distance * math.sin(bearing)


class RacerDriver(Driver):
    name = "Racer"

    def reset(self):
        self.detector, self.controller = LaneDetector(), Controller()
        self.line = np.zeros(3)               # the middle line on the floor: left = line . (1, ahead, ahead^2)
        self.doubts = 0                       # frames in a row in which the line was not where it should be
        self.speed = 0.0                      # our own speed, from the commands [m/s]
        self.half, self.half_unknown = 0.15, True               # half of the road [m]
        self.shift = 0.0                      # where we drive, left of the middle line [m]
        self.hold = 0.0                       # keep the shift for this distance [m]
        self.back = 0.0                       # after that: how long we may take to return to the middle [m]
        self.tracked = False                  # our own line was seen in the last picture
        self.top = 100.0                      # speed limit while we go around something
        self.last = Command(50, 0)

    def step(self, obs: Observation) -> Command:
        image = self._without_things(obs)
        lane = self.detector.detect(image)
        normal = self.controller.step(lane, obs.dt)
        self._move(obs.dt)
        self._find_line(lane, image)
        self.hold -= max(self.speed, 0.1) * obs.dt
        follow = self._look_ahead(obs)
        if self.hold > 0:
            self.back = WAY_BACK
        elif self.back > 0:
            # drive back to the middle ourselves: the Ex4 controller does not know the road from beside the line
            self.back -= max(self.speed, 0.1) * obs.dt
            self.shift *= 0.85
            if abs(self._line_at(0.0)) < 0.03 and abs(self.line[1]) < 0.4 or not self.tracked:
                self.back = 0.0
        if self.hold <= 0 and self.back <= 0:
            self.last = Command(normal.wheel, min(normal.speed, follow))
        else:
            self.last = Command(self._steer(), min(self.top, follow))
        return self.last

    # ------------------------------------------------------------------------------------------- the road
    @staticmethod
    def _without_things(obs):
        """Paint the things in the color of the road beside them: their dark parts look like dashes."""
        boxes = obs.opponents + obs.obstacles
        if not boxes:
            return obs.image
        image = obs.image.copy()
        for b in boxes:
            x1, y1, x2, y2 = int(b.x1) - 3, int(b.y1) - 3, int(b.x2) + 4, min(int(b.y2) + 4, 359)
            row = image[y2, max(x1 - 12, 0):min(x2 + 12, 640)]
            if len(row):
                image[max(y1, 185):y2, max(x1, 0):x2] = np.median(row, axis=0)
        return image

    def _move(self, dt):
        """Where the line is after our own movement since the last picture."""
        self.speed += (self.last.speed / 100 * TOP_SPEED - self.speed) * min(dt / 0.25, 1.0)
        way = self.speed * dt
        turn = way * math.tan((50 - self.last.wheel) / 50 * FULL_LOCK) / WHEELBASE
        start, slope, bend = self.line
        self.line = np.array([start + slope * way + bend * way * way, slope + 2 * bend * way - turn, bend])

    def _track_lines(self, image) -> bool:
        """Find the three lines from above: the curve near the expected one that fits best. False = no road there."""
        above = cv2.remap(image, *FROM_ABOVE, cv2.INTER_LINEAR)
        middle = np.abs(COLUMNS[None, :] - self._line_at(ROWS)[:, None]) < self.half
        if middle.sum() < 200:
            return False
        road = np.median(above[middle], axis=0)
        mark = (np.abs(above.astype(np.float32) - road).max(axis=2) > 55).astype(np.uint8)
        # only thin things are lines; the floor beside the track is wide
        wide = cv2.dilate(cv2.morphologyEx(mark, cv2.MORPH_OPEN, np.ones((1, 9), np.uint8)), np.ones((3, 5), np.uint8))
        self.marks = cv2.GaussianBlur((mark & (1 - wide)).astype(np.float32), (7, 1), 1.5)
        if self.half_unknown:
            self.half = max(np.arange(0.056, 0.160, 0.004), key=lambda half: self._fit(TRY, half).max())
            self.half_unknown = False
        fit = self._fit(TRY, self.half)
        best = int(np.argmax(fit - TRY_COST))
        if fit[best] < SEEN:
            return False
        self.line = self.line + TRY[best]
        fine = TRY * 0.25                                            # the same again with smaller steps
        self.line = self.line + fine[int(np.argmax(self._fit(fine, self.half) - 0.1 * TRY_COST))]
        self.line[2] = np.clip(self.line[2], -4, 4)
        widths = np.array([self.half - 0.002, self.half, self.half + 0.002])
        self.half = float(np.clip(widths[np.argmax([self._fit(np.zeros((1, 3)), w)[0] for w in widths])], 0.05, 0.16))
        return True

    def _fit(self, changes, half):
        """How well the line with each of these changes explains the marks, 0 ... 1."""
        lines = self.line + changes
        powers = np.stack([np.ones_like(ROWS), ROWS, ROWS ** 2])
        place = lines @ powers                                                          # (changes, rows)
        side = half * np.sqrt(1 + (lines[:, 1:2] + 2 * lines[:, 2:3] * ROWS) ** 2)      # a slanted road is wider
        rows, total = np.arange(len(ROWS)), 0.0
        for k in (-1, 0, 1):
            column = np.round((place + k * side - COLUMNS[0]) / 0.004).astype(int)
            inside = (column >= 0) & (column < len(COLUMNS))
            total = total + (self.marks[rows, np.clip(column, 0, len(COLUMNS) - 1)] * inside) @ ROW_WEIGHT
        return total / 3

    def _find_line(self, lane, image):
        """Where the road is now. The lane detector is asked only when our own line is lost."""
        tracked = self.tracked = self._track_lines(image)
        points = [p for p in (to_floor(*d) for d in lane.dashes) if p and p[0] < 0.6]
        if not lane.found or lane.confidence < 0.6 or len(points) < 3:
            return
        ahead, left = np.array(points).T
        if np.abs(left - self._line_at(ahead)).mean() < MAX_JUMP:
            self.doubts = 0
            return
        self.doubts += 1 if tracked else 3
        if self.doubts > MAX_DOUBTS:                # somebody put the car back on the road, for example
            slope, start = np.polyfit(ahead, left, 1)
            self.line, self.doubts, self.hold = np.array([start, slope, 0.0]), 0, 0.0

    def _line_at(self, ahead):
        return self.line[0] + self.line[1] * ahead + self.line[2] * ahead * ahead

    # ------------------------------------------------------------------------------------------- the things
    def _look_ahead(self, obs) -> float:
        """Decide where to drive because of the things ahead. Returns the highest speed (100 = no limit)."""
        things = [(*place_of(b), False) for b in obs.obstacles] + [(*place_of(b), True) for b in obs.opponents]
        half = self.half
        limit = 100.0
        for ahead, left, is_car in sorted(things):
            if not 0 < ahead < REACT:
                continue
            side = left - self._line_at(ahead)               # of the thing, from the middle line
            if abs(side) > half + 0.03:
                continue                                     # beside the road, or on another part of it
            mine = self.shift if self.hold > 0 else -self._line_at(0.0)
            if abs(side - mine) >= SIDE_ROOM and self.hold > 0:
                self._keep(self.shift, ahead, is_car)
                break
            room = half - EDGE_ROOM
            options = [s for s in (min(0.0, side - SIDE_ROOM), max(0.0, side + SIDE_ROOM)) if abs(s) <= room]
            if self.hold > 0 and ahead < 0.35:               # too late to change to the other side
                options = [s for s in options if (s - side) * (self.shift - side) > 0] or [self.shift]
            if options:
                self._keep(min(options, key=lambda s: abs(s - mine)), ahead, is_car)
            else:                                            # no room: stay behind
                limit = float(np.clip((ahead - FOLLOW_GAP) * 250 + 15, 0, 100))
            break
        return limit

    def _keep(self, shift, ahead, is_car):
        self.shift, self.hold = float(shift), ahead + PASSED
        self.top = OVERTAKE_SPEED if is_car else AROUND_SPEED

    def _steer(self) -> float:
        """The wheel that leads to our side of the middle line, a short way ahead."""
        ahead = 0.17
        left = self._line_at(ahead) + self.shift
        turn = math.atan2(2 * WHEELBASE * left, ahead * ahead + left * left)
        return float(np.clip(50 - 50 * turn / FULL_LOCK, 0, 100))
