"""The screen of the simulated car: where to connect, who is connected, and the race between them."""

import time
from types import SimpleNamespace

import cv2
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

from amazing_race.app.control_room import PAINT, QUIET, Radar, Screen
from amazing_race.app.full_speed import full_speed
from amazing_race.app.pictures import to_pixmap
from amazing_race.app.race_window import RaceThread, RaceWindow
from amazing_race.app.sounds import Sounds
from amazing_race.link.server import FRAME, CarServer, LiveHeat, addresses
from amazing_race.race.gap import Gap
from amazing_race.race.rules import PENALTY, heat_winner
from amazing_race.sim.world import COLOR_NAMES

FREE, START, RACE = "free", "start", "race"
SLOW = 20                        # fewer pictures per second than this: tell the host
MAP = 1400                       # the longer side of the map, with the floor [px]
SIZES = {"clock": 30, "lead": 26, "speed": 34, "number": 21, "quiet": 12, "text": 14}      # in a window of 760 pixels
ROOM = """
QWidget#room {{ background: #0d1319; }}
QLabel {{ background: transparent; }}
QLabel#clock {{ font-family: Consolas, Menlo, "DejaVu Sans Mono", monospace; font-size: {clock}px; font-weight: 700; color: #7dffa0; }}
QLabel#lead {{ font-size: {lead}px; font-weight: 700; }}
QLabel#speed {{ font-family: Consolas, Menlo, "DejaVu Sans Mono", monospace; font-size: {speed}px; font-weight: 700; }}
QLabel#number {{ font-family: Consolas, Menlo, "DejaVu Sans Mono", monospace; font-size: {number}px; font-weight: 600; }}
QLabel#quiet {{ color: #7f93a3; font-size: {quiet}px; }}
QLabel#connect {{ font-size: {text}px; color: #cfd9e2; }}
QFrame#card {{ background: #141c24; border-radius: 8px; }}
QProgressBar {{ background: #0a0f14; border: 1px solid #2b3947; border-radius: 4px; }}
"""


def track_map(car, margin: float = 0.05) -> tuple:
    """The track from above without the floor around it, and where it was cut out: (picture, (left, top, width, height))."""
    picture = car.map_picture(MAP)
    x0, y0, x1, y1 = car.track.mat
    more = margin * max(x1 - x0, y1 - y0)
    left, top = car.place_on_map(SimpleNamespace(x=x0 - more, y=y1 + more))
    right, bottom = car.place_on_map(SimpleNamespace(x=x1 + more, y=y0 - more))
    left, top = max(0, int(left)), max(0, int(top))
    picture = picture[top:max(top + 1, int(bottom)), left:max(left + 1, int(right))].copy()
    return picture, (left, top, picture.shape[1], picture.shape[0])


