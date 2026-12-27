"""The tuned settings of the Ex4 driver (from Ex4 src/replay.py)."""

import json
from pathlib import Path

from amazing_race.driving.controller import ControllerConfig

PROFILES = Path(__file__).parent / "profiles.json"


def profile_config(race=None, **override) -> ControllerConfig:
    """Today's real-car profile (amazing_race/driving/profiles.json), at the run's top speed so the runs compare fairly."""
    real = json.loads(PROFILES.read_text(encoding="utf-8"))["real"]
    race = race or {}
    kw = {**real.get("controller", {}), "mode": real.get("mode", "racing"),
          "max_speed": race.get("top_speed", real["top_speed"]), "corner_speed": real["corner_speed"],
          "give_up_seconds": real["give_up"], **override}
    return ControllerConfig(**kw)


def detector_config():
    """Today's real-car detector settings (amazing_race/driving/profiles.json, "detector")."""
    from amazing_race.driving.lane_detector import DetectorConfig
    return DetectorConfig(**json.loads(PROFILES.read_text(encoding="utf-8"))["real"].get("detector", {}))
