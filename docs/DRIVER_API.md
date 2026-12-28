# Driver API

A driver is one Python file with one class that inherits from `Driver`. The code of the contract is
[`amazing_race/api.py`](../amazing_race/api.py), and a working example is
[`drivers/template_driver.py`](../drivers/template_driver.py).

## The Methods

| Method | When | What to do |
|---|---|---|
| `reset(self)` | Before every heat | Forget everything about the last race |
| `step(self, obs) -> Command` | Every frame, 25 times a second | Look at the picture, return Wheel and Speed |

## What You Get: `Observation`

| Field | Meaning |
|---|---|
| `image` | Camera picture, NumPy array, 360 x 640 x 3, colors in the order **BGR** (as in OpenCV) |
| `time` | Seconds since the start of the heat (simulated time) |
| `dt` | Seconds since the last frame |
| `opponents` | List of `Detection`: what YOLO sees. Empty when no car is seen, and in a time trial |

`Detection` has `x1, y1, x2, y2` (pixels, top left to bottom right), `confidence` (0 to 1), and the helpers
`center_x`, `bottom` and `width`. A lower `bottom` edge in the picture (a bigger number) and a bigger `width`
mean that the car is closer.

## What You Return: `Command`

| Field | Range |
|---|---|
| `wheel` | 0 = full left, 50 = straight, 100 = full right |
| `speed` | -50 = reverse, 0 = stop, 100 = full speed |

## Hills and Obstacles

| Level | What to expect |
|---|---|
| Easy | Flat, wide road |
| Medium | Tight curves, the narrow class mat, or one gentle hill |
| Hard | Two hills, or obstacles |
| Expert | Hills and obstacles together |

- **Uphill the car slows down, downhill it speeds up.** On the steepest hill (8 %) Speed 16 only holds the car in its
  place; use 25 or more. Before the top of a hill you cannot see the road behind it.
- **On a hill the horizon moves in the picture.** Do not look for the road at a fixed row.
- **Obstacles are boxes of 4 cm.** They stop the car. Beside each one there are at least 10 cm of free road. If you hit one:
  drive back (negative Speed) and go around it.

## The Rules

- You have **40 ms** for each frame. Too late: your last command stays active.
- An error in your code, or no answer for 2 seconds: your car is out of the heat (DNF).
- YOLO can miss the other car or see one that is not there. Do not trust a single frame.
- The camera picture is a little old, as on the real car. The car has already moved since then.
- In the installed app you can import the Python standard library (without `tkinter`), `numpy`, `cv2` and
  `onnxruntime`. Other packages are not available. Files next to your driver can be imported too.
- `print()` works when you run from the source code. The installed app has no console, so nothing is shown.
- Your driver runs in a separate process. This protects the race from errors; it does **not** protect the
  computer from harmful code. Load only drivers you trust.