class LiveThread(RaceThread):
    """Free driving until somebody starts a race, then the race, then free driving again."""

    def __init__(self, options, parent=None, countdown: int = 3, server_options: dict = None):
        super().__init__([], options, parent, countdown)
        self.server_options = server_options or {}
        self.wanted = FREE                    # what the user asked for: FREE or START
        self.phase = FREE
        self.server = None
        self.period = FRAME                   # between two pictures, on average [s]

    def run(self):
        """Runs in its own thread."""
        cv2.setNumThreads(1)                  # every car has its own drawing thread
        full_speed()
        try:
            self.server = CarServer(**self.server_options)
        except OSError as error:
            self.failed.emit(str(error))
            return
        try:
            while not self.stopping:
                self._drive(racing=False)
                if self.wanted == START and not self.stopping:
                    self._drive(racing=True)
                    self.wanted = FREE
        except Exception as error:            # our own bug: show it
            self.failed.emit(f"The simulator itself failed: {type(error).__name__}: {error}")
        finally:
            self.server.close()

    def _drive(self, racing: bool):
        """One heat, or free driving until the user wants something else."""
        links = self.server.links
        cars = len(links)
        heat = LiveHeat(self.server, self.options["track"], laps=self.options["laps"], racing=racing, cars=cars,
                        hide_free=True)
        if racing:
            for i, link in enumerate(links):
                if link.who is None:          # nobody drives this car: it must not stand in the way
                    heat._stop(i)
        self.server.locked = racing
        self.phase = RACE if racing else FREE
        gap = Gap()
        self._map, self._crop = track_map(heat.world.cars[0])    # the picture goes to the window once
        start = last = due = time.monotonic()
        ticks = 0
        try:
            while not self.stopping and self.wanted == (START if racing else FREE):
                now = time.monotonic()
                left = self.countdown - (now - start) if racing else 0
                more = heat.tick(now - last, held=left > 0)
                self.period += 0.05 * (now - last - self.period)
                last = now
                if not more:
                    break
                ticks += 1
                if ticks % 2 == 0:            # half of the pictures are enough here; the drivers get all of them
                    self._show_room(heat, str(int(left) + 1) if left > 0 else "" if racing else "Free driving", racing, gap)
                if not racing:
                    self.server.tidy()
                due = max(due + FRAME, time.monotonic())        # a late picture does not make the next ones late
                time.sleep(due - time.monotonic() if due > time.monotonic() else 0)
            if racing and heat.over:
                took_part = [r for r, link in zip(heat.results, links) if link.who is not None]
                self.done.emit((heat.results, heat_winner(heat.results) if len(took_part) > 1 else None))
        finally:
            self.server.locked = False
            heat.close()

    def _show_room(self, heat, text, racing, gap):
        """Send this moment to the window, if it has drawn the last one."""
        leader, seconds = gap.update(heat.time, [r.distance for r in heat.results])
        if not self.drawn.is_set():
            return
        self.drawn.clear()
        world = heat.world
        left, top, width, height = self._crop
        places, cars = [], []
        for i, (car, result, command) in enumerate(zip(world.cars, heat.results, heat.commands)):
            x, y = world.cars[0].place_on_map(car.state)
            places.append(((x - left) / width, (y - top) / height, car.state.heading) if world.on_track[i] else None)
            cars.append({"laps": len(result.lap_times), "lap_time": car.state.lap_time, "best": result.best_lap,
                         "last": result.lap_times[-1] if result.lap_times else None, "speed": command.speed,
                         "contacts": result.contacts, "penalties": result.penalties, "off": result.off_track,
                         "driving": heat.driving[i], "finish": result.finish_time})
        self.frame.emit({"racing": racing, "time": heat.time, "text": text, "cars": cars, "laps": heat.laps, "places": places,
                         "leader": leader, "gap": seconds, "map": self._map, "pictures": list(heat.pictures),
                         "who": [self.state_of(i) for i in range(len(cars))]})
        self._map = None

    def state_of(self, i: int) -> tuple:
        """(address of the program or None, its video runs, its commands come) of car i."""
        link = self.server.links[i]
        return link.who and link.who[0], self.server.video.watching(i), self.server.quiet_for(i) < 1.0


