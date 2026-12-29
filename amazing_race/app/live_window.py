"""The screen of the simulated car: where to connect, who is connected, and the race between them."""

import time

import cv2
from PySide6.QtWidgets import QLabel

from amazing_race.app.full_speed import full_speed
from amazing_race.app.race_window import RaceThread, RaceWindow
from amazing_race.link.protocol import CONTROL_PORT, VIDEO_PATH, VIDEO_PORT
from amazing_race.link.server import FRAME, CarServer, LiveHeat, addresses
from amazing_race.race.rules import heat_winner
from amazing_race.sim.world import COLOR_NAMES

FREE, START, RACE = "free", "start", "race"
SLOW = 20                        # fewer pictures per second than this: tell the host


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
                    self._show(0, heat, str(int(left) + 1) if left > 0 else "" if racing else "Free driving")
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

    def state_of(self, i: int) -> tuple:
        """(address of the program or None, its video runs, its commands come) of car i."""
        link = self.server.links[i]
        return link.who and link.who[0], self.server.video.watching(i), self.server.quiet_for(i) < 1.0


class LiveWindow(RaceWindow):
    """The race window for programs in the network."""

    def __init__(self, options: dict, countdown: int = 3, server_options: dict = None):
        """options: track and laps."""
        self.server_options = server_options
        super().__init__([], ["", ""], options, countdown)
        self.setWindowTitle("The simulated car")
        self.rate_label = QLabel()
        self.rate_label.setObjectName("quiet")
        self.layout().insertWidget(1, self.rate_label)
        self.again_button.setText("Stop the race")
        self.pause_button.setText("Start the race")
        self.pause_button.setObjectName("main")
        self.pause_button.style().polish(self.pause_button)
        self.again_button.clicked.disconnect()
        self.again_button.clicked.connect(self.stop_race)
        self.summary.setText(self.how_to_connect())

    @staticmethod
    def how_to_connect() -> str:
        """What the drivers have to know."""
        here = addresses()
        text = [f"Address of the car:  {here[0]}", "",
                "Every driver opens this app on their own computer, and writes this address next to Guest.",
                "Connect my own program:  their program for the real car drives, without any change.",
                "Join a race:  for those who have no program.", "",
                "The computers must be in the same network. The first one gets the red car, the second one the blue car.",
                f"A second program on the same computer: video port {VIDEO_PORT + 1}, commands port {CONTROL_PORT + 1}."]
        if len(here) > 1:
            text.append("Other addresses of this computer: " + ", ".join(here[1:]))
        return "\n".join(text)

    def _make_race(self):
        return LiveThread(self.options, self, self.countdown, self.server_options)

    def toggle_pause(self):
        """The button "Start the race"."""
        self.race.wanted = START

    def stop_race(self):
        """Back to free driving."""
        self.race.wanted = FREE

    def show_frame(self, f: dict):
        """Draw one moment."""
        if self.race is None:                 # the last picture came after the window was closed
            return
        racing = self.race.phase == RACE
        super().show_frame(f)
        rate = 1 / max(self.race.period, FRAME)
        self.headline.setText(f["text"] or f"Race   {f['time']:.1f} s")
        self.rate_label.setText(f"{rate:.0f} pictures per second" + ("   This computer is too slow now: plug in the "
                                "charger and close other programs" if rate < SLOW else ""))
        self.pause_button.setEnabled(not racing and any(self.race.state_of(i)[0] for i in (0, 1)))
        self.pause_button.setText("Start the race")
        self.again_button.setEnabled(racing)
        for i in (0, 1):
            who, video, commands = self.race.state_of(i)
            if racing and who is None:
                state = "not in this race"
                self.views[i].setText("")
            elif who is None:
                state = "waiting for a driver"
                self.views[i].setText("Nobody drives this car yet")
            else:
                state = f"{who}   video {'on' if video else 'off'}, commands {'on' if commands else 'off'}"
            self.titles[i].setText(f"{COLOR_NAMES[i]}: {state}")

    def show_result(self, result):
        """A race is over; the cars can be driven freely again."""
        results, winner = result
        lines = ["Draw" if winner is None else f"Winner: {COLOR_NAMES[winner]}"] if len(
            [r for r in results if r.drove_for > 0]) > 1 else ["Result"]
        for i, r in enumerate(results):
            if r.drove_for <= 0:
                continue
            best = "-" if r.best_lap is None else f"{r.best_lap:.2f} s"
            how = "did not finish, " if r.finish_time is None else ""
            lines.append(f"  {COLOR_NAMES[i]}: {how}{r.total_time:.2f} s with penalties, {len(r.lap_times)} laps, best {best}, "
                         f"off track {r.off_track}, contacts {r.contacts}")
            if r.error:
                lines.append(f"    {r.error}")
        self.summary.setText("\n".join(lines) + "\n\n" + self.how_to_connect())
