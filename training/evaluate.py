"""Check the model against the requirements NFR-4 and NFR-5, on the test tracks (not used in training).

    python training/evaluate.py
"""

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
from amazing_race.sim.world import World                    # noqa: E402
from amazing_race.vision.detector import TOP, Detector      # noqa: E402


def overlap(a, b):
    """Common area / whole area of two boxes."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    common = max(w, 0) * max(h, 0)
    return common / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - common)


def main():
    """The command line."""
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=Path, default=HERE / "data")
    a = p.parse_args()
    detector = Detector()

    # 1. the test pictures: found, missed and invented things, at the confidence that the app uses
    found, there, right, said = [0, 0], [0, 0], [0, 0], [0, 0]
    clean = false_alarms = 0
    for file in sorted((a.data / "images" / "test").glob("*.jpg")):
        road = cv2.imread(str(file))
        h, w = road.shape[:2]
        picture = np.vstack([np.zeros((TOP, w, 3), np.uint8), road])
        text = (a.data / "labels" / "test" / f"{file.stem}.txt").read_text().split("\n")
        truth = [[], []]
        for line in filter(None, text):
            kind, x, y, bw, bh = (float(v) for v in line.split())
            truth[int(kind)].append(((x - bw / 2) * w, (y - bh / 2) * h + TOP, (x + bw / 2) * w, (y + bh / 2) * h + TOP))
        result = detector.detect(picture)
        if not truth[0] and not truth[1]:
            clean += 1
            false_alarms += bool(result[0] or result[1])
        for kind in (0, 1):
            boxes = [(d.x1, d.y1, d.x2, d.y2) for d in result[kind]]
            there[kind] += len(truth[kind])
            said[kind] += len(boxes)
            found[kind] += sum(any(overlap(t, b) > 0.5 for b in boxes) for t in truth[kind])
            right[kind] += sum(any(overlap(t, b) > 0.5 for t in truth[kind]) for b in boxes)
    for kind, name in enumerate(("car", "obstacle")):
        print(f"{name:9} found {found[kind] / there[kind]:.1%} of {there[kind]}, right {right[kind] / said[kind]:.1%} of {said[kind]} boxes")
    print(f"false alarm in {false_alarms} of {clean} pictures with nothing in them ({false_alarms / max(clean, 1):.1%})")

    # 2. an opponent up to 0.6 m ahead on the road, like in a race
    seen = total = 0
    for track in ("wavy", "serpentine", "mountain"):
        world = World(track, cars=2, seed=1)
        n = len(world.track.centerline)
        for k in range(100):
            world.cars[0].place(k * n // 100)
            world.cars[1].place((k * n // 100 + int((0.13 + 0.47 * k / 99) / world.track.SPACING)) % n)
            seen += bool(detector.detect(world.pictures()[0])[0])
            total += 1
    print(f"opponent 0.13 to 0.60 m ahead: found in {seen / total:.1%} of {total} pictures")

    # 3. speed
    times = []
    for _ in range(60):
        start = time.perf_counter()
        detector.detect(picture)
        times.append(time.perf_counter() - start)
    print(f"one detection: {np.median(times) * 1000:.1f} ms")


if __name__ == "__main__":
    main()
