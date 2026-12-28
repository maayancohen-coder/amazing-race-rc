# Project Rules for Claude

I2SE final project of Maayan Cohen: an installable desktop simulator in which two loaded driving algorithms race.
Read `docs/SRS.md`, `docs/ARCHITECTURE.md` and `docs/PLAN.md` before changing code.

## Working With Maayan
- Explain in Hebrew. Code, comments, file names, commits and documents are in simple English.
- She is a second-year student, strong in Java and new to Python. Explain a Python idea when it first appears.
- For things she does herself, give exact steps: where to click, which file, what to type.
- Do not work in silence for a long time. Give short updates: what works, what is left.
- She reviews the changes before every commit.

## Working on the Code
- **The code of Ex4 is the base** (`maayancohen-coder/amazing-race-rc-ex4`: `sim/` and `src/`). Before writing something new, check
  if it is already there, and copy it with its tests. Do not write a new simulator, lane detector or controller.
- No pull requests. Claude writes the files into Maayan's folder and does not commit; she reviews, commits and pushes to
  `main` from VS Code. `main` always runs: all the tests pass before she commits.
- Work in the order of `docs/PLAN.md`. Do not start S or L items while an M item is open.
- Run `python -m pytest` before saying that something works. Show the result.
- Report only what was measured. If something was not checked (for example on Windows), say so.
- When a requirement changes, update `docs/SRS.md` in the same commit.

## Rules That Must Not Be Broken
- A driver never gets ground truth. The only way to know about the opponent is the picture and the YOLO boxes.
- `amazing_race/api.py` is a public contract. Do not change it without asking: other students' drivers depend on it.
- Code of a loaded driver runs only in its own process, never in the app process.
- All race times are simulated time.
- The installed app does not depend on PyTorch or Ultralytics.
- Do not change the Ex4 repository. Copy from it.
