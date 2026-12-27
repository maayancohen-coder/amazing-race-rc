# Kickoff Prompt

Paste this at the start of a new conversation with Claude (with access to this repository).

---

We are building the I2SE final project in the repository `maayancohen-coder/amazing-race-rc`: an installable
desktop simulator in which students load their own driving algorithms and race them, one car against the clock or
two cars together on the track.

Read first, in this order: `CLAUDE.md`, `docs/SRS.md`, `docs/ARCHITECTURE.md`, `docs/PLAN.md`,
`amazing_race/api.py`. Then look at our Ex4 repository, `maayancohen-coder/amazing-race-rc-ex4`: the simulator,
lane detector and controller there are the base of this project. If something is missing, copy it from there, do not
write it again, and do not change the Ex4 repository.

M0 is done: the Ex4 code is in `amazing_race/sim` and `amazing_race/driving`, with its tests.
The goal of this conversation is milestone **M1**:

1. Add a minimal PySide6 window (`python -m amazing_race`): name, version, a picture of a track, and a button
   that loads a driver file, runs it for one frame in a separate process and shows its command.
2. Add PyInstaller and Inno Setup files, and a workflow that builds `AmazingRace-Setup.exe` when a tag `v*` is pushed
   and attaches it to the GitHub Release.

Watch out for:
- `multiprocessing.freeze_support()` must be the first call in the main program, and processes start with `spawn`.
- PyInstaller packs only the modules it sees. A loaded driver may import any module of the standard library, so all of
  them must be included, together with `numpy`, `cv2` and `onnxruntime`.
- Tracks, and later the model, are data files: find them also inside the packed app.

Done when: the tests pass on both systems, release `v0.1.0` has an installer, and I installed it on a computer without
Python, loaded `drivers/template_driver.py` and saw its command.

Before you write code, tell me in Hebrew in a few lines what you are going to do, and ask only what you cannot decide
yourself. Then work step by step and stop for my review before each commit.
