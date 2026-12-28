"""The contract between the simulator and a driver (docs/DRIVER_API.md).

A driver file imports only from here:

    from amazing_race.api import Command, Driver, Observation

Other students' drivers depend on this file: do not change names or meanings.
"""

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import numpy as np

STRAIGHT = 50.0
MAX_REVERSE = -50.0


@dataclass(frozen=True)
class Detection:
    """The other car or an obstacle, as YOLO sees it in the picture. Pixels, (0, 0) = top left."""

    x1: float
    y1: float
    x2: float
    y2: float
    confidence: float            # 0..1

    @property
    def center_x(self) -> float:
        """The middle of the box, left to right."""
        return (self.x1 + self.x2) / 2

    @property
    def bottom(self) -> float:
        """The lower edge of the box: the bigger, the closer it is."""
        return self.y2

    @property
    def width(self) -> float:
        """The width of the box: the bigger, the closer it is."""
        return self.x2 - self.x1


@dataclass(frozen=True)
class Observation:
    """Everything a driver knows in one frame. There is no ground truth here, on purpose (FR-13)."""

    image: np.ndarray            # 360 x 640 x 3, BGR
    time: float                  # simulated seconds since the start of the heat
    dt: float                    # simulated seconds since the last frame
    opponents: list = field(default_factory=list)       # list of Detection: the other car
    obstacles: list = field(default_factory=list)       # list of Detection: boxes on the road


@dataclass(frozen=True)
class Command:
    """What the car should do until the next frame."""

    wheel: float = STRAIGHT      # 0 = full left, 50 = straight, 100 = full right
    speed: float = 0.0           # -50 = reverse, 0 = stop, 100 = full speed

    def checked(self) -> "Command":
        """The same command inside the allowed range; raises ValueError if a value is not a number (FR-14)."""
        try:
            wheel, speed = float(self.wheel), float(self.speed)
        except (TypeError, ValueError):
            raise ValueError(f"wheel and speed must be numbers, got {self.wheel!r} and {self.speed!r}") from None
        if not (math.isfinite(wheel) and math.isfinite(speed)):
            raise ValueError(f"wheel and speed must be normal numbers, got {wheel} and {speed}")
        return Command(min(max(wheel, 0.0), 100.0), min(max(speed, MAX_REVERSE), 100.0))


class Driver(ABC):
    """Inherit from this class to write a driver."""

    name: str = "Unnamed driver"

    def reset(self) -> None:
        """Called before every heat: forget the last race."""

    @abstractmethod
    def step(self, obs: Observation) -> Command:
        """Called for every frame: look at the picture, return Wheel and Speed."""
