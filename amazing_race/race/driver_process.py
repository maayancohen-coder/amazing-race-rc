"""Run a driver file in its own process (FR-8), so that its errors cannot stop the app.

    app process                         driver process
    DriverProcess.start()   ------->    load the file, create the driver
                            <-------    ready + name, or an error
    DriverProcess.step()    -- obs -->  driver.step(obs)
                            <- cmd ---  Command, or an error

This protects the race from bugs. It does not protect the computer from harmful code (FR-10).
"""

import importlib.util
import inspect
import multiprocessing
import os
import sys
import traceback
from pathlib import Path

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
    try:
        driver = _load(path)
        driver.reset()
        pipe.send(("ready", str(driver.name)))
        while True:
            message = pipe.recv()
            if message is None:
                return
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

    def start(self) -> "DriverProcess":
        """Start the process and load the file; raises DriverError."""
        if not Path(self.path).is_file():
            raise DriverError(f"The file was not found: {self.path}")
        context = multiprocessing.get_context("spawn")       # the same on Windows and Linux
        self._pipe, other_end = context.Pipe()
        self._process = context.Process(target=_serve, args=(self.path, other_end), daemon=True)
        self._process.start()
        other_end.close()             # so that the end of the process closes the pipe
        self.name = self._receive(LOAD_SECONDS, "The driver was not ready")
        return self

    def step(self, obs: Observation, seconds: float = ANSWER_SECONDS) -> Command:
        """Ask the driver what to do; raises DriverError."""
        if self._pipe is None:
            raise DriverError("The driver is not running.")
        try:
            self._pipe.send(obs)
        except OSError:
            self.close()
            raise DriverError("The driver stopped by itself.") from None
        return Command(*self._receive(seconds, "The driver did not answer"))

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
