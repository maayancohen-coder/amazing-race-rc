# The Amazing Race – Racing Simulator for Autonomous Cars

I2SE final project. A desktop app that anyone can download and install. Load your own driving
algorithm, choose a track, and let it race against the clock or against another algorithm.

> **Status:** in development, planned for `v1.0.0`. Progress: [docs/PLAN.md](docs/PLAN.md).
>
> **Works now:** choose one of 9 tracks, load a driver file, and see what it answers on the start line (or which line has an error).
> Two drivers can race from the command line, with laps, contacts, penalties and a winner:
> `python -m amazing_race.race.match drivers/ex4_driver.py my_driver.py --track wavy --video race.mp4`
> **Next:** YOLO detection of the other car and of obstacles, race and results screens.

![The first window: a track from above, the camera of the car, and a loaded driver](docs/images/window.png)

## What It Will Do in v1.0.0

- **Load your algorithm** – one Python file that gets the camera picture and returns Wheel and Speed.
- **Choose a track** – four levels, from an easy oval to a mountain road with hills and obstacles, in several colors.
- **Time trial** – one car against the clock: lap time, best lap, number of laps.
- **Head to head** – two cars on the same track at the same time, each driven by a different algorithm.
- **The cars see each other** – a YOLO model finds the other car in the camera picture. No car gets the
  true position of the other one.
- **A fair winner** – two heats with swapped starting positions, the same rules and time limit for both.

## Install (planned for v1.0.0, Windows)

1. Open the **Releases** page of this repository and download `AmazingRace-Setup.exe`.
2. Run it. Python is not needed.
3. Windows may show "Windows protected your PC", because the installer is not signed:
   **More info > Run anyway**.

## Write Your Own Driver

```python
from amazing_race.api import Command, Driver, Observation


class MyDriver(Driver):
    name = "My first driver"

    def step(self, obs: Observation) -> Command:
        # obs.image      the camera picture (BGR, 360 x 640)
        # obs.opponents  the other car, as YOLO sees it (may be empty)
        return Command(wheel=50, speed=30)      # wheel: 0 left, 50 straight, 100 right
```

Start from [drivers/template_driver.py](drivers/template_driver.py). All the rules: [Driver API](docs/DRIVER_API.md).

**Load only drivers you trust.** A driver is a program that runs on your computer.

## Run From the Source Code

Use Python 3.13 (ONNX Runtime has no package for 3.15 yet). On Windows:

```bash
py -3.13 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest
python -m amazing_race
```

## Documents

| Document | What is in it |
|---|---|
| [SRS](docs/SRS.md) | What the system must do, and how we check it |
| [Architecture](docs/ARCHITECTURE.md) | The parts of the system and why they are built this way |
| [Driver API](docs/DRIVER_API.md) | How to write an algorithm for the simulator |
| [Plan](docs/PLAN.md) | Milestones, tasks and what may be cut |

## Based On

The track, camera and car simulation, the lane detector and the controller come from our
[Ex4 project](https://github.com/maayancohen-coder/amazing-race-rc-ex4), where the same code drove the real
car 4 laps in 40.7 seconds. New here: two cars in one world, drivers that anyone can load, YOLO detection of
the other car, race rules, the desktop app and the installer.

## Team

- Maayan Cohen – [@maayancohen-coder](https://github.com/maayancohen-coder)
- Talya Elmaliah – [@talyaelmaliah-dot](https://github.com/talyaelmaliah-dot)
