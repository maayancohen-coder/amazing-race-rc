"""The main window: choose a track and the drivers, load a driver, and start a race."""

import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths, Qt, QThread, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QMessageBox, QPushButton, QVBoxLayout, QWidget)

from amazing_race import __version__
from amazing_race.app.check import check_driver
from amazing_race.app.bridge_window import BridgeWindow
from amazing_race.app.join_window import JoinWindow, clean_address
from amazing_race.app.live_window import LiveWindow
from amazing_race.app.pictures import to_pixmap
from amazing_race.app.race_window import RaceWindow
from amazing_race.race.driver_process import DriverError
from amazing_race.sim.simulator import Simulator
from amazing_race.sim.track import LEVELS, Track

TITLE = "The Amazing Race"
# the folder of the program: PyInstaller unpacks the files to sys._MEIPASS
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
TEMPLATE = ROOT / "drivers" / "template_driver.py"
BUILT_IN = {"Racer": ROOT / "drivers" / "racer_driver.py",
            "Ex4 lane follower": ROOT / "drivers" / "ex4_driver.py", "Template": TEMPLATE}
NETWORK_DRIVERS = {"Ex4 for the real car": ROOT / "drivers" / "ex4_real_driver.py"}     # made for the camera of the real car
ICON = ROOT / "packaging" / "app.ico"

