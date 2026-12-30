"""Virtual FPV camera: renders what the car's camera sees.

The camera uses an equidistant fisheye model (r = f * theta), mounted low
on the car and slightly tilted down, like the real mini RC car.

For speed, the geometry is precomputed once: for every output pixel we
store the point on the ground it looks at (in the car's own frame) or, if
it looks above the horizon, its direction (azimuth / elevation). Rendering
a frame is then just two cv2.remap calls.
"""

import math

import cv2
import numpy as np

from amazing_race.sim.car_body import CarBody
from amazing_race.sim.config import CameraConfig
from amazing_race.sim.terrain import FARTHEST, HillView

MAX_THETA = math.radians(100)        # ignore rays more than 100 deg off the optical axis
PANORAMA_TOP = math.radians(60)      # elevation shown at the top of the background
PANORAMA_BOTTOM = math.radians(-15)  # elevation shown at the bottom of the background


def make_room_panorama(width: int = 2048, height: int = 512, seed: int = 7) -> np.ndarray:
    """Procedural 360-degree classroom background: walls, desks, chairs, people's legs.

    It is intentionally cluttered, like the upper half of the real FPV video,
    so that the vision pipeline is tested against distracting shapes.
    """
    rng = np.random.default_rng(seed)
    pano = np.zeros((height, width, 3), np.uint8)
    rows = np.linspace(PANORAMA_TOP, PANORAMA_BOTTOM, height)
    horizon = int(np.argmin(np.abs(rows)))

    # wall gradient and floor
    for r in range(horizon):
        g = int(215 - 40 * r / horizon)
        pano[r] = (g, g, g - 5)
    pano[horizon:] = (66, 70, 78)
    cv2.line(pano, (0, horizon), (width, horizon), (90, 95, 100), 3)

    # ceiling lights and screens
    for _ in range(10):
        x = rng.integers(0, width)
        cv2.rectangle(pano, (x, 5), (x + rng.integers(40, 90), 20), (250, 250, 250), -1)
    for _ in range(3):
        x, w = rng.integers(0, width), rng.integers(150, 260)
        cv2.rectangle(pano, (x, horizon - 200), (x + w, horizon - 90), (235, 232, 225), -1)
        cv2.rectangle(pano, (x, horizon - 200), (x + w, horizon - 90), (60, 60, 60), 3)

    # desks with legs, chairs, boxes, people's legs
    for _ in range(14):
        x, w = rng.integers(0, width), rng.integers(120, 300)
        top = horizon - rng.integers(55, 80)
        cv2.rectangle(pano, (x, top), (x + w, top + 10), (150, 160, 170), -1)
        for lx in range(x + 5, x + w, max(30, w // 4)):
            cv2.line(pano, (lx, top + 10), (lx, horizon + 4), (40, 40, 45), 3)
    for _ in range(8):
        x = rng.integers(0, width)
        cv2.rectangle(pano, (x, horizon - 70), (x + 30, horizon - 30), (35, 35, 40), -1)
        cv2.line(pano, (x + 3, horizon - 30), (x + 3, horizon + 3), (30, 30, 30), 2)
        cv2.line(pano, (x + 27, horizon - 30), (x + 27, horizon + 3), (30, 30, 30), 2)
    for _ in range(5):
        x = rng.integers(0, width)
        cv2.rectangle(pano, (x, horizon - 140), (x + 26, horizon), (60, 45, 40), -1)
        cv2.rectangle(pano, (x + 34, horizon - 140), (x + 60, horizon), (60, 45, 40), -1)
        cv2.rectangle(pano, (x - 4, horizon - 6), (x + 64, horizon + 2), (230, 230, 230), -1)

    return cv2.GaussianBlur(pano, (3, 3), 0)


def _box_edges(steps: int = 6):
    """The four sides and the top of a box of size 1 on the ground, each as the points of its edges, (5, 4 * steps, 3)."""
    base = np.array([[-0.5, -0.5, 0], [-0.5, 0.5, 0], [0.5, 0.5, 0], [0.5, -0.5, 0]])
    lift = np.array([0, 0, 1.0])
    faces = [[base[i], base[(i + 1) % 4], base[(i + 1) % 4] + lift, base[i] + lift] for i in range(4)] + [list(base + lift)]
    t = np.arange(steps)[:, None] / steps
    return base, np.array([np.concatenate([f[i] + (f[(i + 1) % 4] - f[i]) * t for i in range(4)]) for f in faces])


_BOX_BASE, _BOX_EDGES = _box_edges()


class FisheyeCamera:
    """The camera on the car: turns the flat picture of the track into what the lens sees from the car's position."""

    def __init__(self, cfg: CameraConfig):
        """Compute once, for every pixel, the direction it looks in (equidistant fisheye)."""
        self.cfg = cfg
        w, h = cfg.width, cfg.height
        f = cfg.focal * w / 640 if cfg.focal else (w / 2) / math.radians(cfg.horizontal_fov / 2)
        self.cx, self.cy = w / 2 + cfg.center_x * w / 640, h / 2 + cfg.center_y * w / 640

        u, v = np.meshgrid(np.arange(w) + 0.5 - self.cx, np.arange(h) + 0.5 - self.cy)
        r = np.hypot(u, v)
        theta = self._angle(r / f)
        phi = np.arctan2(v, u)
        xc, yc, zc = np.sin(theta) * np.cos(phi), np.sin(theta) * np.sin(phi), np.cos(theta)

        p = math.radians(cfg.pitch_down)
        fwd = -yc * math.sin(p) + zc * math.cos(p)
        left = -xc
        up = -yc * math.cos(p) - zc * math.sin(p)
        if cfg.yaw_left:                       # the camera is turned to the left on the car
            a = math.radians(cfg.yaw_left)
            fwd, left = fwd * math.cos(a) - left * math.sin(a), fwd * math.sin(a) + left * math.cos(a)

        valid = theta < MAX_THETA
        hits_ground = valid & (up < -1e-6)
        t = np.where(hits_ground, cfg.height_above_ground / np.maximum(-up, 1e-6), 0.0)
        ground_fwd = cfg.forward_offset + t * fwd
        ground_left = t * left
        dist = t * np.hypot(fwd, left)

        self.ground_mask = hits_ground & (dist < cfg.max_view_distance)
        self.ground_fwd = ground_fwd.astype(np.float32)
        self.ground_left = ground_left.astype(np.float32)
        self.azimuth = np.arctan2(left, fwd).astype(np.float32)
        self.elevation = np.arctan2(up, np.hypot(fwd, left)).astype(np.float32)
        self.outside_lens = ~valid

        # darker image corners, like a cheap wide-angle lens
        vignette = 1.0 - 0.35 * np.clip(r / r.max(), 0, 1) ** 2
        self.vignette = cv2.merge([vignette.astype(np.float32)] * 3)
        self.coarse_room = False               # draw the room of the real car faster (render_real)
        self._hill_view = None                 # made when the first track with hills is drawn
        self._noise = {}                       # noise strength -> a big picture of noise (add_noise)
        self._ground = self.ground_mask.astype(np.uint8)
        self._background = (~self.outside_lens).astype(np.uint8)

        self.focal = f
        # prepared once, so that a frame needs only one addition for every map. The room is there twice, side by side:
        # then no direction ever crosses the edge of the picture
        room = make_room_panorama()
        ph, pw = room.shape[:2]
        self.panorama = np.hstack([room[:, pw // 2:], room, room, room[:, :pw // 2]])
        self._room_width = pw
        self._room_x = ((pw - pw // 2) - self.azimuth / (2 * math.pi) * pw).astype(np.float32)
        self._room_y = ((PANORAMA_TOP - self.elevation) / (PANORAMA_TOP - PANORAMA_BOTTOM) * ph).astype(np.float32)
        self._room_tilt = (np.cos(self.azimuth) / (PANORAMA_TOP - PANORAMA_BOTTOM) * ph).astype(np.float32)
        room_seen = np.flatnonzero((~self.ground_mask & ~self.outside_lens).any(axis=1))
        self._flat_room_rows = int(room_seen[-1]) + 1              # below this row there is only ground
        self._first_ground_row = int(np.flatnonzero(self.ground_mask.any(axis=1))[0])
        near = slice(self._first_ground_row, None)
        self._fwd = np.clip(np.nan_to_num(self.ground_fwd[near]), -50, 50).astype(np.float32)
        self._left = np.clip(np.nan_to_num(self.ground_left[near]), -50, 50).astype(np.float32)
        self._rng = np.random.default_rng(cfg.noise_seed)
        if cfg.tint:
            self._prepare_real(fwd, left, up)

    def _angle(self, radius):
        """Angle from the optical axis of a point at this radius (in focal lengths)."""
        k1, k2 = self.cfg.k1, self.cfg.k2
        theta = radius
        if k1 or k2:
            for _ in range(20):
                theta = radius / (1 + k1 * theta ** 2 + k2 * theta ** 4)
        return theta

    def project(self, fwd, left, up):
        """Project points given in the car frame (rear axle, meters) to pixels.

        Returns (u, v, visible) arrays.
        """
        cfg = self.cfg
        fwd = np.asarray(fwd, float) - cfg.forward_offset
        left = np.asarray(left, float)
        if cfg.yaw_left:
            a = math.radians(cfg.yaw_left)
            fwd, left = fwd * math.cos(a) + left * math.sin(a), -fwd * math.sin(a) + left * math.cos(a)
        up = np.asarray(up, float) - cfg.height_above_ground
        p = math.radians(cfg.pitch_down)
        xc = -left
        yc = -(fwd * math.sin(p) + up * math.cos(p))
        zc = fwd * math.cos(p) - up * math.sin(p)
        norm = np.sqrt(xc ** 2 + yc ** 2 + zc ** 2) + 1e-12
        theta = np.arccos(np.clip(zc / norm, -1, 1))
        phi = np.arctan2(yc, xc)
        r = self.focal * (theta + cfg.k1 * theta ** 3 + cfg.k2 * theta ** 5)
        u = self.cx + r * np.cos(phi)
        v = self.cy + r * np.sin(phi)
        return u, v, theta < math.radians(95)

    @staticmethod
    def _distance(thing) -> float:
        """From the rear axle of this car to the middle of a box or a CarBody [m]."""
        fwd, left = thing.middle if isinstance(thing, CarBody) else thing[:2]
        return math.hypot(fwd, left)

    def _far_to_near(self, things):
        return sorted(things, key=self._distance, reverse=True)

    def draw_things(self, frame, things, slope: float = 0.0):
        """Draw obstacles (tuples, see draw_boxes) and other cars (CarBody), the far ones first."""
        for thing in self._far_to_near(things):
            if isinstance(thing, CarBody):
                self.draw_car(frame, thing, slope)
            else:
                self.draw_boxes(frame, [thing], slope)
        return frame

    def draw_car(self, frame, body, slope: float = 0.0):
        """Draw another car. Returns its box in the picture (x1, y1, x2, y2), or None when it is not seen."""
        a, b = math.cos(slope), math.sin(slope)
        p = body.points
        fwd, left, up = p[:, 0] * a + p[:, 2] * b, p[:, 1], p[:, 2] * a - p[:, 0] * b
        u, v, ok = self.project(fwd, left, up)
        lens = np.array([self.cfg.forward_offset, 0.0, self.cfg.height_above_ground])
        place = np.column_stack([fwd, left, up]) - lens
        ok = ok & (place[:, 0] > 0.004)
        if body.real:
            self._draw_shadow(frame, body.shadow())
        seen = []
        for layer, corners, color in body.faces():
            if not ok[corners].all():
                continue
            quad = place[corners]
            side = np.cross(quad[1] - quad[0], quad[3] - quad[0])
            if side @ quad.mean(axis=0) >= 0:
                continue                                     # this side looks away from the camera
            light = 0.72 + 0.28 * abs(side[2]) / (np.linalg.norm(side) + 1e-12)
            if body.real and abs(side[2]) < 0.5 * np.linalg.norm(side):
                light = 0.62 + 0.26 * abs(side[0]) / (np.linalg.norm(side) + 1e-12)          # the lamps are above and behind
            seen.append((layer, -np.linalg.norm(quad.mean(axis=0)), corners, tuple(int(c * light) for c in color)))
        for *_, corners, color in sorted(seen, key=lambda f: f[:2]):
            poly = np.round(np.column_stack([u[corners], v[corners]]) * 16).astype(np.int32)
            cv2.fillPoly(frame, [poly], color, cv2.LINE_AA, shift=4)
        if not seen:
            return None
        used = np.unique(np.concatenate([corners for _, _, corners, _ in seen]))
        x1, x2 = np.clip([u[used].min(), u[used].max()], 0, self.cfg.width)
        y1, y2 = np.clip([v[used].min(), v[used].max()], 0, self.cfg.height)
        return (float(x1), float(y1), float(x2), float(y2)) if x2 - x1 >= 1 and y2 - y1 >= 1 else None

    def _draw_shadow(self, frame, ground):
        """The dark place under a car, with a soft edge."""
        u, v, ok = self.project(*ground.T)
        if not ok.all():
            return
        x1, y1 = np.maximum(np.floor([u.min(), v.min()]).astype(int) - 4, 0)
        x2, y2 = np.minimum(np.ceil([u.max(), v.max()]).astype(int) + 5, (self.cfg.width, self.cfg.height))
        if x2 - x1 < 2 or y2 - y1 < 2:
            return
        mask = np.zeros((y2 - y1, x2 - x1), np.uint8)
        poly = np.round(np.column_stack([u - x1, v - y1]) * 16).astype(np.int32)
        cv2.fillPoly(mask, [poly], 150, cv2.LINE_AA, shift=4)
        mask = cv2.GaussianBlur(mask, (5, 5), 0)
        part = frame[y1:y2, x1:x2]
        part[:] = cv2.multiply(part, cv2.merge([255 - mask] * 3), scale=1 / 255)

    def draw_boxes(self, frame, boxes, slope: float = 0.0):
        """Draw upright boxes (obstacles) on the frame.

        boxes: list of (fwd, left, size, color) or (fwd, left, size, color, foot) in the car frame, foot = how much
        higher the box stands than the car [m]. slope: the car itself points up a hill [rad]. Farther boxes first.
        """
        a, b = math.cos(slope), math.sin(slope)
        for fwd, left, size, color, *foot in sorted(boxes, key=lambda box: -math.hypot(box[0], box[1])):
            foot = foot[0] if foot else 0.0
            if fwd - size / 2 <= self.cfg.forward_offset + 0.005:
                continue  # behind or touching the camera
            base = np.array([fwd, left, 0.0]) + size * _BOX_BASE
            # all the edges at once, in small steps: straight 3D edges bend like a fisheye lens bends them
            pts = np.array([fwd, left, 0.0]) + size * _BOX_EDGES
            up = pts[..., 2] + foot
            u, v, ok = self.project(pts[..., 0] * a + up * b, pts[..., 1], up * a - pts[..., 0] * b)
            polygons = np.round(np.stack([u, v], axis=-1) * 16).astype(np.int32)
            center = [np.hypot(*(base[k] + base[(k + 1) % 4])[:2]) / 2 for k in range(4)] + [0.0]      # the top is last
            for k in sorted(range(5), key=lambda k: -center[k]):
                if ok[k].all():
                    shade = 1.0 if k == 4 else 0.75 + 0.25 * (k % 2)
                    cv2.fillPoly(frame, [polygons[k]], tuple(int(ch * shade) for ch in color), cv2.LINE_AA, shift=4)
        return frame

    def render(self, texture, origin, floor_color, x, y, heading, noise_std=3.0):
        """Render one FPV frame for a car at (x, y) [m] facing `heading` [rad]."""
        x0, y1, ppm = origin
        c, s = math.cos(heading), math.sin(heading)
        map_x = cv2.addWeighted(self._fwd, c * ppm, self._left, -s * ppm, (x - x0) * ppm)
        map_y = cv2.addWeighted(self._fwd, -s * ppm, self._left, -c * ppm, (y1 - y) * ppm)
        ground = cv2.remap(texture, map_x, map_y, cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_CONSTANT, borderValue=floor_color)

        frame = np.zeros((self.cfg.height, self.cfg.width, 3), np.uint8)
        n, first = self._flat_room_rows, self._first_ground_row
        cv2.copyTo(self._room_picture(heading, rows=n), self._background[:n], frame[:n])
        cv2.copyTo(ground, self._ground[first:], frame[first:])
        return frame if noise_std <= 0 else self.add_noise(frame, noise_std)

    def _room_picture(self, heading, slope: float = 0.0, rows: int = None):
        """The room around the track, as every pixel sees it. slope: the car points up a hill [rad]. rows: only the
        first rows of the picture."""
        turn = (-heading % (2 * math.pi)) / (2 * math.pi) * self._room_width
        map_x = cv2.add(self._room_x[:rows], turn)
        map_y = cv2.scaleAdd(self._room_tilt[:rows], -slope, self._room_y[:rows]) if slope else self._room_y[:rows]
        return cv2.remap(self.panorama, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def render_hills(self, texture, origin, floor_color, terrain, x, y, heading, things=()):
        """Like render(), on a track with hills, without noise. things: as in draw_things."""
        if self._hill_view is None:
            self._hill_view = HillView(self)
        view, (x0, y1, ppm) = self._hill_view, origin
        inverse, dx, dy, eye, slope = view.look(terrain, x, y, heading)
        distance = cv2.divide(1.0, cv2.max(inverse, 1 / FARTHEST))
        map_x = cv2.multiply(distance, dx, scale=ppm) + float((eye[0] - x0) * ppm)
        map_y = cv2.multiply(distance, dy, scale=-ppm) + float((y1 - eye[1]) * ppm)
        ground = cv2.remap(texture, map_x, map_y, cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_CONSTANT, borderValue=floor_color)
        mask = ((inverse > 1 / FARTHEST) & view.seen[view.top:]).astype(np.uint8)
        frame = np.zeros((self.cfg.height, self.cfg.width, 3), np.uint8)
        n = view.room_rows
        cv2.copyTo(self._room_picture(heading, slope, n), self._background[:n], frame[:n])
        cv2.copyTo(ground, mask, frame[view.top:])
        for thing in self._far_to_near(things):
            self.draw_things(frame, [thing], slope)
            # the top of a hill that is nearer than the thing hides it
            near = max(self._distance(thing) - 0.05, 0.05)
            cv2.copyTo(ground, mask & (inverse > 1 / near).astype(np.uint8), frame[view.top:])
        return frame

    NOISE_MARGIN = 128               # [px] how far the noise picture is moved between frames

    def add_noise(self, frame, noise_std=3.0):
        """Lens vignetting and sensor noise, applied after everything is drawn."""
        frame = cv2.multiply(frame, self.vignette, dtype=cv2.CV_8U)
        if noise_std <= 0:
            return frame
        # New random numbers for every pixel of every frame took more than half of the time of a frame. One big
        # picture of noise is made once, and every frame takes another part of it.
        h, w = frame.shape[:2]
        if noise_std not in self._noise:
            size = (h + self.NOISE_MARGIN, w + self.NOISE_MARGIN, 3)
            self._noise[noise_std] = np.rint(self._rng.normal(0, noise_std, size)).astype(np.int16)
        top, left = self._rng.integers(0, self.NOISE_MARGIN + 1, 2)
        return cv2.add(frame, self._noise[noise_std][top:top + h, left:left + w], dtype=cv2.CV_8U)

    # ------------------------------------------------------------- the real car's picture
    FAR = 0.45          # ground farther than this is drawn from a small copy of the track: no flicker [m]

    def _prepare_real(self, fwd, left, up):
        """Precompute what render_real needs: rows with ground, near / far split, the direction of every pixel for the room."""
        from amazing_race.sim.real_car import tint_map
        from amazing_race.sim.room import BINS
        cfg = self.cfg
        rows = np.flatnonzero(self.ground_mask.any(axis=1))
        self._ground_top = int(rows[0])
        distance = np.hypot(self.ground_fwd, self.ground_left)
        self._near = (self.ground_mask & (distance < self.FAR))[self._ground_top:]
        near_rows = np.flatnonzero(self._near.any(axis=1))
        self._near_top = int(near_rows[0])
        self._tint = tint_map(cfg.width, cfg.height), tint_map(cfg.width, cfg.height, mat=False)
        flat = np.hypot(fwd, left)
        self._room_bins = (np.arctan2(left, fwd) / (2 * math.pi) * BINS).astype(np.float32)
        self._room_tan = (up / flat).astype(np.float32)
        # panels are at least 20 cm away: their feet never reach the lowest rows of the picture
        self._room_rows = n = int(np.flatnonzero(self._room_tan.max(axis=1) > -cfg.height_above_ground / 0.20)[-1]) + 1
        self._small_bins, self._small_tan = (np.ascontiguousarray(a[:n:2, ::2]) for a in (self._room_bins, self._room_tan))

    def render_real(self, textures, origin, room, x, y, heading, yaw_rate=0.0, floor_color=(101, 110, 115)):
        """One picture of the real car's camera. textures: (track, the same track at 1/4 size)."""
        cfg = self.cfg
        x0, y1, ppm = origin
        c, s = math.cos(heading), math.sin(heading)
        top = self._ground_top
        fwd, left = self.ground_fwd[top:], self.ground_left[top:]
        map_x = (x - x0 + fwd * c - left * s).astype(np.float32) * ppm
        map_y = (y1 - y - fwd * s - left * c).astype(np.float32) * ppm
        far = cv2.remap(textures[1], (map_x - 1.5) / 4, (map_y - 1.5) / 4, cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_CONSTANT, borderValue=floor_color)
        n = self._near_top
        near = cv2.remap(textures[0], map_x[n:], map_y[n:], cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=floor_color)
        cv2.copyTo(near, self._near[n:].astype(np.uint8), far[n:])

        frame = np.empty((cfg.height, cfg.width, 3), np.uint8)
        frame[:] = (196, 200, 196)                      # ceiling
        ground = self.ground_mask[top:].astype(np.uint8)
        frame[top:][ground == 0] = floor_color
        cv2.copyTo(far, ground, frame[top:])
        camera = (x + cfg.forward_offset * c, y + cfg.forward_offset * s)
        n = self._room_rows
        if self.coarse_room:
            # every second pixel of the room, then enlarged: 4 times less work, and the room is not sharp anyway
            small = frame[:n:2, ::2].copy()
            there = room.render(small, *camera, heading, cfg.height_above_ground, self._small_bins, self._small_tan)
            size = small.shape[1] * 2, small.shape[0] * 2
            # smooth edges; and far things are not sharp in this camera
            small = cv2.blur(cv2.resize(small, size, interpolation=cv2.INTER_LINEAR), (3, 3))[:n, :cfg.width]
            there = cv2.resize(there.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST)[:n, :cfg.width]
            cv2.copyTo(small, there, frame[:n])
        else:
            room.render(frame[:n], *camera, heading, cfg.height_above_ground, self._room_bins[:n], self._room_tan[:n])
        frame = cv2.GaussianBlur(frame, (3, 3), 0)       # a cheap lens: no hard pixel edges

        blur = abs(yaw_rate) * cfg.exposure * self.focal
        if blur >= 1.5:
            frame = cv2.blur(frame, (int(round(blur)) | 1, 1))
        blue, green, red = cv2.split(frame)
        pink = cv2.compare(red, cv2.add(green, 25), cv2.CMP_GT)
        colored = cv2.multiply(frame, self._tint[0], dtype=cv2.CV_8U)
        frame = cv2.multiply(frame, self._tint[1], dtype=cv2.CV_8U)
        cv2.copyTo(colored, pink, frame)
        return self.compress(frame)

    def compress(self, frame, broken: bool = False):
        """Video compression. broken: the first pictures after a WiFi freeze - blocks in the wrong place."""
        if broken:
            frame = frame.copy()
            h, w = frame.shape[:2]
            for _ in range(60):
                bw, bh = int(self._rng.integers(2, 8)) * 16, 16
                bx, by = int(self._rng.integers(0, w - bw)), int(self._rng.integers(0, h // 16)) * 16
                shift = int(np.clip(bx + self._rng.integers(-40, 41), 0, w - bw))
                block = frame[by:by + bh, shift:shift + bw].copy()
                frame[by:by + bh, bx:bx + bw][:block.shape[0]] = block
        if self.cfg.jpeg_quality:
            ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, self.cfg.jpeg_quality])
            frame = cv2.imdecode(data, cv2.IMREAD_COLOR)
        return frame
