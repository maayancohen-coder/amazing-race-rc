"""The race on the screen: the camera of every car, the map, laps and times, and the result (FR-35, FR-38, FR-39)."""

import threading
import time

import cv2
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from amazing_race.app.pictures import to_pixmap
from amazing_race.race.driver_process import DriverError
from amazing_race.race.heat import DT
from amazing_race.race.match import run_match
from amazing_race.race.rules import heat_winner
from amazing_race.sim.world import COLOR_NAMES, COLORS

VIEW = (448, 252)                # the camera of a car on the screen [px]
MAP, MAP_HEIGHT = 340, 200       # the most that the map takes [px]
COUNTDOWN = 3                    # seconds before every heat


def with_boxes(picture, opponents, obstacles):
    """The camera picture in the size of the window, with what YOLO found (FR-27)."""
    small = cv2.resize(picture, VIEW, interpolation=cv2.INTER_AREA)
    scale = VIEW[0] / picture.shape[1]
    for boxes, color in ((obstacles, (0, 200, 255)), (opponents, (80, 230, 60))):
        for b in boxes:
            corner = int(b.x1 * scale), int(b.y1 * scale)
            cv2.rectangle(small, corner, (int(b.x2 * scale), int(b.y2 * scale)), color, 2)
            cv2.putText(small, f"{b.confidence:.0%}", (corner[0], corner[1] - 4), 0, 0.4, color, 1, cv2.LINE_AA)
    return small


def fitted(picture):
    """A tall map, smaller."""
    scale = min(1.0, MAP_HEIGHT / picture.shape[0])
    return cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else picture


class Stopped(Exception):
    """The user closed the race."""


