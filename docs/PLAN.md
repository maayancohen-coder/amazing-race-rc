# Plan: Monday 28 December 2026 to Saturday 2 January 2027

Most of the weekend is work time, so **everything must work by Thursday night**. Friday and Saturday are for
testing and small fixes only.

| Day | Milestone | Done when |
|---|---|---|
| Mon 28.12 | **M0 Setup** + **M1 First installer** | Ex4 code runs here and its tests pass. A window that opens is published as release `v0.1.0`, and it was installed on a second computer |
| Tue 29.12 | **M2 Two cars, loaded drivers** | Two driver files, each in its own process, race on one track. Laps, contact and the winner work, with tests |
| Wed 30.12 | **M3 YOLO** | The model passes NFR-4 and NFR-5, both cars see each other, and the built-in driver reacts |
| Thu 31.12 | **M4 The app** | Choose drivers, track and race; race screen; results. Release `v0.9.0` |
| Fri 1.1 | Trial | A student who did not work on it installs it and races. Write down what was not clear |
| Sat 2.1 | **M5 v1.0.0** | Fixes from the trial, README with pictures, release `v1.0.0` |

## Tasks (one GitHub issue each)

**M0 Setup**
- [x] 1. Add the documents and the driver API
- [x] 2. Copy the simulator and the driving code from Ex4 (list in ARCHITECTURE.md), with their tests
- [x] 3. GitHub Actions: run the tests on every push

**M1 First installer**
- [x] 4. Minimal PySide6 window: name, version, a picture of a track
- [ ] 5. PyInstaller + Inno Setup; GitHub Actions builds `AmazingRace-Setup.exe` from a tag
- [ ] 6. Check in the installed app that a driver file from outside can be loaded, with the whole standard library

**Tracks with levels** (added on 28.12)
- [x] 23. Levels, hills (up to 8 %) and obstacles; four new tracks: hill, two hills, slalom, mountain
- [x] 24. A built-in driver that goes around obstacles (with task 16)

**M2 Two cars, loaded drivers**
- [x] 7. `World`: one track, two cars, one clock, parallel rendering
- [x] 8. The opponent in the camera picture: car-shaped body, right direction, right delay
- [x] 9. Driver process: load, check, 40 ms limit, crash, no answer
- [x] 10. Race rules: laps, contact, penalty, put back, two heats, winner
- [x] 11. Built-in driver 1: the Ex4 lane follower

**The car on the network** (new main idea, 28.12)
- [x] 25. Video server and commands like the real car; tests with the Ex4 client
- [x] 26. Race in real time between two programs; window with the address and the connections
- [x] 26b. Join a race from the app itself, with a driver file
- [ ] 27. Try it between two real computers, and in the network of the university
- [ ] 28. Racer (with YOLO) as a program that connects over the network
- [x] 29. A bridge on the computer of the driver, with the address 172.16.11.1 (FR-58); still to try on Windows and Mac
- [x] 29b. The simulated car moves and looks like in the videos of the real car ([how](real-car-motion.md))
- [x] 29c. The screen of the host for a projector (FR-60)
- [ ] 30. Version for Mac: built and checked by GitHub Actions; then a trial on the Mac of Talya

**M3 YOLO**
- [ ] 12. Measure the speed of a small YOLO model in ONNX Runtime on the laptop
- [x] 13. Script that makes labeled pictures from the simulator
- [x] 14. Train, export to ONNX, evaluate on tracks that were not in the training
- [x] 15. Detections in the observation, box on the video
- [x] 16. Built-in driver 2: slows down behind the opponent, overtakes when there is room

**M4 The app**
- [x] 17. Start screen: drivers, track, race type (the colors of the track are still missing)
- [x] 18. Race screen: two cameras, map, lap times, countdown
- [x] 19. Results screen
- [x] 20. Three more tracks (now there are 9, the requirement is 8)

**M5 Release**
- [ ] 21. Trial with a new user, fixes
- [ ] 22. README with pictures, short demo video, `v1.0.0`

## If Time Runs Out, Cut in This Order
1. Saving and watching races again (FR-36), fast races without video (FR-40)
2. Loading tracks and driver folders (FR-19, FR-6)
3. Overtaking: driver 2 only slows down and follows
4. Going around obstacles in the built-in driver: it only stops in front of them

Never cut: the installer, loading a driver, two cars, YOLO, a correct winner.
