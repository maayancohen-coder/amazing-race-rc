"""Tests for track validation, saving, the track editor and the track menu."""

import json

import pytest

import amazing_race.sim.track as track_module
from amazing_race.sim.track import Track


@pytest.mark.parametrize("name", Track.available())
def test_every_track_in_the_folder_is_valid(name):
    track = Track.load(name)
    if track.photo:
        return                        # a real mat, copied from a photo: the design rules are for new tracks
    assert Track.validate_points(track.points, track.width) == []


def test_validation_explains_problems():
    assert "at least" in Track.validate_points([[0, 0], [1, 0], [1, 1]])[0]
    problems = Track.validate_points([[0, 0], [0.5, 0], [0.5, 0.3], [0, 0.3]])
    assert any("tight" in p for p in problems)
    assert any("too close" in p for p in problems)


def test_save_and_load(tmp_path, monkeypatch):
    points = Track.load("oval").points
    monkeypatch.setattr(track_module, "TRACKS_DIR", tmp_path)
    Track("mine", 0.30, points).save(points=points, obstacles=[{"at": 0.5, "offset": 0.05, "size": 0.04}])
    data = json.loads((tmp_path / "mine.json").read_text(encoding="utf-8"))
    assert data["name"] == "mine" and len(data["points"]) == len(points)
    loaded = Track.load(str(tmp_path / "mine.json"))
    assert len(loaded.obstacles) == 1
