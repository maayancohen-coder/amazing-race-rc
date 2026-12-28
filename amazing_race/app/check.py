"""Check one driver: load it, show it the start of a track, and get its command (FR-7)."""

from amazing_race.api import Command, Observation
from amazing_race.race.driver_process import DriverProcess
from amazing_race.sim.simulator import Simulator


def first_picture(track: str, style: str = "white"):
    """What a car sees on the start line."""
    picture, _ = Simulator(track, style).reset()
    return picture


def check_driver(path, picture) -> tuple[str, Command]:
    """(name, command) of the driver in this file; raises DriverError."""
    with DriverProcess(path) as driver:
        driver.start()
        return driver.name, driver.step(Observation(image=picture, time=0.0, dt=0.04))
