"""Make labeled pictures for YOLO from the simulator (FR-28).

    python training/make_dataset.py --out training/data

Nobody marks anything by hand: the simulator draws every picture with and without each object, and the pixels that change
are the object. So an object that is half hidden, by another one or by a hill, gets a box of its visible part only.

The test pictures come from other tracks than the training pictures.
"""

import argparse
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
from amazing_race.sim.track import STYLES                        # noqa: E402
from amazing_race.sim.world import COLORS, World                 # noqa: E402

CLASSES = ["car", "obstacle"]
TRACKS = {"train": ["oval", "chicane", "class_mat", "hill", "two_hills"],
          "test": ["wavy", "serpentine", "slalom", "mountain"]}
SMALLEST = (8, 7)                # a smaller object is not labeled [px]
TOP = 120                        # YOLO looks only below this row: above it there is only the room [px]
CHANGED = 12                     # a pixel that changes by more than this belongs to the object


def random_scene(world, rng):
    """Put both cars and some obstacles on the track, like in a race."""
    me, other = world.cars
    track = world.track
    n, spacing, half = len(track.centerline), track.SPACING, track.width / 2

    def put(car, index, side, turn):
        car.place(index % n)
        x, y = track.centerline[index % n] + side * track.normal_left[index % n]
        car.state.x, car.state.y, car.state.heading = float(x), float(y), float(track.heading[index % n] + turn)

    at = int(rng.integers(n))
    put(me, at, rng.uniform(-0.7, 0.7) * half, rng.normal(0, 0.15))
    # mostly in the same direction and near, sometimes across the road or against it
    gap = 0.11 + rng.exponential(0.35)
    turn = rng.normal(0, 0.2) if rng.random() < 0.8 else rng.uniform(-math.pi, math.pi)
    put(other, at + int(gap / spacing), rng.uniform(-0.8, 0.8) * half, turn)
    other.color = COLORS[rng.integers(2)] if rng.random() < 0.6 else tuple(int(c) for c in rng.integers(20, 240, 3))
    me.others = [other] if rng.random() < 0.7 else []

    track.obstacles = []
    for _ in range(rng.choice([0, 1, 2, 3], p=[0.3, 0.35, 0.2, 0.15])):
        index = at + int((0.15 + rng.exponential(0.5)) / spacing)
        track.obstacles.append(track._make_obstacle({
            "at": index % n / n, "offset": float(rng.uniform(-0.8, 0.8) * half), "size": float(rng.uniform(0.03, 0.05)),
            "color": [int(c) for c in rng.integers(10, 245, 3)]}))
    return me


def boxes_of(car, clean):
    """[(class, x1, y1, x2, y2)] of everything this car sees."""
    found = []
    obstacles, others = car.track.obstacles, car.others
    for kind, everything in ((0, others), (1, obstacles)):
        for thing in list(everything):
            if kind == 0:
                car.others = [o for o in others if o is not thing]
            else:
                car.track.obstacles = [o for o in obstacles if o is not thing]
            without = car.render(noise=False)
            car.others, car.track.obstacles = others, obstacles
            ys, xs = np.nonzero(cv2.absdiff(clean, without)[TOP:].max(axis=2) > CHANGED)
            if not len(xs):
                continue
            box = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
            if box[2] - box[0] >= SMALLEST[0] and box[3] - box[1] >= SMALLEST[1]:
                found.append((kind, *box))
    return found


def make_part(job):
    """The pictures of one track in one style. Returns (pictures, objects)."""
    out, part, track, style, count, seed = job
    rng = np.random.default_rng(seed)
    world = World(track, style, cars=2, seed=seed)
    objects = 0
    for k in range(count):
        car = random_scene(world, rng)
        clean = car.render(noise=False)
        h, w = clean.shape[0] - TOP, clean.shape[1]
        boxes = boxes_of(car, clean)
        picture = car.camera.add_noise(clean)[TOP:]
        name = f"{rng.integers(1_000_000):06d}_{track}_{style}_{k:04d}"       # the number mixes the tracks in training
        cv2.imwrite(str(out / "images" / part / f"{name}.jpg"), picture, [cv2.IMWRITE_JPEG_QUALITY, 92])
        lines = [f"{c} {(x1 + x2) / 2 / w:.5f} {(y1 + y2) / 2 / h:.5f} {(x2 - x1) / w:.5f} {(y2 - y1) / h:.5f}"
                 for c, x1, y1, x2, y2 in boxes]
        (out / "labels" / part / f"{name}.txt").write_text("\n".join(lines), encoding="utf-8")
        objects += len(boxes)
    world.close()
    return count, objects


def main():
    """The command line."""
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path(__file__).parent / "data")
    p.add_argument("--train", type=int, default=3000)
    p.add_argument("--test", type=int, default=800)
    p.add_argument("--processes", type=int, default=2)
    a = p.parse_args()
    jobs = []
    for part, total in (("train", a.train), ("test", a.test)):
        for folder in ("images", "labels"):
            (a.out / folder / part).mkdir(parents=True, exist_ok=True)
        pairs = [(t, s) for t in TRACKS[part] for s in STYLES]
        jobs += [(a.out, part, t, s, math.ceil(total / len(pairs)), 1000 * (part == "test") + i) for i, (t, s) in enumerate(pairs)]
    done = objects = 0
    with ProcessPoolExecutor(a.processes) as pool:
        for count, found in pool.map(make_part, jobs):
            done, objects = done + count, objects + found
            print(f"\r{done} pictures, {objects} objects", end="", flush=True)
    (a.out / "data.yaml").write_text(f"path: {a.out.resolve().as_posix()}\ntrain: images/train\nval: images/test\nnames:\n"
                                     + "".join(f"  {i}: {n}\n" for i, n in enumerate(CLASSES)), encoding="utf-8")
    print()


if __name__ == "__main__":
    main()
