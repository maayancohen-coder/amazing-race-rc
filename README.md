# The Amazing Race – Racing Simulator for Autonomous Cars

I2SE final project. A desktop app that anyone can download and install. Load your own driving
algorithm, choose a track, and let it race against the clock or against another algorithm.

> **Status:** in development, planned for `v1.0.0`. Progress: [docs/PLAN.md](docs/PLAN.md).
>
> **Works now:** choose one of 9 tracks and two drivers (ours or your own file), and watch them race: the camera of every
> car, a map, laps, contacts, penalties, and a winner after two heats.
> YOLO finds the other car and the obstacles, and our driver `Racer` uses it to go around them.
> **Next:** a trial between more computers, and `Racer` over the network.

## Download and Race a Friend

| Your computer | Download |
|---|---|
| Windows 10 or 11 | [AmazingRace-Setup.exe](https://github.com/maayancohen-coder/amazing-race-rc/releases/latest/download/AmazingRace-Setup.exe) |
| Mac with an Apple processor (M1 or newer), macOS 15 or newer | [AmazingRace-Mac-Apple.dmg](https://github.com/maayancohen-coder/amazing-race-rc/releases/latest/download/AmazingRace-Mac-Apple.dmg) |
| Mac with an Intel processor, macOS 15 | [AmazingRace-Mac-Intel.dmg](https://github.com/maayancohen-coder/amazing-race-rc/releases/latest/download/AmazingRace-Mac-Intel.dmg) |

A Windows computer and a Mac can race against each other.

1. Install it. Python is not needed. The program is not signed, so the computer warns you once:
   - **Windows:** run the file. In "Windows protected your PC" press **More info > Run anyway**.
   - **Mac:** open the file and drag the program to **Applications**. Open it there; the Mac refuses. Press **Done**, then
     **System Settings > Privacy & Security > Open Anyway**. If it asks about devices in the local network: **Allow**.
2. **One of you is the host:** choose a track and press **Open the car to the network**. The window shows the **Address of
   the car**. Send it to your friend. Every host has another address, so there is no fixed one here.
3. **The friend is the guest:** write this address next to **Guest**. Then:
   - **With your own program for the real car:** press **Connect my own program**, say yes when the computer asks, and start
     your program as always. Nothing has to change in it: the app answers at `172.16.11.1`, the address of the real car.
   - **Without a program:** choose a driver, press **Join a race**, and then **Drive**.
4. The host joins the same way, with the address `127.0.0.1`, and presses **Start the race**.

Both computers must be in the same network, for example the same WiFi. More about it: [The Simulated Car](#the-simulated-car).

![The main window: a track and two drivers](docs/images/window.png)
![The race: two cameras, laps and times, and the map](docs/images/race.png)

## The Simulated Car

The app turns your computer into the car of the course. Everybody runs their own algorithm on their own computer and connects
to it exactly as to the real car: the same video, the same commands. The program does not know that the car is simulated.

![The screen of the host: the map, both cameras, and who leads](docs/images/network.png)

The host can write the names of the drivers, and press **Full screen** (or F11) for a projector.
![A guest drives the car of another computer](docs/images/join.png)

1. Start the app, choose a track, and press **Open the car to the network**. The window shows the address of the car.
2. Another computer connects. There are two ways:
   - **With this app:** write the address next to **Guest**, choose a driver, press **Join a race** and then **Drive**.
     The host can join its own race too, with the address `127.0.0.1`.
   - **With a program for the real car:** write this address instead of `172.16.11.1`. With our Ex4 program:
     `python -m src.drive --vehicle real --ip 192.168.1.20 --rtsp rtsp://192.168.1.20/live/ch00_1`
3. Two computers can connect: the first one drives the red car, the second one the blue car. **Start the race** when both
   are ready.

The computers must be in the same network. The computer asks once if the app may use the network: allow it. Use only networks
that you trust, because everybody in the network can connect, as with the real car.

## What It Will Do in v1.0.0

- **Load your algorithm** – one Python file that gets the camera picture and returns Wheel and Speed.
- **Choose a track** – four levels, from an easy oval to a mountain road with hills and obstacles, in several colors.
- **Time trial** – one car against the clock: lap time, best lap, number of laps.
- **Head to head** – two cars on the same track at the same time, each driven by a different algorithm.
- **The cars see each other** – a YOLO model finds the other car in the camera picture. No car gets the
  true position of the other one.
- **A fair winner** – two heats with swapped starting positions, the same rules and time limit for both.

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

Use Python 3.13 (ONNX Runtime has no package for 3.15 yet).

Windows (PowerShell):

```powershell
git clone https://github.com/maayancohen-coder/amazing-race-rc.git
cd amazing-race-rc
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest
.venv\Scripts\python -m amazing_race
```

Mac (Terminal):

```bash
git clone https://github.com/maayancohen-coder/amazing-race-rc.git
cd amazing-race-rc
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest
.venv/bin/python -m amazing_race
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

## License

Copyright (C) 2026 Maayan Cohen. This program is free software under the [GNU AGPL, version 3](LICENSE), without any warranty.
You may use, change and share it, but whoever shares a changed version must share its code too, under the same license.
The reason: the YOLO model was made with [Ultralytics](https://github.com/ultralytics/ultralytics) (AGPL-3.0), and the video
uses [x264](https://www.videolan.org/developers/x264.html) (GPL). Earlier versions, until `0bea813`, were under the MIT License.
