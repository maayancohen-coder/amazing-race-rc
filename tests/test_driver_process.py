"""Loading a driver file in its own process: what works, and what every kind of bad driver does (FR-7, FR-8, FR-16)."""

from pathlib import Path

import numpy as np
import pytest

from amazing_race.api import Observation
from amazing_race.race.driver_process import DriverError, DriverProcess

TEMPLATE = Path(__file__).parents[1] / "drivers" / "template_driver.py"
OBS = Observation(np.full((360, 640, 3), 230, np.uint8), 0.0, 0.04)
HEAD = "from amazing_race.api import Command, Driver\n"


def driver_file(folder, step, head=HEAD):
    path = folder / "my_driver.py"
    path.write_text(f"{head}class Mine(Driver):\n    name = 'Mine'\n    def step(self, obs):\n        {step}\n",
                    encoding="utf-8")
    return path


def error_of(path, seconds=2.0):
    with DriverProcess(path) as driver, pytest.raises(DriverError) as caught:
        driver.start()
        driver.step(OBS, seconds)
    assert driver._process is None               # nothing is left running
    return str(caught.value)


def test_template_driver_works():
    with DriverProcess(TEMPLATE) as driver:
        driver.start()
        assert driver.name == "Template"
        assert driver.step(OBS).wheel == 50


def test_helper_file_and_hebrew_folder(tmp_path):
    folder = tmp_path / "הנהג שלי"
    folder.mkdir()
    (folder / "my_helper.py").write_text("SPEED = 33\n", encoding="utf-8")
    path = driver_file(folder, "return Command(50, my_helper.SPEED)", HEAD + "import my_helper\n")
    with DriverProcess(path) as driver:
        assert driver.start().step(OBS).speed == 33


def test_command_out_of_range_is_clamped(tmp_path):
    with DriverProcess(driver_file(tmp_path, "return Command(500, 500)")) as driver:
        command = driver.start().step(OBS)
    assert (command.wheel, command.speed) == (100, 100)


@pytest.mark.parametrize("step, expected", [
    ("return 1 / 0", "Line 5: ZeroDivisionError"),
    ("return 50, 30", "must return a Command"),
    ("return Command(50, None)", "must be numbers"),
    ("raise SystemExit", "SystemExit"),
    ("import os; os._exit(0)", "stopped by itself"),
    ("return Command(50,", "Line 5: SyntaxError"),
])
def test_bad_step_is_explained(tmp_path, step, expected):
    assert expected in error_of(driver_file(tmp_path, step))


def test_endless_loop_is_stopped(tmp_path):
    assert "did not answer" in error_of(driver_file(tmp_path, "while True: pass"), seconds=0.5)


def test_file_without_a_driver(tmp_path):
    path = tmp_path / "empty.py"
    path.write_text(HEAD, encoding="utf-8")
    assert "no driver" in error_of(path)


def test_two_drivers_in_a_file(tmp_path):
    path = driver_file(tmp_path, "return Command()")
    path.write_text(path.read_text() + "class Other(Mine):\n    pass\n", encoding="utf-8")
    assert "Mine, Other" in error_of(path)


def test_missing_file(tmp_path):
    assert "not found" in error_of(tmp_path / "nothing.py")
