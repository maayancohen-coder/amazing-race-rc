"""The race screen, without a screen."""

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name != "nt":
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
from PySide6.QtWidgets import QApplication                       # noqa: E402

from amazing_race.app.race_window import RaceWindow               # noqa: E402
from amazing_race.app.window import BUILT_IN, MainWindow          # noqa: E402

PATHS = [str(p) for p in BUILT_IN.values()]


@pytest.fixture
def qt():
    return QApplication.instance() or QApplication([])


def until(qt, condition, seconds=60):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "it took too long"
        qt.processEvents()
        time.sleep(0.005)


def test_a_match_from_the_countdown_to_the_winner(qt):
    window = RaceWindow(PATHS, list(BUILT_IN), {"track": "oval", "laps": 1, "time_limit": 1.0, "seed": 1}, countdown=1)
    until(qt, lambda: not window.views[1].pixmap().isNull())
    assert "Heat 1 of 2" in window.headline.text()
    until(qt, lambda: "Heat 2" in window.headline.text())
    # one second is often a draw
    until(qt, lambda: window.headline.text().startswith(("Winner", "Draw")))
    assert "Heat 2" in window.summary.text() and window.facts[0]["Lap"].text() == "1 / 1"
    window.close()


def test_pause_and_close_in_the_middle(qt):
    window = RaceWindow(PATHS[:1], ["Ex4"], {"track": "oval", "laps": 5}, countdown=0)
    until(qt, lambda: "0." in window.headline.text())
    window.toggle_pause()
    until(qt, lambda: "Paused" in window.headline.text())
    window.toggle_pause()
    until(qt, lambda: "Paused" not in window.headline.text())
    window.show()
    assert window.height() <= 690                     # fits on a small laptop screen (768 px, with a taskbar)
    race = window.race
    window.close()
    assert not race.isRunning()


def test_a_driver_that_cannot_be_loaded(qt, tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("import nothing_like_this\n", encoding="utf-8")
    window = RaceWindow([str(bad)], ["Bad"], {"track": "oval"}, countdown=0)
    until(qt, lambda: "stopped" in window.headline.text())
    assert "Line 1" in window.summary.text()
    window.close()


def test_start_a_race_from_the_main_window(qt):
    main = MainWindow()
    main.start_race()
    assert not main.race_button.isEnabled() and main.race_window.names == ["Ex4 lane follower", "Template"]
    main.race_window.close()
    until(qt, main.race_button.isEnabled)
    main.blue.setCurrentIndex(0)
    main.start_race()
    assert len(main.race_window.paths) == 1
    main.close()
