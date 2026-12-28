"""The main window: choose a track, load a driver and check it."""

import shutil
import sys
from pathlib import Path

import cv2
from PySide6.QtCore import QSettings, QStandardPaths, Qt, QThread, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QPushButton, QVBoxLayout, QWidget)

from amazing_race import __version__
from amazing_race.app.check import check_driver, first_picture
from amazing_race.race.driver_process import DriverError
from amazing_race.sim.simulator import Simulator
from amazing_race.sim.track import LEVELS, Track

TITLE = "The Amazing Race"
# the folder of the program: PyInstaller unpacks the files to sys._MEIPASS
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
TEMPLATE = ROOT / "drivers" / "template_driver.py"
ICON = ROOT / "packaging" / "app.ico"

STYLE = """
QWidget { background: #14181d; color: #e8ecf0; font-family: "Segoe UI", sans-serif; font-size: 14px; }
QLabel#title { font-size: 26px; font-weight: 600; }
QLabel#quiet { color: #93a0ad; }
QFrame#card { background: #1c222a; border-radius: 10px; }
QFrame#card QLabel { background: transparent; }
QLabel#result { font-size: 16px; }
QPushButton, QComboBox { background: #2a323c; border: 1px solid #3a4550; border-radius: 6px; padding: 8px 16px; }
QPushButton:hover, QComboBox:hover { background: #35404c; }
QPushButton:focus, QComboBox:focus { border-color: #ffb000; }
QPushButton#main { background: #ffb000; color: #14181d; font-weight: 600; border: none; }
QPushButton#main:hover { background: #ffc23d; }
QPushButton:disabled { background: #232a32; color: #66717d; }
"""


def to_pixmap(picture) -> QPixmap:
    """An OpenCV picture (BGR) for Qt."""
    height, width = picture.shape[:2]
    rgb = cv2.cvtColor(picture, cv2.COLOR_BGR2RGB)
    return QPixmap.fromImage(QImage(rgb.data, width, height, 3 * width, QImage.Format.Format_RGB888).copy())


class CheckThread(QThread):
    """Checks a driver in the background: starting a process takes seconds, and the window must not freeze."""

    passed = Signal(str, float, float)      # name, wheel, speed
    failed = Signal(str)

    def __init__(self, path, picture, parent=None):
        super().__init__(parent)
        self.path, self.picture = path, picture

    def run(self):
        """Runs in the other thread."""
        try:
            name, command = check_driver(self.path, self.picture)
        except DriverError as error:
            self.failed.emit(str(error))
        except Exception as error:          # our own bug: show it, do not leave the window waiting
            self.failed.emit(f"The check itself failed: {type(error).__name__}: {error}")
        else:
            self.passed.emit(name, command.wheel, command.speed)


