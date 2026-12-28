# Architecture

```
                    +------------------- app process --------------------+
  amazing_race/app  |  window: choose drivers, track, race -> results    |
                    |                      |                             |
  amazing_race/race |  Match -> Heat (rules, laps, clock, penalties)     |
                    |                      |                             |
  amazing_race/sim  |  World: one track, one or two cars, one clock      |
                    |          | camera picture of each car              |
  amazing_race/vision|         v                                         |
                    |  YOLO (ONNX) -> boxes of the opponent              |
                    +----------|--------------------------^--------------+
                   Observation |                          | Command
                    +----------v-----------+   +----------+-----------+
                    | driver process, car 1|   | driver process, car 2|
                    +----------------------+   +----------------------+
```

## One Step of a Race (1/25 second of simulated time)

1. The world renders the picture of each car, with the other car in it.
2. YOLO runs on each picture.
3. Both drivers get their observation **at the same moment** and work in parallel.
4. The app waits for both, up to 40 ms. A late driver keeps its last command.
5. The world moves both cars together, then checks contact, boundaries, laps and the end of the heat.

## Decisions

| Decision | Why |
|---|---|
| Each driver in its own process | A crash or an endless loop cannot stop the app |
| Fixed steps of simulated time | The result does not depend on the speed of the computer or of the screen |
| YOLO runs in the app, not in the drivers | Both sides get the same detection, and a beginner needs no model |
| ONNX Runtime inside the app, Ultralytics only for training | The installer does not need PyTorch, which is very large |
| PySide6 for the window | A real desktop window with file dialogs, and PyInstaller supports it |
| The installer is tested by installing it | GitHub Actions installs `AmazingRace-Setup.exe` and runs `AmazingRace.exe --smoke-test`, which loads two drivers. A release is published only if this works |
| `opencv-python-headless` | The normal OpenCV package brings its own window library, which can collide with PySide6 |
| PyInstaller (folder) + Inno Setup | One `Setup.exe`, starts faster than a single-file program |
| Reuse the simulator of Ex4 | It was measured against the real car and has tests |

## Hills

`sim/terrain.py` keeps a height map of the track. The ideal car gets the pull of gravity from it, and the camera follows the
rays of its pixels until they meet the ground, so the top of a hill hides what is behind it. On flat ground this gives
the same picture as the flat camera of Ex4 (checked by a test). Flat tracks still use the flat camera.

| One car, 2-core test machine | Time for a frame |
|---|---|
| Flat track | about 7 ms |
| Track with hills and obstacles | about 13 ms |

## Checked Before Writing This Document (2026-12-28)

| Question | Result |
|---|---|
| Can a program packed with PyInstaller load a driver file from outside? | Yes (tested on Linux; Windows is checked in M1) |
| Does a driver that crashes or hangs leave the app running? | Yes, both cases |
| Cost of sending a picture to a driver process and getting an answer | About 0.7 ms |
| Can the Ex4 camera draw an opponent? | Yes, `FisheyeCamera.draw_boxes`; a car-shaped body is still needed |
| Physics and pictures of two cars, on a machine with 2 processor cores | 27 to 35 ms per frame, one after the other |
| Lane detector of Ex4 for two cars, same machine | 11 to 13 ms per frame |

At 25 frames per second there are 40 ms for a frame, so the two pictures are rendered in parallel:

| Two Ex4 drivers, whole step (pictures, drivers, physics) | Test machine | Processor of Maayan's laptop (Linux) |
|---|---|---|
| wavy (flat) | 23 ms | 31 ms |
| mountain (hills and obstacles) | 34 ms | 59 ms |

So on the laptop flat tracks run in real time, and the mountain is shown at about two thirds of real time. The result of
the race does not change, only the time to watch it. YOLO speed was not measured yet; it is the first task of M3.

## What Comes From Ex4

Copied on 2026-12-28 from `main` of `amazing-race-rc-ex4` (commit 9f63e75, the version of the final run).
Only the import paths changed. Checked: with the same seed, the old and the new code give exactly the same pictures and
commands (1500 frames on the class mat with the real-car settings, 1000 frames on the oval).

One change after that: the noise of the ideal camera is made once and moved from frame to frame, because on Maayan's
laptop the simulator reached only 24 frames per second with one car. The picture without noise and the strength of the
noise are the same; a frame takes 7 ms instead of 17 ms on the 2-core test machine. The real-car camera did not change
(14 ms for a car), so for two real-like cars the room picture still has to become faster in M2.

| Ex4 | Here |
|---|---|
| `sim/`: track, tracks, camera, car, real_car, room, config, simulator, violations | `amazing_race/sim/` |
| `ground_truth_autopilot` from `sim/run_sim.py` | `amazing_race/sim/autopilot.py` (only for tests) |
| `src/`: lane_detector, controller, tiers, ground, horizon, track_memory, speed_meter, overlay | `amazing_race/driving/` |
| The command bytes from `src/car_link.py` | `amazing_race/driving/car_bytes.py` |
| `config/profiles.json` and its reader from `src/replay.py` | `amazing_race/driving/profiles.json`, `profile.py` |
| The tests of these modules | `tests/` |

Not copied: the WiFi connection to the car, the web app, the recorded results, the OpenCV windows (menu, track editor).
`simulator.py` is one car; `sim/world.py` puts two of them on one track. Parts of `src/hud.py` come with the race screen (M4).
