"""The window, without a screen."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# a Linux machine without graphics libraries cannot load Qt; Windows must
QtWidgets = pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError) if os.name != "nt" else \
    __import__("PySide6.QtWidgets").QtWidgets

from amazing_race import __version__                      # noqa: E402
from amazing_race.__main__ import smoke_test              # noqa: E402
from amazing_race.app import window as app                # noqa: E402


@pytest.fixture
def window():
    qt = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = app.MainWindow()
    yield w
    w.close()
    qt.processEvents()


def wait_for_check(window):
    assert window.checker.wait(40000)
    QtWidgets.QApplication.processEvents()


def test_shows_the_version_and_a_track(window):
    assert __version__ in window.windowTitle()
    window.tracks.setCurrentIndex(window.tracks.findData("mountain"))
    assert "Expert" in window.tracks.currentText()
    assert "3 hills" in window.track_facts.text() and "4 obstacles" in window.track_facts.text()
    assert not window.map_view.pixmap().isNull() and not window.camera_view.pixmap().isNull()


def test_good_driver(window):
    window.check(str(app.TEMPLATE))
    assert not window.load_button.isEnabled()
    wait_for_check(window)
    assert "Template is ready" in window.result.text() and window.load_button.isEnabled()


def test_bad_driver_shows_the_error_and_the_window_goes_on(window, tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("import nothing_like_this\n", encoding="utf-8")
    window.check(str(bad))
    wait_for_check(window)
    assert "bad.py does not work" in window.result.text() and "Line 1" in window.result.text()
    assert window.load_button.isEnabled()


def test_save_template(window, tmp_path, monkeypatch):
    target = tmp_path / "mine.py"
    monkeypatch.setattr(app.QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    window.save_template()
    assert target.read_bytes() == app.TEMPLATE.read_bytes()


def test_smoke_test(tmp_path):
    result = tmp_path / "result.txt"
    assert smoke_test(str(result)) == 0, result.read_text(encoding="utf-8")
