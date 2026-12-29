"""Connects the driver's own program, the one for the real car, to the car of another computer."""

import time

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from amazing_race.app.join_window import find_car
from amazing_race.link.bridge import Bridge, change_address, has_address, is_here
from amazing_race.link.protocol import CAR_IP, VIDEO_PORT

RESTART = "Restart the computer before you drive the real car."


class BridgeThread(QThread):
    """Takes the address of the car, and keeps the bridge open until the window is closed."""

    changed = Signal(str, str)                # (headline, what to do)

    def __init__(self, host, parent=None, make=Bridge):
        super().__init__(parent)
        self.host, self.make = host, make
        self.stopping = False

    def run(self):
        """Runs in its own thread."""
        bridge, mine = None, False
        try:
            self.changed.emit("Looking for the car...", f"at {self.host}")
            find_car(self.host, VIDEO_PORT)
            if not has_address():
                self.changed.emit("Please say yes",
                                  "The computer asks for permission. This computer will answer to the address of the real car,\n"
                                  f"{CAR_IP}, only for programs on this computer, and only until you close this window.")
                mine = True
                change_address(True)
            if not is_here(self.host):        # the host itself listens on all its addresses: nothing to pass on
                bridge = self.make(self.host)
            while not self.stopping:
                self.changed.emit(*self._state(bridge))
                time.sleep(0.25)
        except (ConnectionError, PermissionError) as error:
            self.changed.emit("Not connected", str(error))
        except OSError as error:
            self.changed.emit("Not connected", f"Another program on this computer uses the ports of the car.\n{error}")
        finally:
            if bridge is not None:
                bridge.close()
            if mine and has_address():
                try:
                    change_address(False)
                except PermissionError:
                    pass                      # the window said it already: RESTART

    @staticmethod
    def _state(bridge) -> tuple:
        if bridge is None:
            return "Ready", "Start your own program now, like for the real car."
        if not (bridge.video or bridge.commands):
            return "Ready", "Start your own program now, like for the real car. Nothing has to change in it."
        return "Your program is connected", (f"Video: {'on' if bridge.video else 'off'}     "
                                             f"Commands: {'on' if bridge.commands else 'off'}")


class BridgeWindow(QWidget):
    """Says what to do next. Stays open while the program drives."""

    def __init__(self, host: str, make=Bridge):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f"My own program > the car at {host}")
        self.headline, self.text = QLabel("Connecting..."), QLabel()
        self.headline.setObjectName("title")
        for label in (self.headline, self.text):
            label.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setMinimumHeight(80)
        note = QLabel(f"Keep this window open while you drive. When you close it, the computer may ask again: say yes.\nIf not: {RESTART}")
        note.setObjectName("quiet")
        close = QPushButton("Disconnect")
        close.clicked.connect(self.close)
        bottom = QHBoxLayout()
        bottom.addWidget(note)
        bottom.addStretch()
        bottom.addWidget(close)
        page = QVBoxLayout(self)
        page.setContentsMargins(24, 20, 24, 20)
        page.setSpacing(12)
        page.addWidget(self.headline)
        page.addWidget(self.text)
        page.addLayout(bottom)
        self.link = BridgeThread(host, self, make)
        self.link.changed.connect(self.show_state)
        self.link.start()

    def show_state(self, headline: str, text: str):
        """What happens now."""
        self.headline.setText(headline)
        self.text.setText(text)

    def closeEvent(self, event):
        """Give the address back."""
        self.hide()
        self.link.changed.disconnect()
        self.link.stopping = True
        self.link.wait()
        super().closeEvent(event)