STYLE = """
QWidget { background: #14181d; color: #e8ecf0; font-family: "Segoe UI", "Helvetica Neue", sans-serif; font-size: 14px; }
QLabel#title { font-size: 26px; font-weight: 600; }
QLabel#quiet { color: #93a0ad; }
QFrame#card { background: #1c222a; border-radius: 10px; }
QFrame#card QLabel { background: transparent; }
QLabel#result { font-size: 16px; }
QPushButton, QComboBox, QLineEdit { background: #2a323c; border: 1px solid #3a4550; border-radius: 6px; padding: 8px 16px; }
QPushButton:hover, QComboBox:hover { background: #35404c; }
QPushButton:focus, QComboBox:focus, QLineEdit:focus { border-color: #ffb000; }
QPushButton#main { background: #ffb000; color: #14181d; font-weight: 600; border: none; }
QPushButton#main:hover { background: #ffc23d; }
QPushButton:disabled, QPushButton#main:disabled { background: #232a32; color: #66717d; }
"""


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
        self.tracks.setCurrentIndex(self.tracks.findData("class_mat"))       # the real one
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

        self.red, self.blue, self.laps = QComboBox(), QComboBox(), QComboBox()
        self.red.setAccessibleName("Red driver")
        self.blue.setAccessibleName("Blue driver")
        self.laps.setAccessibleName("Laps")
        self.blue.addItem("No second car (time trial)", None)
        for name, path in BUILT_IN.items():
            self.red.addItem(name, str(path))
            self.blue.addItem(name, str(path))
        self.blue.setCurrentIndex(self.blue.findText("Ex4 lane follower"))
        for laps in (1, 3, 5, 10):
            self.laps.addItem(f"{laps} lap{'s' * (laps > 1)}", laps)
        self.laps.setCurrentIndex(1)
        self.race_button = QPushButton("Race on this computer")
        self.race_button.clicked.connect(self.start_race)
        self.race_window = None
        race = QHBoxLayout()
        for label, box in (("Red", self.red), ("Blue", self.blue), ("Race", self.laps)):
            race.addWidget(QLabel(label))
            race.addWidget(box)
        race.addStretch()
        race.addWidget(self.race_button)

        self.live_button = QPushButton("Open the car to the network")
        self.live_button.setObjectName("main")
        self.live_button.clicked.connect(self.open_to_network)
        live_text = QLabel("Host: this computer becomes the car, on the track above. Others connect to it.")
        live_text.setObjectName("quiet")
        live = QHBoxLayout()
        live.addWidget(live_text)
        live.addStretch()
        live.addWidget(self.live_button)
        self.address, self.guest = QLineEdit(), QComboBox()
        self.address.setPlaceholderText("Address from the host")
        self.address.setAccessibleName("Address of the car")
        self.address.setMinimumWidth(270)
        self.address.returnPressed.connect(self.bridge)
        self.guest.setAccessibleName("Your driver")
        for name, path in NETWORK_DRIVERS.items():
            self.guest.addItem(name, str(path))
        self.join_button = QPushButton("Join a race")
        self.join_button.clicked.connect(self.join)
        self.bridge_button = QPushButton("Connect my own program")
        self.bridge_button.setObjectName("main")
        self.bridge_button.clicked.connect(self.bridge)
        self.join_window = self.bridge_window = None
        mine, guest = QHBoxLayout(), QHBoxLayout()
        for part in (QLabel("Guest:"), self.address, QLabel("Your program for the real car drives, without any change.")):
            mine.addWidget(part)
        for part in (QLabel("No program of your own? Choose a driver:"), self.guest):
            guest.addWidget(part)
        for row, button in ((mine, self.bridge_button), (guest, self.join_button)):
            row.addStretch()
            row.addWidget(button)
        live_card = self._card(live, mine, guest)

        self.load_button = QPushButton("Load a driver...")
        self.load_button.clicked.connect(self.choose_driver)
        self.template_button = QPushButton("Save a template driver...")
        self.template_button.clicked.connect(self.save_template)
        buttons = QHBoxLayout()
        buttons.addWidget(self.load_button)
        buttons.addWidget(self.template_button)
        buttons.addStretch()
        self.result = QLabel("Choose two drivers and start the race, or save the template to write your own.")
        self.result.setObjectName("result")
        self.result.setWordWrap(True)
        self.result.setTextFormat(Qt.TextFormat.PlainText)       # names and errors come from a loaded file
        self.result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.result.setMinimumHeight(56)
        driver_card = self._card(race, buttons, self.result)

        page = QVBoxLayout()
        page.setContentsMargins(24, 20, 24, 24)
        page.setSpacing(16)
        page.addLayout(header)
        page.addWidget(track_card)
        page.addWidget(live_card)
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
        """The driver works: it can race now, and Red gets it."""
        for box in (self.red, self.blue, self.guest):
            index = box.findData(self.checker.path)
            if index < 0:
                box.addItem(f"{name} ({self.file_name})", self.checker.path)
        for box in (self.red, self.guest):
            box.setCurrentIndex(box.findData(self.checker.path))
        self.result.setText(f"{name} is ready. At the start line it answers: Wheel {wheel:.0f} %, Speed {speed:.0f} %")

    def start_race(self):
        """Open the race window with the chosen drivers."""
        boxes = [box for box in (self.red, self.blue) if box.currentData() is not None]
        self.race_window = RaceWindow([box.currentData() for box in boxes], [box.currentText() for box in boxes],
                                      {"track": self.tracks.currentData(), "laps": self.laps.currentData()})
        self._show_race()

    def open_to_network(self):
        """Be the car for other computers."""
        self.race_window = LiveWindow({"track": self.tracks.currentData(), "laps": self.laps.currentData()})
        self._show_race()

    def join(self):
        """Drive a car in the network. This also works while this computer is the host."""
        address = clean_address(self.address.text())
        if not address:
            self.result.setText("Write the address that the host sees in the window of the car.")
            return
        self.join_window = JoinWindow(address, self.guest.currentData(), self.guest.currentText())
        self.join_window.setWindowIcon(self.windowIcon())
        self.join_button.setEnabled(False)
        self.join_window.destroyed.connect(self._join_closed)
        self.join_window.show()

    def bridge(self):
        """The user's own program drives a car in the network (FR-58)."""
        address = clean_address(self.address.text())
        if self.bridge_window is not None:
            return
        if not address:
            self.result.setText("Write the address that the host sees in the window of the car.")
            return
        self.bridge_window = BridgeWindow(address)
        self.bridge_window.setWindowIcon(self.windowIcon())
        self.bridge_button.setEnabled(False)
        self.bridge_window.destroyed.connect(self._bridge_closed)
        self.bridge_window.show()

    def _bridge_closed(self):
        self.bridge_window = None
        self.bridge_button.setEnabled(True)

    def _join_closed(self):
        self.join_window = None
        self.join_button.setEnabled(True)

    def _show_race(self):
        self.race_window.setWindowIcon(self.windowIcon())
        self.race_button.setEnabled(False)              # one race at a time: two would make each other late
        self.live_button.setEnabled(False)
        self.race_window.destroyed.connect(self._race_closed)
        self.race_window.show()

    def _race_closed(self):
        self.race_window = None
        self.race_button.setEnabled(True)
        self.live_button.setEnabled(True)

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
        """End a race and wait for a running check, so that no driver process stays behind."""
        if self.bridge_window is not None:
            self.bridge_window.destroyed.disconnect(self._bridge_closed)
            self.bridge_window.close()
        if self.join_window is not None:
            self.join_window.destroyed.disconnect(self._join_closed)
            self.join_window.close()
        if self.race_window is not None:
            self.race_window.destroyed.disconnect(self._race_closed)
            self.race_window.close()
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
