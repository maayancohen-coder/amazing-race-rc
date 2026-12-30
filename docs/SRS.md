# Software Requirements Specification (SRS)
## The Amazing Race – Racing Simulator for Autonomous Cars (I2SE Final Project)

| Version | Date | Description |
|---|---|---|
| 0.1 | 2026-12-28 | First draft, after the meeting with the lecturer: the project is an installable simulator |
| 0.2 | 2026-12-28 | Tracks have levels, hills and obstacles (FR-41 to FR-45) |
| 0.4 | 2026-12-28 | Change of the main idea: the app is a car on the network. Everybody runs the algorithm on their own computer and connects like to the real car (section 3.0, FR-50 to FR-60). Loading a driver file stays, as a second way |
| 0.3 | 2026-12-28 | YOLO finds obstacles too (FR-46). Race rules in detail: a car that points the wrong way is put back, penalties count in the time of a heat |

Priority: **M** = must be in v1.0.0. **S** = should, only after every M works. **L** = later.

## 1. Introduction

### 1.1 Purpose
Students write algorithms that drive a small car around a track with only a camera. Today it is hard to compare
them: every student has a different setup, and there is one real car. This system gives everyone the same
simulator, the same rules, and a direct race between two algorithms.

### 1.2 Scope
A desktop app, installed from a GitHub Release. The user loads one or two driving algorithms, chooses a track
and a race type, watches the race and gets the results.

**Out of scope for v1.0.0:** driving the real car (done in Ex4), more than two cars, connecting over the internet, training algorithms inside the app, a phone version.

### 1.3 Definitions
| Term | Meaning |
|---|---|
| Driver | An algorithm that gets a camera picture and returns Wheel and Speed. Loaded from a file |
| Wheel | 0 = full left, 50 = straight, 100 = full right |
| Speed | 0 = stop, 100 = full speed, negative (to -50) = reverse |
| Opponent | The other car on the track |
| Ground truth | Exact values that only the simulator knows (positions, speeds). Never given to a driver |
| Time trial | One car against the clock |
| Head to head | Two cars on the track at the same time |
| Heat | One start-to-finish race. A head-to-head match has two heats |
| Off track | The body of the car crosses a solid boundary line. Crossing the dashed middle line is allowed |
| Simulated time | The clock inside the simulator. All results use it, not the clock of the computer |
| Release | A version published on GitHub with a file to download and install |

## 2. Overall Description

### 2.1 Users
| User | Needs |
|---|---|
| Student with an algorithm | Load a file, run it, understand why it failed, compare it with others |
| Anyone without programming knowledge | Install, press one button and watch a race between built-in drivers |
| Lecturer | Run a fair competition and see a clear result |

### 2.2 Constraints
- C-0: The project is built on the code of Ex4 (simulator, lane detector, controller), and does not start over.
- C-1: Runs on Windows 10/11, 64 bit, and on a Mac with macOS 15 or newer (Apple or Intel processor), on a normal laptop
  without a graphics card.
- C-2: The installed app needs no Python and no internet connection.
- C-3: The opponent is detected with YOLO (requested by the lecturer).
- C-4: KISS: from opening the app to a running race in 3 clicks or fewer.
- C-5: The licenses of everything inside the installer must allow publishing it (see Section 7).

## 3. Functional Requirements

### 3.0 The Simulated Car on the Network
The computer that runs the app takes the place of the real car. A program that drives the real car cannot tell the difference.

| ID | Pri | Requirement |
|---|---|---|
| FR-50 | M | The app shall offer the video of a car like the real one: RTSP, `/live/ch00_1`, port 554, H.264, 1280 x 720, over UDP or TCP |
| FR-51 | M | The app shall accept the commands of the real car: UDP, port 23458, 16 bytes. Packets with a wrong checksum are ignored |
| FR-52 | M | A program for the real car shall work without any change. Its user does not edit the code, not even the address (see FR-58) |
| FR-53 | M | The car shall move and see like the real car, as it was measured in Ex4, including the video delay of 0.19 s. Tracks with hills use the simple car |
| FR-54 | M | When no command comes for 0.5 seconds, the car shall stop |
| FR-55 | M | Two programs from two computers shall drive two cars on the same track. The first one gets red, the second one blue |
| FR-56 | M | Everybody can drive freely until the host starts a race. In a race the cars are held until the countdown is over; the rules of section 3.7 apply, with one heat |
| FR-57 | M | The window shall show the address to connect to, who is connected, and if video and commands arrive |
| FR-58 | M | On the computer of a driver the app shall answer at 172.16.11.1, the address of the real car, and pass video and commands between the driver's own program and the host. The driver writes the address of the host only in the app. The computer gives the address back when the window is closed |
| FR-59 | M | The app shall also be the other side: the user writes the address of a car, chooses a driver file and drives, with no other program. The car stands until the user presses Drive |
| FR-60 | M | The screen of the host shall fit a projector: a large map with both cars and their trails, both cameras, who leads and by how many seconds, start lights, sounds that can be turned off, names of the drivers, and the winner. Letters grow with the window |

