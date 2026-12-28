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

NAMES = ["Ex4 lane follower", "Template"]
PATHS = [str(BUILT_IN[n]) for n in NAMES]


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
    window = RaceWindow(PATHS, NAMES, {"track": "oval", "laps": 1, "time_limit": 1.0, "seed": 1}, countdown=1)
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
    assert window.height() <= 700                     # fits on a small laptop screen (768 px, with a taskbar)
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
    assert not main.race_button.isEnabled() and main.race_window.names == ["Racer", "Ex4 lane follower"]
    main.race_window.close()
    until(qt, main.race_button.isEnabled)
    main.blue.setCurrentIndex(0)
    main.start_race()
    assert len(main.race_window.paths) == 1
    main.close()


def test_the_network_window(qt):
    from test_link import free_ports, program
    import socket

    from amazing_race.app.live_window import LiveWindow
    control, video = free_ports(socket.SOCK_DGRAM), free_ports(socket.SOCK_STREAM)
    window = LiveWindow({"track": "class_mat", "laps": 1}, countdown=0,
                        server_options={"control_ports": control, "video_ports": video})
    until(qt, lambda: "Free driving" in window.headline.text())
    assert "waiting" in window.titles[0].text() and not window.pause_button.isEnabled()
    assert "Address of the car" in window.summary.text()
    window.race.server.ports = control, video
    with program(window.race.server, video=False) as car:
        car.drive(50, 40)
        until(qt, lambda: "commands on" in window.titles[0].text())
        window.toggle_pause()
        until(qt, lambda: "Race" in window.headline.text())
        assert "not in this race" in window.titles[1].text()
        window.stop_race()
        until(qt, lambda: "Free driving" in window.headline.text())
    window.close()


def test_join_a_race_with_a_driver_file(qt, tmp_path):
    """The whole way: a driver file, the network, the car, and back."""
    from test_link import free_ports
    import socket

    from amazing_race.app.join_window import JoinWindow, clean_address
    from amazing_race.app.live_window import LiveWindow
    assert clean_address(" rtsp://192.168.1.20:554/live ") == "192.168.1.20"
    assert clean_address("my-laptop.local") == "my-laptop.local"
    assert clean_address("") == clean_address("a b") == clean_address("-x") == ""
    control, video = free_ports(socket.SOCK_DGRAM), free_ports(socket.SOCK_STREAM)
    host = LiveWindow({"track": "class_mat", "laps": 1}, countdown=0,
                      server_options={"control_ports": control, "video_ports": video})
    until(qt, lambda: "Free driving" in host.headline.text())
    path = tmp_path / "straight.py"
    path.write_text("from amazing_race.api import Command, Driver\nclass S(Driver):\n    def step(self, obs):\n"
                    "        assert obs.image.shape == (360, 640, 3)\n        return Command(50, 60)\n", encoding="utf-8")
    guest = JoinWindow("127.0.0.1", str(path), "Straight", ports=(control[0], video[0]))
    until(qt, guest.drive_button.isEnabled)
    assert host.facts[0]["Speed"].text() == "0 %"               # the car stands until the driver says so
    guest.toggle()
    until(qt, lambda: "Speed 60 %" in guest.state.text() and host.facts[0]["Speed"].text() in ("59 %", "60 %", "61 %"))
    guest.toggle()
    until(qt, lambda: host.facts[0]["Speed"].text() == "0 %")
    guest.close()
    host.close()


def test_join_where_no_car_is(qt):
    from amazing_race.app.join_window import JoinWindow
    from test_link import free_ports
    import socket
    guest = JoinWindow("127.0.0.1", PATHS[1], "Template", ports=(free_ports(socket.SOCK_DGRAM)[0], free_ports(socket.SOCK_STREAM)[0]))
    until(qt, lambda: "no car is open there" in guest.view.text())
    assert not guest.drive_button.isEnabled()
    guest.close()


def test_a_picture_after_the_window_was_closed(qt):
    """The thread may still have a picture on the way when the user closes the window."""
    from amazing_race.app.live_window import LiveWindow
    from test_link import free_ports
    import socket
    host = LiveWindow({"track": "class_mat", "laps": 1},
                      server_options={"control_ports": free_ports(socket.SOCK_DGRAM), "video_ports": free_ports(socket.SOCK_STREAM)})
    until(qt, lambda: "Free driving" in host.headline.text())
    host.close()
    host.show_frame({})