class RaceThread(QThread):
    """Runs the match, not faster than real time. The window gets a frame only when it has drawn the last one."""

    frame = Signal(dict)
    done = Signal(object)        # (names, heats, winner)
    failed = Signal(str)

    def __init__(self, paths, options, parent=None, countdown: int = COUNTDOWN):
        super().__init__(parent)
        self.paths, self.options, self.countdown = paths, options, countdown
        self.go = threading.Event()           # cleared = pause
        self.go.set()
        self.stopping = False
        self.drawn = threading.Event()        # the window is ready for the next frame
        self.drawn.set()
        self._next = 0.0

    def stop(self):
        """Ask the race to end; wait() for it."""
        self.stopping = True
        self.go.set()

    def run(self):
        """Runs in its own thread."""
        try:
            self.done.emit(run_match(self.paths, on_frame=self._on_frame, **self.options))
        except Stopped:
            pass
        except DriverError as error:
            self.failed.emit(str(error))
        except Exception as error:            # our own bug: show it, do not leave the window waiting
            self.failed.emit(f"The race itself failed: {type(error).__name__}: {error}")

    def _on_frame(self, number, heat):
        if heat.frame == 0:
            for left in range(self.countdown, 0, -1):
                self._show(number, heat, str(left), must=True)
                self._sleep(1.0)
            self._next = time.monotonic()
        if not self.go.is_set():
            self._show(number, heat, "Paused", must=True)
            self.go.wait()
            self._next = time.monotonic()
        if self.stopping:
            raise Stopped
        self._show(number, heat, "")
        self._next += DT
        wait = self._next - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        elif wait < -0.5:                     # a slow computer: do not try to catch up later
            self._next = time.monotonic()

    def _sleep(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.stopping:
                raise Stopped
            time.sleep(0.02)

    def _show(self, number, heat, text, must=False):
        if must:
            self.drawn.wait(0.5)
        if not self.drawn.is_set():
            return
        self.drawn.clear()
        cars = []
        for i, (car, result, command) in enumerate(zip(heat.world.cars, heat.results, heat.commands)):
            cars.append({"laps": len(result.lap_times), "lap_time": car.state.lap_time, "best": result.best_lap,
                         "distance": result.distance, "wheel": command.wheel, "speed": command.speed,
                         "contacts": result.contacts, "penalties": result.penalties, "off": result.off_track,
                         "late": result.late_frames, "driving": heat.driving[i], "finish": result.finish_time,
                         "error": result.error})
        self.frame.emit({"heat": number, "time": heat.time, "text": text, "cars": cars, "laps": heat.laps,
                         "pictures": [None if p is None else with_boxes(p, *seen)
                                                                 for p, seen in zip(heat.pictures, heat.seen)], "map": fitted(heat.world.render_topdown(MAP))})


class RaceWindow(QWidget):
    """One race. Close it to go back to the main window."""

    FACTS = ["Lap", "Lap time", "Best lap", "Place", "Wheel", "Speed", "Contacts", "Penalties", "Off track", "Late frames"]

    def __init__(self, paths, names, options, countdown: int = COUNTDOWN):
        """names: of the drivers, to show; options: for run_match (track, laps, ...)."""
        super().__init__()
        self.paths, self.names, self.options, self.countdown = paths, names, options, countdown
        self.race = None
        self.setWindowTitle("Race")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._build(names)
        self.restart()

    def _build(self, names):
        """Put everything on the window."""
        self.headline = QLabel()
        self.headline.setObjectName("title")
        self.headline.setTextFormat(Qt.TextFormat.PlainText)
        self.pause_button = QPushButton("Pause")
        self.pause_button.clicked.connect(self.toggle_pause)
        self.again_button = again = QPushButton("Restart")
        again.clicked.connect(self.restart)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        top = QHBoxLayout()
        top.addWidget(self.headline)
        top.addStretch()
        for button in (self.pause_button, again, close):
            top.addWidget(button)

        self.views, self.facts, self.titles = [], [], []
        cars = QHBoxLayout()
        cars.setSpacing(16)
        for i, name in enumerate(names):
            cars.addWidget(self._car_card(i, name))
        self.map_view = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.map_view.setFixedSize(MAP, MAP_HEIGHT)
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        self.summary.setMinimumWidth(320)
        bottom = QHBoxLayout()
        bottom.addWidget(self.map_view)
        bottom.addWidget(self.summary, 1)

        page = QVBoxLayout(self)
        page.setContentsMargins(20, 16, 20, 16)
        page.setSpacing(12)
        page.addLayout(top)
        page.addLayout(cars)
        page.addLayout(bottom)

    def _car_card(self, i, name) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        inside = QVBoxLayout(card)
        b, g, r = COLORS[i]
        title = QLabel(f"{COLOR_NAMES[i]}: {name}")
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setStyleSheet(f"font-size: 16px; font-weight: 600; border-left: 6px solid rgb({r},{g},{b}); padding-left: 8px;")
        view = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        view.setFixedSize(*VIEW)
        inside.addWidget(title)
        inside.addWidget(view)
        grid, values = QGridLayout(), {}
        for n, fact in enumerate(self.FACTS):
            label, value = QLabel(fact), QLabel("-")
            label.setObjectName("quiet")
            value.setStyleSheet("font-weight: 600;")
            row, column = n // 2, n % 2 * 2
            grid.addWidget(label, row, column)
            grid.addWidget(value, row, column + 1)
            values[fact] = value
        inside.addLayout(grid)
        self.titles.append(title)
        self.views.append(view)
        self.facts.append(values)
        return card

    # ------------------------------------------------------------------------------------------------- the race
    def restart(self):
        """Start the match from the beginning."""
        self._end_race()
        self.headline.setText("Loading the drivers...")
        self.summary.setText("")
        self.pause_button.setText("Pause")
        self.pause_button.setEnabled(True)
        self.race = self._make_race()
        self.race.frame.connect(self.show_frame)
        self.race.done.connect(self.show_result)
        self.race.failed.connect(self.show_error)
        self.race.start()

    def _make_race(self) -> RaceThread:
        return RaceThread(self.paths, self.options, self, self.countdown)

    def _end_race(self):
        if self.race is not None:
            for signal in (self.race.frame, self.race.done, self.race.failed):
                signal.disconnect()
            self.race.stop()
            self.race.wait()
            self.race = None

    def toggle_pause(self):
        """Pause or go on."""
        if self.race.go.is_set():
            self.race.go.clear()
            self.pause_button.setText("Continue")
        else:
            self.race.go.set()
            self.pause_button.setText("Pause")

    def show_frame(self, f: dict):
        """Draw one moment of the race."""
        heat = f"Heat {f['heat'] + 1} of {len(self.names)}" if len(self.names) > 1 else "Time trial"
        self.headline.setText(f"{heat}   {f['text'] or format(f['time'], '.1f') + ' s'}")
        order = sorted(range(len(f["cars"])), key=lambda i: (f["cars"][i]["finish"] is None,
                                                             f["cars"][i]["finish"] or -f["cars"][i]["distance"]))
        for i, car in enumerate(f["cars"]):
            self._draw_camera(i, car, f["pictures"][i])
            values = {"Lap": f"{min(car['laps'] + 1, f['laps'])} / {f['laps']}" if f["laps"] else str(car["laps"] + 1), "Lap time": f"{car['lap_time']:.1f} s",
                      "Best lap": "-" if car["best"] is None else f"{car['best']:.2f} s",
                      "Place": str(order.index(i) + 1), "Wheel": f"{car['wheel']:.0f} %", "Speed": f"{car['speed']:.0f} %",
                      "Contacts": str(car["contacts"]), "Penalties": f"{car['penalties']} x 3 s", "Off track": str(car["off"]),
                      "Late frames": str(car["late"])}
            for fact, text in values.items():
                self.facts[i][fact].setText(text)
        self.map_view.setPixmap(to_pixmap(f["map"]))
        self.race.drawn.set()

    def _draw_camera(self, i, car, picture):
        view = self.views[i]
        if car["driving"] and picture is not None:
            view.setPixmap(to_pixmap(picture))
        elif car["error"]:
            view.setText("Did not finish")
        elif car["finish"] is not None:
            view.setText(f"Finished in {car['finish']:.2f} s")

    def show_result(self, result):
        """The match is over."""
        names, heats, winner = result
        self.pause_button.setEnabled(False)
        if len(names) == 1:
            r = heats[0][0]
            self.headline.setText("Did not finish" if r.finish_time is None else f"Finished in {r.finish_time:.2f} s")
        else:
            self.headline.setText("Draw" if winner is None else f"Winner: {COLOR_NAMES[winner]} ({names[winner]})")
        lines = []
        for number, results in enumerate(heats, 1):
            won = heat_winner(results)
            lines.append(f"Heat {number}" if len(names) > 1 else "Result")
            for i, r in enumerate(results):
                best = "-" if r.best_lap is None else f"{r.best_lap:.2f} s"
                how = "did not finish, " if r.finish_time is None else ""
                star = "  (won)" if len(names) > 1 and won == i else ""
                lines.append(f"  {COLOR_NAMES[i]}: {how}{r.total_time:.2f} s with penalties, {len(r.lap_times)} laps, best {best}{star}")
                if r.error:
                    lines.append(f"    {r.error}")
        self.summary.setText("\n".join(lines))

    def show_error(self, text: str):
        """The race could not run."""
        self.pause_button.setEnabled(False)
        self.headline.setText("The race stopped")
        self.summary.setText(text)

    def showEvent(self, event):
        """Open in the middle of the screen, never under the taskbar."""
        super().showEvent(event)
        self.adjustSize()
        free = self.screen().availableGeometry()
        title_bar = 32
        self.move(free.x() + max(0, (free.width() - self.width()) // 2),
                  free.y() + max(0, (free.height() - self.height() - title_bar) // 2))

    def closeEvent(self, event):
        """End the race, so that no driver process stays behind."""
        self.hide()
        self._end_race()
        super().closeEvent(event)