### 3.1 Installation and Release
| ID | Pri | Requirement |
|---|---|---|
| FR-1 | M | The app shall be published as a GitHub Release with an installer for Windows and a disk image for each kind of Mac |
| FR-2 | M | The installer shall add a Start menu entry and an uninstaller |
| FR-3 | M | The release files shall be built automatically by GitHub Actions when a version tag is pushed |
| FR-4 | L | A version for macOS |

### 3.2 Loading a Driver
| ID | Pri | Requirement |
|---|---|---|
| FR-5 | M | The user shall load a driver by choosing a `.py` file |
| FR-6 | S | The user shall load a driver from a folder with `driver.py` and helper files (for example a model) |
| FR-7 | M | Before the race the app shall check the driver (it loads, it has one driver class, it answers one test picture) and show a clear message if it fails, with the line of the error |
| FR-8 | M | Each driver shall run in its own process. A driver that crashes or hangs shall not stop the app or the other car |
| FR-9 | M | The app shall include at least two built-in drivers: a lane follower (from Ex4) and one that also reacts to the opponent |
| FR-10 | M | The app shall warn, the first time a file is loaded, that a driver is a program and must come from a trusted source |
| FR-11 | M | The user shall be able to save a template driver file from the app |

### 3.3 What a Driver Gets and Returns
| ID | Pri | Requirement |
|---|---|---|
| FR-12 | M | In every frame a driver shall get: the camera picture, the simulated time, the time since the last frame, and the YOLO detections of the opponent and of the obstacles |
| FR-13 | M | A driver shall never get ground truth through the API |
| FR-14 | M | A driver shall return Wheel and Speed. Values out of range are clamped; a value that is not a number is an error |
| FR-15 | M | A driver has 40 ms to answer. If it is late, its last command stays active and the late frame is counted. Both cars have the same limit |
| FR-16 | M | A driver that crashes, or does not answer for 2 seconds, is stopped and gets DNF (did not finish) |

### 3.4 Tracks
| ID | Pri | Requirement |
|---|---|---|
| FR-17 | M | The user shall choose a track from pictures. At least 8 tracks, including the class mat |
| FR-18 | M | The user shall choose the colors of the track: white, black, pink, pink lines |
| FR-41 | M | Every track shall have a level: Easy, Medium, Hard or Expert. The app shall show the level, the length, the hills and the obstacles of a track |
| FR-42 | M | Some tracks shall have hills up and down. A hill shall change the speed of the car and what its camera sees. No hill is steeper than 8 %, because the car is small and weak |
| FR-43 | M | Hard and Expert tracks shall have obstacles. Easy and Medium tracks have none |
| FR-44 | M | Next to every obstacle there shall be at least 10 cm of free road (the car is 4 cm wide) |
| FR-45 | M | An obstacle shall stop a car that hits it. The car can drive back and go around it. Contacts are counted |
| FR-19 | S | The user shall load a track from a JSON file (same format as in Ex4) |
| FR-20 | L | A track editor inside the app |

### 3.5 Two Cars
| ID | Pri | Requirement |
|---|---|---|
| FR-21 | M | Two cars shall drive in the same world at the same simulated time |
| FR-22 | M | Each car shall see the other one in its camera picture, in the right place, size and direction, and at the same video delay as the rest of the picture |
| FR-23 | M | Contact between the cars shall be detected. The cars shall not pass through each other |
| FR-24 | M | The two cars shall have different colors |

### 3.6 Detecting the Opponent (YOLO)
| ID | Pri | Requirement |
|---|---|---|
| FR-25 | M | A YOLO model shall find the opponent in the camera picture and return a box and a confidence |
| FR-46 | M | The same YOLO model shall find obstacles. The drivers get them in a separate list |
| FR-26 | M | The detections shall be computed by the app, in the same way for both cars, and given to the drivers |
| FR-27 | M | The app shall draw the detected box on the video of each car |
| FR-28 | M | The training pictures shall be made and labeled by the simulator. The test pictures shall come from tracks that were not used in training |

