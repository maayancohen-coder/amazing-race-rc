"""Run a driver file in its own process (FR-8), so that its errors cannot stop the app.

    app process                         driver process
    DriverProcess.start()   ------->    load the file, create the driver
                            <-------    ready + name, or an error
    DriverProcess.reset()   ------->    driver.reset()
    DriverProcess.step()    -- obs -->  driver.step(obs)
                            <- cmd ---  Command, or an error

In a race both drivers work at the same time: ask() both, then answer() of both. A driver that is late keeps its old
command, and gets no new picture until it answered (FR-15).

This protects the race from bugs. It does not protect the computer from harmful code (FR-10).
"""

import importlib.util
import inspect
import multiprocessing
import os
import sys
import time
import traceback
from pathlib import Path

import cv2

from amazing_race.api import Command, Driver, Observation

LOAD_SECONDS = 30.0              # a new process has to start and import NumPy and OpenCV
ANSWER_SECONDS = 2.0             # no answer for this long = the driver is out (FR-16)
MODULE_NAME = "loaded_driver"


class DriverError(Exception):
    """The driver could not be loaded, crashed, or did not answer. The text is meant for the user."""


# ------------------------------------------------------------------------------------------ driver process
def _load(path: str) -> Driver:
    """Import the file and create its one driver."""
    folder = str(Path(path).parent)
    if folder not in sys.path:
        sys.path.append(folder)       # helper files next to the driver; last, so they never replace a real module
    spec = importlib.util.spec_from_file_location(MODULE_NAME, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[MODULE_NAME] = module
    spec.loader.exec_module(module)
    found = [c for _, c in inspect.getmembers(module, inspect.isclass)
             if issubclass(c, Driver) and c.__module__ == MODULE_NAME and not inspect.isabstract(c)]
    if not found:
        raise DriverError("There is no driver in this file. It needs a class that inherits from Driver "
                          "and has a step method.")
    if len(found) > 1:
        raise DriverError("There must be one driver in a file, but this one has "
                          + ", ".join(c.__name__ for c in found) + ".")
    return found[0]()


def _explain(error: BaseException, path: str) -> str:
    """The error in one or two lines, with the line number in the driver's own file."""
    if isinstance(error, DriverError):
        return str(error)
    text = f"{type(error).__name__}: {error}"
    if isinstance(error, SyntaxError) and error.filename == path:
        return f"Line {error.lineno}: {type(error).__name__}: {error.msg}"
    lines = [f for f in traceback.extract_tb(error.__traceback__) if f.filename == path]
    return f"Line {lines[-1].lineno}: {text}" if lines else text


def _serve(path: str, pipe):
    """The main loop of the driver process."""
    # an app without a console has no output: a print() in a driver would be an error
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    cv2.setNumThreads(1)              # both drivers and the app share the processor: more threads only make all late
    try:
        driver = _load(path)
        driver.reset()
        pipe.send(("ready", str(driver.name)))
        while True:
            message = pipe.recv()
            if message is None:
                return
            if isinstance(message, str):
                driver.reset()
                pipe.send(("ready", str(driver.name)))
                continue
            answer = driver.step(message)
            if not isinstance(answer, Command):
                raise DriverError(f"step must return a Command, but it returned {type(answer).__name__}.")
            answer = answer.checked()
            pipe.send(("command", (answer.wheel, answer.speed)))
    except EOFError:
        return                        # the app was closed
    except BaseException as error:    # also SystemExit: exit() in a driver must not look like a hang
        try:
            pipe.send(("error", _explain(error, path)))
        except OSError:
            pass


# --------------------------------------------------------------------------------------------- app process
class DriverProcess:
    """A loaded driver. Use it with `with`, or call close() at the end."""

    def __init__(self, path):
        """`path` = the driver's .py file. Nothing runs before start()."""
        self.path = str(Path(path).resolve())
        self.name = Path(path).stem
        self._process = None
        self._pipe = None
        self._asked_at = None         # when the driver got the picture that it works on now

    def start(self) -> "DriverProcess":
        """Start the process and load the file; raises DriverError."""
        if not Path(self.path).is_file():
            raise DriverError(f"The file was not found: {self.path}")
        context = multiprocessing.get_context("spawn")       # the same on Windows and Linux
        self._asked_at = None
        self._pipe, other_end = context.Pipe()
        self._process = context.Process(target=_serve, args=(self.path, other_end), daemon=True)
        self._process.start()
        other_end.close()             # so that the end of the process closes the pipe
        self.name = self._receive(LOAD_SECONDS, "The driver was not ready")
        return self

    def step(self, obs: Observation, seconds: float = ANSWER_SECONDS) -> Command:
        """Ask the driver what to do; raises DriverError."""
        self._send(obs)
        return Command(*self._receive(seconds, "The driver did not answer"))

    @property
    def running(self) -> bool:
        """The process is there and can be asked."""
        return self._pipe is not None

    def reset(self):
        """Before a heat: the driver forgets the last one; raises DriverError."""
        self._send("reset")
        self._receive(ANSWER_SECONDS, "reset() did not finish")
        self._asked_at = None

    def ask(self, obs: Observation) -> bool:
        """Send the picture and do not wait. False = the driver still works on an older one, so this one is skipped."""
        if self._asked_at is not None:
            return False
        self._send(obs)
        self._asked_at = time.monotonic()
        return True

    def answer(self, seconds: float):
        """Wait up to `seconds` for the command. None = not yet; raises DriverError after an error or ANSWER_SECONDS."""
        if self._asked_at is None:
            return None
        try:
            ready = self._pipe is None or self._pipe.poll(max(seconds, 0))
        except OSError:
            ready = True                  # _receive explains it
        if not ready:
            if time.monotonic() - self._asked_at > ANSWER_SECONDS:
                self.close()
                raise DriverError(f"The driver did not answer after {ANSWER_SECONDS:g} seconds. Is there an endless loop?")
            return None
        self._asked_at = None
        return Command(*self._receive(0, "The driver did not answer"))

    def _send(self, message):
        """Send something to the driver process; raises DriverError when it is gone."""
        if self._pipe is None:
            raise DriverError("The driver is not running.")
        try:
            self._pipe.send(message)
        except OSError:
            self.close()
            raise DriverError("The driver stopped by itself.") from None

    def _receive(self, seconds: float, late: str):
        """The next message of the driver. After an error the process is closed."""
        try:
            if not self._pipe.poll(seconds):
                raise DriverError(f"{late} after {seconds:g} seconds. Is there an endless loop?")
            kind, value = self._pipe.recv()
            if kind == "error":
                raise DriverError(value)
            return value
        except (EOFError, OSError):
            self.close()
            raise DriverError("The driver stopped by itself.") from None
        except DriverError:
            self.close()
            raise

    def close(self):
        """Stop the process, also when the driver hangs."""
        if self._pipe is not None:
            self._pipe.close()
            self._pipe = None
        if self._process is not None:
            self._process.terminate()
            self._process.join(2.0)
            if self._process.is_alive():
                self._process.kill()
            self._process = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False
