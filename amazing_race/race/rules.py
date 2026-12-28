"""Who wins (FR-30, FR-32, FR-34). No simulator here: only results in, winner out."""

from dataclasses import dataclass, field

PENALTY = 3.0                    # for hitting the other car from behind [s]


@dataclass
class CarResult:
    """What one car did in one heat. All times are simulated seconds."""

    laps_to_go: int              # the length of the heat in laps
    lap_times: list = field(default_factory=list)
    finish_time: float = None    # without penalties; None = did not finish the laps
    drove_for: float = 0.0       # until it finished, its driver failed, or the time was over
    distance: float = 0.0        # along the track, from the start line [m]
    penalties: int = 0           # contacts from behind
    contacts: int = 0            # with the other car
    off_track: int = 0
    put_back: int = 0
    obstacles_hit: int = 0
    late_frames: int = 0
    error: str = None            # why the driver was stopped (DNF)

    @property
    def dnf(self) -> bool:
        """The driver crashed or hung."""
        return self.error is not None

    @property
    def total_time(self) -> float:
        """The time that counts: with penalties."""
        return (self.finish_time if self.finish_time is not None else self.drove_for) + PENALTY * self.penalties

    @property
    def best_lap(self):
        """The fastest lap [s], or None."""
        return min(self.lap_times) if self.lap_times else None


def heat_winner(results):
    """The number of the car that won, or None for a draw. One car alone wins if it did not fail."""
    if len(results) == 1:
        return None if results[0].dnf else 0
    return _better(*(_heat_key(r) for r in results))


def _heat_key(result: CarResult):
    """Smaller is better: a car that finished beats one that did not, and a car without an error beats a DNF."""
    if result.finish_time is not None:
        return 0, round(result.total_time, 6)
    if not result.dnf:
        return 1, -round(result.distance, 3), result.penalties
    return 2, -round(result.distance, 3)


def match_winner(heats):
    """heats: the results of every heat, [[car 0, car 1], ...]. The number of the winner, or None for a draw."""
    if len(heats) == 1:
        return heat_winner(heats[0])
    won = [heat_winner(h) for h in heats]
    if won.count(0) != won.count(1):
        return 0 if won.count(0) > won.count(1) else 1
    return _better(*(_match_key([h[i] for h in heats]) for i in (0, 1)))


def _match_key(results):
    """After one win each: fewer DNFs, more laps, less time, better best lap."""
    best = [r.best_lap for r in results if r.best_lap is not None]
    return (sum(r.dnf for r in results), -sum(len(r.lap_times) for r in results),
            round(sum(r.total_time for r in results), 6), min(best, default=float("inf")))


def _better(a, b):
    return None if a == b else 0 if a < b else 1