class MainWindow(QMainWindow):
    """The first version of the app (M1)."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{TITLE} {__version__}")
        self.setWindowIcon(QIcon(str(ICON)))
        self.checker = None
        self.file_name = ""

        title = QLabel(TITLE)
        title.setObjectName("title")
        version = QLabel(f"Version {__version__}")
        version.setObjectName("quiet")
        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch()
        header.addWidget(version, alignment=Qt.AlignmentFlag.AlignBottom)

        self.tracks = QComboBox()
        self.tracks.setAccessibleName("Track")
        for level, names in Track.by_level().items():
            for name in names:
                self.tracks.addItem(f"{LEVELS[level]}: {name.replace('_', ' ')}", name)
        self.tracks.currentIndexChanged.connect(lambda: self.show_track(self.tracks.currentData()))
        self.track_facts = QLabel()
        self.track_facts.setObjectName("quiet")
        self.map_view, self.camera_view = QLabel(), QLabel()
        for view, width in ((self.map_view, 320), (self.camera_view, 512)):
            view.setFixedSize(width, 288)
            view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pictures = QHBoxLayout()
        pictures.addWidget(self.map_view)
        pictures.addWidget(self.camera_view)
        choose = QHBoxLayout()
        choose.addWidget(QLabel("Track"))
        choose.addWidget(self.tracks)
        choose.addWidget(self.track_facts)
        choose.addStretch()
        track_card = self._card(choose, pictures)

        self.load_button = QPushButton("Load a driver...")
        self.load_button.setObjectName("main")
        self.load_button.clicked.connect(self.choose_driver)
        self.template_button = QPushButton("Save a template driver...")
        self.template_button.clicked.connect(self.save_template)
        buttons = QHBoxLayout()
        buttons.addWidget(self.load_button)
        buttons.addWidget(self.template_button)
        buttons.addStretch()
        self.result = QLabel("No driver yet. Save the template to get a file to start from.")
        self.result.setObjectName("result")
        self.result.setWordWrap(True)
        self.result.setTextFormat(Qt.TextFormat.PlainText)       # names and errors come from a loaded file
        self.result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.result.setMinimumHeight(56)
        driver_card = self._card(buttons, self.result)

        page = QVBoxLayout()
        page.setContentsMargins(24, 20, 24, 24)
        page.setSpacing(16)
        page.addLayout(header)
        page.addWidget(track_card)
        page.addWidget(driver_card)
        body = QWidget()
        body.setLayout(page)
        self.setCentralWidget(body)
        self.show_track(self.tracks.currentData())

    @staticmethod
    def _card(*parts) -> QFrame:
        """A panel with these layouts and widgets, from top to bottom."""
        card = QFrame()
        card.setObjectName("card")
        inside = QVBoxLayout(card)
        inside.setContentsMargins(16, 16, 16, 16)
        inside.setSpacing(12)
        for part in parts:
            inside.addWidget(part) if isinstance(part, QWidget) else inside.addLayout(part)
        return card

    # ------------------------------------------------------------------------------------------ actions
    def show_track(self, name: str):
        """Draw the track from above and from the start line."""
        sim = Simulator(name)
        self.picture, _ = sim.reset()
        track = sim.track
        facts = [f"{track.length:.1f} m"]
        if track.hills:
            facts.append(f"{len(track.hills)} hill{'s' * (len(track.hills) > 1)}, up to {track.steepest:.0%} steep")
        if track.obstacles:
            facts.append(f"{len(track.obstacles)} obstacles")
        self.track_facts.setText("  |  ".join(facts))
        for view, picture in ((self.map_view, sim.render_topdown(320)), (self.camera_view, self.picture)):
            view.setPixmap(to_pixmap(picture).scaled(view.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                     Qt.TransformationMode.SmoothTransformation))

    def choose_driver(self):
        """Ask for a file and check it."""
        if not self.trusts_drivers():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Load a driver", self.documents(), "Driver (*.py)")
        if path:
            self.check(path)

    def trusts_drivers(self) -> bool:
        """The warning before the first driver (FR-10)."""
        settings = QSettings(TITLE, TITLE)
        if settings.value("driver_warning_seen", False, type=bool):
            return True
        answer = QMessageBox.warning(
            self, "Load only drivers you trust",
            "A driver is a program that runs on your computer and can do anything you can do.\n\n"
            "Load only files that you wrote, or that come from someone you trust.",
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Ok:
            return False
        settings.setValue("driver_warning_seen", True)
        return True

    def check(self, path: str):
        """Load the driver and ask it for one command, in the background."""
        self.file_name = Path(path).name
        self.load_button.setEnabled(False)
        self.result.setText(f"Checking {self.file_name}...")
        self.checker = CheckThread(path, self.picture, self)
        self.checker.passed.connect(self.show_command)
        self.checker.failed.connect(self.show_error)
        self.checker.finished.connect(lambda: self.load_button.setEnabled(True))
        self.checker.start()

    def show_command(self, name: str, wheel: float, speed: float):
        """The driver works."""
        self.result.setText(f"{name} is ready. At the start line it answers: Wheel {wheel:.0f} %, Speed {speed:.0f} %")

    def show_error(self, text: str):
        """The driver does not work: say why."""
        self.result.setText(f"{self.file_name} does not work.\n{text}")

    def save_template(self):
        """Give the user a driver file to start from (FR-11)."""
        path, _ = QFileDialog.getSaveFileName(self, "Save a template driver",
                                              str(Path(self.documents()) / "my_driver.py"), "Driver (*.py)")
        if not path:
            return
        try:
            shutil.copyfile(TEMPLATE, path)
        except OSError as error:
            self.result.setText(f"The file could not be saved: {error.strerror}")
        else:
            self.result.setText(f"Saved {Path(path).name}. Open it in an editor, change step(), and load it here.")

    @staticmethod
    def documents() -> str:
        """The user's Documents folder."""
        return QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)

    def closeEvent(self, event):
        """Wait for a running check, so that no driver process stays behind."""
        if self.checker is not None and self.checker.isRunning():
            self.hide()
            self.checker.wait()
        super().closeEvent(event)


def run() -> int:
    """Open the app; returns when the window is closed."""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setStyleSheet(STYLE)
    window = MainWindow()
    window.show()
    return app.exec()