class LiveWindow(RaceWindow):
    """The host's screen, made for a projector: the map in the middle, a driver on each side."""

    FACTS = ["Lap", "Lap time", "Last lap", "Best lap", "Penalties", "Off track"]

    def __init__(self, options: dict, countdown: int = 3, server_options: dict = None):
        """options: track and laps."""
        self.server_options = server_options
        self.sounds = Sounds()
        self._before = "", 0, 0, False      # what was heard already: (text, laps, contacts, racing)
        super().__init__([], ["", ""], options, countdown)
        self.setWindowTitle("The simulated car")
        self.summary.setText(self.how_to_connect())

    # ------------------------------------------------------------------------------------------------- the parts
    def _build(self, names):
        self.setObjectName("room")
        self._scale = 0
        self._set_scale(1.0)
        self.headline, self.lead, self.rate_label = QLabel(), QLabel(), QLabel()
        self.headline.setObjectName("clock")
        self.lead.setObjectName("lead")
        self.lead.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lead.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)     # a long name moves nothing
        self.rate_label.setObjectName("quiet")
        self.pause_button, self.again_button = QPushButton("Start the race"), QPushButton("Stop the race")
        self.pause_button.setObjectName("main")
        self.pause_button.clicked.connect(self.toggle_pause)
        self.again_button.clicked.connect(self.stop_race)
        self.sound_button, self.full_button, close = QPushButton("Sound: on"), QPushButton("Full screen"), QPushButton("Close")
        self.sound_button.clicked.connect(self.toggle_sound)
        self.full_button.clicked.connect(self.toggle_full_screen)
        close.clicked.connect(self.close)
        top = QHBoxLayout()
        top.addWidget(self.headline)
        top.addStretch()
        for button in (self.pause_button, self.again_button, self.sound_button, self.full_button, close):
            top.addWidget(button)

        self.views, self.facts, self.titles, self.name_boxes, self.speeds = [], [], [], [], []
        self.radar = Radar()
        room = QHBoxLayout()
        room.setSpacing(14)
        room.addWidget(self._driver(0), 5)
        middle = QVBoxLayout()
        middle.addWidget(self.lead)
        middle.addWidget(self.radar, 1)
        room.addLayout(middle, 6)
        room.addWidget(self._driver(1), 5)
        self.summary = QLabel()
        self.summary.setObjectName("connect")
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        page = QVBoxLayout(self)
        page.setContentsMargins(18, 14, 18, 14)
        page.setSpacing(12)
        page.addLayout(top)
        page.addLayout(room, 1)
        page.addWidget(self.summary)
        page.addWidget(self.rate_label)
        self.resize(1360, 760)

    def _set_scale(self, scale: float):
        """Larger letters in a larger window: a projector is read from far away."""
        if scale != self._scale:
            self._scale = scale
            self.setStyleSheet(ROOM.format(**{name: round(size * scale) for name, size in SIZES.items()}))

    def resizeEvent(self, event):
        """The window has another size."""
        super().resizeEvent(event)
        self._set_scale(max(1.0, min(2.2, round(min(self.height() / 760, self.width() / 1360) * 5) / 5)))

    def _driver(self, i) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        card.setStyleSheet(f"QFrame#card {{ border-top: 4px solid {PAINT[i].name()}; }}")
        inside = QVBoxLayout(card)
        name = QLineEdit()
        name.setPlaceholderText(f"{COLOR_NAMES[i]}: name of the driver")
        name.setMaxLength(18)
        name.setAccessibleName(f"Name of the driver of the {COLOR_NAMES[i].lower()} car")
        name.setStyleSheet(f"color: {PAINT[i].lighter(125).name()}; font-size: 20px; font-weight: 700; padding: 5px 10px;")
        name.textChanged.connect(self._names_changed)
        title = QLabel()
        title.setObjectName("quiet")
        title.setTextFormat(Qt.TextFormat.PlainText)
        view = Screen(PAINT[i])
        speed = QLabel("0 %")
        speed.setObjectName("speed")
        speed.setStyleSheet(f"color: {PAINT[i].lighter(125).name()};")
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setTextVisible(False)
        bar.setFixedHeight(10)
        bar.setStyleSheet(f"QProgressBar::chunk {{ background: {PAINT[i].name()}; border-radius: 4px; }}")
        unit = QLabel("SPEED")
        unit.setObjectName("quiet")
        meter = QHBoxLayout()
        for part in (unit, speed):
            meter.addWidget(part)
        meter.addWidget(bar, 1)
        grid, values = QGridLayout(), {"Speed": speed}
        for n, fact in enumerate(self.FACTS):
            label, value = QLabel(fact.upper()), QLabel("-")
            label.setObjectName("quiet")
            value.setObjectName("number")
            grid.addWidget(label, n // 2 * 2, n % 2)
            grid.addWidget(value, n // 2 * 2 + 1, n % 2)
            values[fact] = value
        for part in (name, title, view):
            inside.addWidget(part)
        inside.addLayout(meter)
        inside.addLayout(grid)
        inside.addStretch()
        self.name_boxes.append(name)
        self.titles.append(title)
        self.views.append(view)
        self.speeds.append(bar)
        self.facts.append(values)
        return card

    def name_of(self, i: int) -> str:
        """What the host wrote, or the color."""
        return self.name_boxes[i].text().strip() or COLOR_NAMES[i]

    def _names_changed(self):
        self.radar.names = [self.name_of(0), self.name_of(1)]

    @staticmethod
    def how_to_connect() -> str:
        """What the drivers have to know."""
        here = addresses()
        text = [f"Address of the car:  {here[0]}",
                "Every driver, on their own computer in the same network: open this app, write this address next to Guest, press "
                "Connect my own program, and start your program. No program? Press Join a race."]
        if len(here) > 1:
            text.append("Other addresses of this computer: " + ", ".join(here[1:]))
        return "\n".join(text)

    # ------------------------------------------------------------------------------------------------- the buttons
    def restart(self):
        """Open the car; also after an error."""
        super().restart()
        self.pause_button.setText("Start the race")
        self.pause_button.setEnabled(False)
        self.again_button.setEnabled(False)

    def _make_race(self):
        return LiveThread(self.options, self, self.countdown, self.server_options)

    def toggle_pause(self):
        """The button "Start the race"."""
        self.radar.clear_winner()
        self.race.wanted = START

    def stop_race(self):
        """Back to free driving."""
        self.race.wanted = FREE

    def toggle_sound(self):
        """Sound on or off."""
        self.sounds.on = not self.sounds.on
        self.sound_button.setText(f"Sound: {'on' if self.sounds.on else 'off'}")

    def toggle_full_screen(self):
        """For a projector."""
        full = self.isFullScreen()
        self.showNormal() if full else self.showFullScreen()
        self.full_button.setText("Full screen" if full else "Small window")

    def keyPressEvent(self, event):
        """F11: full screen on and off; Esc: off."""
        if event.key() == Qt.Key.Key_F11 or (event.key() == Qt.Key.Key_Escape and self.isFullScreen()):
            self.toggle_full_screen()
        else:
            super().keyPressEvent(event)

    def showEvent(self, event):
        """Open in the middle, and not larger than the screen."""
        QWidget.showEvent(self, event)
        if event.spontaneous() or self.isFullScreen():
            return
        free = self.screen().availableGeometry()
        self.resize(min(self.width(), free.width() - 20), min(self.height(), free.height() - 50))
        self.move(free.x() + (free.width() - self.width()) // 2, free.y() + max(0, (free.height() - self.height() - 32) // 2))

    # ------------------------------------------------------------------------------------------------- the race
    def show_frame(self, f: dict):
        """Draw one moment."""
        if self.race is None:                 # the last picture came after the window was closed
            return
        racing = f["racing"]
        if f["map"] is not None:
            self.radar.set_map(to_pixmap(f["map"]))
        self.radar.set_cars(f["places"], f["leader"] if racing else None)
        self.radar.set_lights(int(f["text"]) if f["text"].isdigit() else 0)
        self.headline.setText(f["text"] if f["text"] and not racing else f"Race  {f['time']:.1f} s")
        self._show_lead(f, racing)
        rate = 1 / max(self.race.period, FRAME)
        self.rate_label.setText(f"{rate:.0f} pictures per second" + ("   This computer is too slow now: plug in the "
                                "charger and close other programs" if rate < SLOW else ""))
        self.pause_button.setEnabled(not racing and any(who for who, *_ in f["who"]))
        self.again_button.setEnabled(racing)
        for i, car in enumerate(f["cars"]):
            self._show_driver(i, car, f, racing)
        self._play(f, racing)
        self.race.drawn.set()

    def _show_lead(self, f, racing):
        leader = f["leader"]
        if not racing:
            text, color = "", QUIET
        elif f["text"] or leader is None or sum(who is not None for who, *_ in f["who"]) < 2:
            text, color = "", QUIET
        else:
            text, color = f"{self.name_of(leader)} leads by {f['gap']:.1f} s", PAINT[leader].lighter(125)
        self.lead.setText(text)
        self.lead.setStyleSheet(f"color: {color.name()};")

    def _show_driver(self, i, car, f, racing):
        who, video, commands = f["who"][i]
        if who is None:
            state = "not in this race" if racing else "waiting for a driver"
            self.views[i].setText("" if racing else "Nobody drives this car yet")
        else:
            state = f"{who}   video {'on' if video else 'off'}, commands {'on' if commands else 'off'}"
            if car["finish"] is not None:
                self.views[i].setText(f"Finished in {car['finish']:.2f} s")
            elif not car["driving"]:
                self.views[i].setText("Did not finish")
            elif f["pictures"][i] is not None:
                self.views[i].setPixmap(to_pixmap(f["pictures"][i]))
        self.titles[i].setText(f"{COLOR_NAMES[i]}: {state}")
        speed = max(0.0, car["speed"]) if car["driving"] else 0.0
        self.speeds[i].setValue(round(speed))
        lap = min(car["laps"] + 1, f["laps"]) if racing else car["laps"] + 1
        values = {"Speed": f"{speed:.0f} %", "Lap": f"{lap} / {f['laps']}" if racing else str(lap), "Lap time": f"{car['lap_time']:.1f} s",
                  "Last lap": "-" if car["last"] is None else f"{car['last']:.2f} s",
                  "Best lap": "-" if car["best"] is None else f"{car['best']:.2f} s",
                  "Penalties": f"+{car['penalties'] * PENALTY:.0f} s", "Off track": str(car["off"])}
        for fact, text in values.items():
            self.facts[i][fact].setText(text)

    def _play(self, f, racing):
        """Sounds for what is new since the last picture."""
        now = f["text"], sum(c["laps"] for c in f["cars"]), sum(c["contacts"] for c in f["cars"]), racing
        before, self._before = self._before, now
        if not racing:
            return
        if now[0].isdigit() and now[0] != before[0]:
            self.sounds.play("count")
        elif before[0].isdigit() and not now[0]:
            self.sounds.play("go")
        elif before[3] and now[2] > before[2]:
            self.sounds.play("contact")
        elif before[3] and now[1] > before[1]:
            self.sounds.play("lap")

    def show_result(self, result):
        """A race is over; the cars can be driven freely again."""
        results, winner = result
        drove = [i for i, r in enumerate(results) if r.drove_for > 0]
        if len(drove) == 1:
            finished = results[drove[0]].finish_time is not None
            title, winner = f"{self.name_of(drove[0])} {'finished' if finished else 'did not finish'}", drove[0] if finished else None
        else:
            title = "Draw" if winner is None else f"{self.name_of(winner)} wins!"
        lines = []
        for i in sorted(drove, key=lambda i: i != winner):
            r = results[i]
            lines.append((f"{self.name_of(i)}   {r.total_time:.2f} s" if r.finish_time is not None else
                          f"{self.name_of(i)}   did not finish", i))
            best = "-" if r.best_lap is None else f"{r.best_lap:.2f} s"
            lines.append((f"laps {len(r.lap_times)}   best {best}   penalties +{r.penalties * PENALTY:.0f} s   off track {r.off_track}", None))
            if r.error:
                lines.append((r.error.splitlines()[0], None))
        self.radar.show_winner(winner, title, lines)
        self.sounds.play("win")
