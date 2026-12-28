"""The driver of our Ex4 project: finds the lane in the picture, and drives a racing line on it.

It does not look for other cars or obstacles.
"""

from amazing_race.api import Command, Driver, Observation
from amazing_race.driving.controller import Controller
from amazing_race.driving.lane_detector import LaneDetector


class Ex4Driver(Driver):
    name = "Ex4 lane follower"

    def reset(self):
        self.detector = LaneDetector()
        self.controller = Controller()

    def step(self, obs: Observation) -> Command:
        decision = self.controller.step(self.detector.detect(obs.image), obs.dt)
        return Command(decision.wheel, decision.speed)
