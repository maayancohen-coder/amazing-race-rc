"""A time trial or a match of two heats, also from the command line:

    python -m amazing_race.race.match drivers/ex4_driver.py                                   time trial
    python -m amazing_race.race.match drivers/racer_driver.py drivers/ex4_driver.py           two heats
    options: --track oval  --laps 3  --time 120  --style white  --seed 1  --video race.mp4
"""

import argparse
import sys
import time

import cv2

from amazing_race.race.driver_process import DriverError, DriverProcess
from amazing_race.race.heat import Heat
from amazing_race.race.rules import heat_winner, match_winner
from amazing_race.sim.track import Track
from amazing_race.sim.world import COLOR_NAMES, side_by_side
from amazing_race.vision.detector import Detector


def run_match(paths, track: str = "oval", on_frame=None, **options):
    """Race the driver files: one = a time trial, two = two heats with swapped starting places (FR-32).

    on_frame(heat number, heat) is called for every frame. Returns (names, results of every heat, winner).
    Raises DriverError when a file cannot be loaded."""
    cv2.setNumThreads(1)                              # every car has its own drawing thread (World.pictures)
    detector = Detector()
    drivers = [DriverProcess(p) for p in paths]
    try:
        for driver in drivers:
            driver.start()
        heats = []
        for number in range(len(drivers)):
            for driver in drivers:
                if not driver.running:                # it failed in the last heat: it gets another chance
                    driver.start()
            heat = Heat(track, drivers, front=number, detector=detector, **options)
            try:
                more = True
                while more:
                    if on_frame:
                        on_frame(number, heat)
                    more = heat.step()
            finally:
                heat.close()
            heats.append(heat.results)
        return [d.name for d in drivers], heats, match_winner(heats)
    finally:
        for driver in drivers:
            driver.close()


def report(names, heats, winner) -> str:
    """The results as text."""
    def seconds(value):
        return "-" if value is None else f"{value:.2f}"

    lines = []
    for number, results in enumerate(heats, 1):
        won = heat_winner(results)
        lines.append(f"Heat {number}")
        for i, (name, r) in enumerate(zip(names, results)):
            place = "DNF " if r.dnf else "won " if won == i and len(results) > 1 else "    "
            lines.append(f"  {place}{COLOR_NAMES[i]:5}{name:22} laps {len(r.lap_times)}  time {seconds(r.total_time):>7}"
                         f"  best lap {seconds(r.best_lap):>6}  off track {r.off_track}  put back {r.put_back}"
                         f"  contacts {r.contacts}  penalties {r.penalties}  obstacles {r.obstacles_hit}  late {r.late_frames}")
            if r.dnf:
                lines.append(f"      {r.error}")
    if len(names) > 1:
        lines.append("Draw" if winner is None else f"Winner: {names[winner]} ({COLOR_NAMES[winner]})")
    return "\n".join(lines)


def main(arguments=None) -> int:
    """The command line."""
    p = argparse.ArgumentParser(prog="python -m amazing_race.race.match")
    p.add_argument("drivers", nargs="+", help="one or two driver files")
    p.add_argument("--track", default="oval", choices=Track.available())
    p.add_argument("--laps", type=int, default=3)
    p.add_argument("--time", type=float, default=120.0, help="the longest time of a heat [s]")
    p.add_argument("--style")
    p.add_argument("--seed", type=int)
    p.add_argument("--video", help="save what both cars see to this .mp4 file")
    a = p.parse_args(arguments)
    if len(a.drivers) > 2:
        p.error("one or two drivers")
    writer = []

    def film(number, heat):
        picture = side_by_side(heat.pictures)
        if not writer:
            size = picture.shape[1], picture.shape[0]
            writer.append(cv2.VideoWriter(a.video, cv2.VideoWriter_fourcc(*"mp4v"), 25, size))
        cv2.putText(picture, f"Heat {number + 1}   {heat.time:.1f} s   laps " +
                    " : ".join(str(len(r.lap_times)) for r in heat.results), (12, 28), 0, 0.8, (20, 20, 220), 2, cv2.LINE_AA)
        writer[0].write(picture)

    started = time.monotonic()

    def show(number, heat):
        if heat.frame % 25 == 0:                      # once in a simulated second, always on the same line
            laps = " : ".join(str(len(r.lap_times)) for r in heat.results)
            late = " : ".join(str(r.late_frames) for r in heat.results)
            print(f"\rHeat {number + 1}  race time {heat.time:5.0f} s  laps {laps}  late {late}  "
                  f"(running for {time.monotonic() - started:.0f} s)   ", end="", flush=True)
        if a.video:
            film(number, heat)

    print("Loading the drivers and the track...", flush=True)
    try:
        result = run_match(a.drivers, a.track, show, laps=a.laps, time_limit=a.time, style=a.style,
                           seed=a.seed)
    except DriverError as error:
        print(f"\nA driver could not be loaded: {error}")
        return 1
    finally:
        if writer:
            writer[0].release()
    print("\n\n" + report(*result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
