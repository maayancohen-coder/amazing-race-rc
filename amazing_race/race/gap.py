"""Who leads, and by how many seconds: the time since the leader was at the place where the other car is now."""

from bisect import bisect_left


class Gap:
    """Feed it with every moment of a race."""

    STEP = 0.01                  # remember a place only after so much road [m]

    def __init__(self):
        self._been = [([], []), ([], [])]                    # for both cars: (distances, times), growing

    def update(self, time: float, distances) -> tuple:
        """(number of the car that leads, seconds between the cars); (None, 0.0) when they are at the same place."""
        for (places, times), distance in zip(self._been, distances):
            if not places or distance >= places[-1] + self.STEP:
                places.append(distance)
                times.append(time)
        if abs(distances[0] - distances[1]) < self.STEP:
            return None, 0.0
        leader = 0 if distances[0] > distances[1] else 1
        places, times = self._been[leader]
        i = min(bisect_left(places, distances[1 - leader]), len(places) - 1)
        return leader, max(0.0, time - times[i])
