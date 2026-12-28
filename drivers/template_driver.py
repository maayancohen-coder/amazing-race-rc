"""A driver to start from: copy this file, change step(), and load it in the app.

It steers toward the middle of the dark marks in front of the car, and slows down behind another car.
It is simple on purpose. It drives the Easy tracks in white; on a hill it loses the line, and it does not look for
obstacles. Making it better is your part.
"""

import cv2
import numpy as np

from amazing_race.api import Command, Driver, Observation


class TemplateDriver(Driver):
    name = "Template"

    def reset(self):
        self.wheel = 50.0

    def step(self, obs: Observation) -> Command:
        height, width = obs.image.shape[:2]

        # 1. Look only at a strip of the road in front of the car, around the middle of the picture.
        left, right = width // 4, width * 3 // 4
        strip = obs.image[int(height * 0.65):int(height * 0.90), left:right]
        gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)

        # 2. Find the dark marks. If there are none, keep the last steering.
        _, xs = np.nonzero(gray < 80)
        if len(xs) > 30:
            error = (left + xs.mean() - width / 2) / (width / 2)      # -1 = far left, +1 = far right
            self.wheel = 50.0 + 80.0 * error

        # 3. Drive slower in a curve.
        speed = 35.0 - 0.4 * abs(self.wheel - 50.0)

        # 4. Another car close in front of us: slow down.
        for car in obs.opponents:
            if car.confidence > 0.5 and car.width > width * 0.12:
                speed = min(speed, 12.0)

        return Command(self.wheel, speed)
