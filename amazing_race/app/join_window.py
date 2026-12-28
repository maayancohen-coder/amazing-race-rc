"""Drive a car in the network with a driver file: the simulated car of another computer, or the real car."""

import re
import socket
import threading
import time

import cv2
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from amazing_race.api import Observation
from amazing_race.app.pictures import to_pixmap
from amazing_race.link.ex4_car_link import CarLink, CarLinkConfig
from amazing_race.link.protocol import CONTROL_PORT, VIDEO_PATH, VIDEO_PORT
from amazing_race.race.driver_process import ANSWER_SECONDS, DriverError, DriverProcess

VIEW = (640, 360)                # also the size of the picture that a driver gets [px]
NO_VIDEO = 2.0                   # no picture for this long: say so [s]


def clean_address(text: str) -> str:
    """The address without spaces and without what people copy with it; "" when it cannot be an address."""
    text = re.sub(r"^\w+://", "", text.strip()).split("/")[0].split(":")[0]
    return text if re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?", text) else ""


def find_car(address: str, port: int, seconds: float = 5.0):
    """Does anything answer at this address? Raises ConnectionError with the reason in simple words."""
    try:
        socket.create_connection((address, port), seconds).close()
    except ConnectionRefusedError:
        raise ConnectionError(f"The computer {address} answers, but no car is open there.\n"
                              "On that computer: Open the car to the network, and leave its window open.") from None
    except socket.gaierror:
        raise ConnectionError(f"The address {address} does not exist. Is it written correctly?") from None
    except OSError:
        raise ConnectionError(f"Nothing answers at {address}.\n"
                              "Is the address right? Are both computers in the same network?\n"
                              "On the other computer Windows may block the app: allow it in the firewall.") from None


class JoinThread(QThread):
    """Connects to the car and lets the driver drive it."""

    frame = Signal(dict)
    failed = Signal(str)
    stage = Signal(str)                       # what happens before the first picture

    def __init__(self, address, path, parent=None, ports=(CONTROL_PORT, VIDEO_PORT)):
        super().__init__(parent)
        self.address, self.path, self.ports = address, path, ports
        self.go = False                       # the car stands until the user says so
        self.stopping = False
        self.drawn = threading.Event()        # the window is ready for the next picture
        self.drawn.set()

    def run(self):
        """Runs in its own thread."""
        config = CarLinkConfig(ip=self.address, control_port=self.ports[0],
                               rtsp_url=f"rtsp://{self.address}:{self.ports[1]}{VIDEO_PATH}")
        try:
            self.stage.emit("Looking for the car")
            find_car(self.address, self.ports[1])
            self.stage.emit("The car answers. Starting your driver")
            with DriverProcess(self.path) as driver:
                driver.start()
                self.stage.emit("The driver is ready. Opening the video")
                with CarLink(config) as car:
                    self._drive(driver, car)
        except DriverError as error:
            self.failed.emit(f"The driver stopped, and the car too.\n{error}")
        except ConnectionError as error:
            text = str(error)
            if text.startswith("Cannot open the car's video"):     # for the real car; here we know more
                text = f"The car at {self.address} answers, but its video does not open. Do two other programs drive already?"
            self.failed.emit(text)
        except Exception as error:            # our own bug: show it
            self.failed.emit(f"The connection itself failed: {type(error).__name__}: {error}")

    def _drive(self, driver, car):
        start = last = None
        driving = False
        while not self.stopping:
            picture, when, _ = car.read(NO_VIDEO)
            if picture is None:
                car.drive(50, 0)
                self.frame.emit({"text": "No video. Is the other computer still there?", "picture": None})
                continue
            if self.go and not driving:
                driver.reset()                # it forgets what it saw while we waited
                start = last = when
            driving = self.go
            picture = cv2.resize(picture, VIEW, interpolation=cv2.INTER_AREA)
            wheel, speed = 50.0, 0.0
            if driving:
                driver.ask(Observation(picture, when - start, max(when - last, 1e-3)))
                command = driver.answer(ANSWER_SECONDS)
                last = when
                if command is not None:
                    wheel, speed = command.wheel, command.speed
            car.drive(wheel, speed)
            if self.drawn.is_set():
                self.drawn.clear()
                text = f"Wheel {wheel:.0f} %   Speed {speed:.0f} %" if driving else "Connected. The car stands."
                self.frame.emit({"text": f"{text}   Video {car.video_fps:.0f} pictures per second", "picture": picture})


class JoinWindow(QWidget):
    """What the car sees, and one button to drive and to stop."""

    def __init__(self, address: str, path: str, name: str, ports=(CONTROL_PORT, VIDEO_PORT)):
        """name: of the driver, to show."""
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f"Driving the car at {address}")
        title = QLabel(f"{name}  >  {address}")
        title.setObjectName("title")
        title.setTextFormat(Qt.TextFormat.PlainText)
        self.view = QLabel("Connecting...", alignment=Qt.AlignmentFlag.AlignCenter)
        self.view.setTextFormat(Qt.TextFormat.PlainText)
        self.view.setWordWrap(True)
        self.view.setFixedSize(*VIEW)
        self.state = QLabel()
        self.step, self.since = "Connecting", time.monotonic()
        self.clock = QTimer(self, interval=500)                    # shows that we still try
        self.clock.timeout.connect(self.show_waiting)
        self.clock.start()
        self.drive_button = QPushButton("Drive")
        self.drive_button.setObjectName("main")
        self.drive_button.setEnabled(False)
        self.drive_button.clicked.connect(self.toggle)
        bottom = QHBoxLayout()
        bottom.addWidget(self.state)
        bottom.addStretch()
        bottom.addWidget(self.drive_button)
        page = QVBoxLayout(self)
        page.setContentsMargins(20, 16, 20, 16)
        page.setSpacing(12)
        page.addWidget(title)
        page.addWidget(self.view)
        page.addLayout(bottom)
        self.link = JoinThread(address, path, self, ports)
        self.link.frame.connect(self.show_frame)
        self.link.failed.connect(self.show_error)
        self.link.stage.connect(self.show_stage)
        self.link.start()

    def toggle(self):
        """Drive, or stop the car."""
        self.link.go = not self.link.go
        self.drive_button.setText("Stop" if self.link.go else "Drive")

    def show_stage(self, text: str):
        """The next step of connecting."""
        self.step = text
        self.show_waiting()

    def show_waiting(self):
        """What we wait for, and how long already."""
        self.state.setText(f"{self.step}... {time.monotonic() - self.since:.0f} s")

    def show_frame(self, f: dict):
        """A new picture, or no video."""
        self.clock.stop()
        self.state.setText(f["text"])
        if f["picture"] is not None:
            self.view.setPixmap(to_pixmap(f["picture"]))
            self.drive_button.setEnabled(True)
            self.link.drawn.set()

    def show_error(self, text: str):
        """Not connected, or the driver failed."""
        self.clock.stop()
        self.view.setText(text)
        self.state.setText("Not connected")
        self.drive_button.setEnabled(False)

    def closeEvent(self, event):
        """Stop the car and the driver."""
        self.hide()
        self.clock.stop()
        for signal in (self.link.frame, self.link.failed, self.link.stage):
            signal.disconnect()
        self.link.stopping = True
        self.link.wait()
        super().closeEvent(event)
