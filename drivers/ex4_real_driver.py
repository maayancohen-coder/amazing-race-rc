"""The driver of our Ex4 project with the settings of the real car: for the real car, and for the simulated one in the network.

It does not look for other cars or obstacles.
"""

from amazing_race.api import Command, Driver, Observation
from amazing_race.driving.controller import Controller
from amazing_race.driving.lane_detector import LaneDetector
from amazing_race.driving.profile import detector_config, profile_config


class Ex4RealDriver(Driver):
    name = "Ex4 for the real car"

    def reset(self):
        self.detector = LaneDetector(detector_config())
        # with loaded drivers nobody presses "go on" after the driver gave up, so it never gives up
        self.controller = Controller(profile_config(give_up_seconds=0.0))

    def step(self, obs: Observation) -> Command:
        decision = self.controller.step(self.detector.detect(obs.image), obs.dt)
        return Command(decision.wheel, decision.speed)
