"""The driver contract, and that the template driver follows it."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest

from amazing_race.api import Command, Detection, Observation

TEMPLATE = Path(__file__).parents[1] / "drivers" / "template_driver.py"


@pytest.fixture
def driver():
    spec = importlib.util.spec_from_file_location("template_driver", TEMPLATE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    d = module.TemplateDriver()
    d.reset()
    return d


def picture(mark_x=None):
    image = np.full((360, 640, 3), 230, np.uint8)
    if mark_x is not None:
        image[250:310, mark_x - 15:mark_x + 15] = 20
    return image


def test_command_is_clamped():
    assert Command(140, -90).checked() == Command(100, -50)


@pytest.mark.parametrize("bad", [None, "fast", float("nan"), float("inf")])
def test_command_must_be_a_number(bad):
    with pytest.raises(ValueError):
        Command(50, bad).checked()


def test_template_steers_to_the_mark(driver):
    assert driver.step(Observation(picture(250), 0, 0.04)).wheel < 50
    assert driver.step(Observation(picture(390), 0, 0.04)).wheel > 50


def test_template_keeps_the_wheel_without_marks(driver):
    before = driver.step(Observation(picture(390), 0, 0.04)).wheel
    assert driver.step(Observation(picture(), 0.04, 0.04)).wheel == before


def test_template_slows_down_behind_a_car(driver):
    free = driver.step(Observation(picture(320), 0, 0.04))
    behind = driver.step(Observation(picture(320), 0, 0.04, [Detection(260, 150, 380, 280, 0.9)]))
    assert behind.speed < free.speed