### 3.7 Race and Results
| ID | Pri | Requirement |
|---|---|---|
| FR-29 | M | Time trial: one car, for a chosen time or number of laps |
| FR-30 | M | Head to head: the car that needs less time for the chosen number of laps, with its penalties, wins the heat. A car that finished is taken off the track. If the time is over, the car that got farther wins |
| FR-31 | M | The app shall count laps and measure the time of the race, of every lap, and of the best lap. Skipping a part of the track shall not count as a lap |
| FR-32 | M | A match shall have two heats with swapped starting positions. The car that wins both heats wins the match. If each car won one heat: the car with fewer DNFs wins, then the car with more laps in total, then the lower total time |
| FR-33 | M | A car that is off the track, stands still or points the wrong way for 3 seconds is put back on the middle line, and the clock keeps running |
| FR-34 | M | When a car hits the other one from behind, the car behind gets a penalty of 3 seconds |
| FR-35 | M | The results screen shall show: winner, total time, laps, best lap, times off track, contacts, late frames |
| FR-36 | S | The results shall be saved as a CSV file, and the race can be watched again |
| FR-37 | L | A tournament between many drivers with a results table |

### 3.8 Race Screen
| ID | Pri | Requirement |
|---|---|---|
| FR-38 | M | The race screen shall show the camera of each car, a map of the track with both cars, and for each car: lap, lap time, best lap, position, Wheel and Speed |
| FR-39 | M | Start (with a 3-2-1 countdown), pause, restart and stop |
| FR-40 | S | Running a race faster than real time, without video, with the same results |

## 4. Non-Functional Requirements
| ID | Pri | Requirement | How it is checked |
|---|---|---|---|
| NFR-1 | M | A two-car race runs at 25 frames per second in real time on a normal laptop | Measured on Maayan's laptop, YOLO on |
| NFR-2 | M | A slow computer makes the race slower to watch, and does not change the physics | The world moves only in fixed steps of simulated time |
| NFR-3 | M | The same drivers, track and seed give the same result, as long as no frame was late | Automatic test: the same race twice |
| NFR-4 | M | YOLO on tracks that were not in the training: mAP50 of 0.90 or more; finds an opponent up to 0.6 m ahead in 95 % of the frames; false alarms in 1 % of the frames or less | Evaluation script |
| NFR-5 | M | One YOLO detection takes 20 ms or less on a laptop processor | Benchmark script |
| NFR-6 | M | A new user gets from the download to a running race in 5 minutes, without help | Trial with a student who does not study computer science |
| NFR-8 | M | Every track is possible: on the hills a driver that uses only the camera finishes a lap without leaving the track, and there is a way around all obstacles | Automatic test on every such track |
| NFR-7 | M | Every rule of the race has an automatic test | `python -m pytest` |

## 5. Acceptance Test (the demo)
1. On a computer without Python: download the installer from the Releases page and install it.
2. Run a time trial with the built-in lane follower on the class mat: laps and times are shown.
3. Save the template driver, change it, load it, and see it drive.
4. Load a driver with an error in it: the app shows the error and keeps working.
5. Run a head-to-head match of two different drivers: both cars see each other (YOLO boxes on the videos),
   and the app names the winner after two heats.

## 6. Risks
| Risk | What we do |
|---|---|
| The installer works only on our computer | First release on the second day, tested on another computer, before the features are ready |
| YOLO is too slow for two cars | Small model, small picture, exported to ONNX; detect in every second frame if needed |
| Overtaking on the narrow class mat is hard (12.8 cm wide, a car is 3.5 cm) | Overtaking is shown on a wide track (30 cm); on the class mat the driver may stay behind |
| Not enough time | Items marked S and L are cut first. No new M item after 2026-12-28 |

## 7. Open Points
| # | Question | Working assumption |
|---|---|---|
| 1 | The Ultralytics YOLO package is AGPL-3.0, and this repository was MIT | Decided on 2026-12-28: this repository is AGPL-3.0 too. This also fits x264 (GPL), which makes the video |
| 2 | Does the lecturer want YOLO inside every student's algorithm, or as a service of the simulator? | The simulator runs YOLO and gives the result to the drivers. A driver may also ignore it and use its own detection |
| 4 | Hills are simulated with the ideal car only: the real car was never measured on a hill | The limit of 8 % is a choice for the simulator, not a measurement of the real car |
| 6 | The real car sends only video, so over the network every program needs its own YOLO | Our driver runs YOLO by itself. Ask the lecturer if this is what he means |
| 3 | Official submission date and format | Internal goal: v1.0.0 on Saturday, 2027-01-02 |
