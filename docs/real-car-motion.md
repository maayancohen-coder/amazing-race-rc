# How the Simulated Car Was Measured Again (2026-12-29)

After driving the simulated car with the Ex4 program, it felt too fast, and its turns too wide and too late. So the
motion in `amazing_race/sim/real_car.py` was measured again, from 12 recorded drives of the real car (27 and 28.12.2026).

## How

- **Turning:** the picture above the road turns when the car turns. Optical flow of the upper part of the video, with the
  measured lens, gives the turning speed for every picture.
- **Speed:** the speed meter of the Ex4 program (`measured_speed` in `telemetry.csv`).
- **Commands:** the bytes that were sent (`steer_byte`, `throttle_byte`).

The numbers were found on 6 drives and checked on the other 6, and the other way round.

## What Was Wrong

| | Before | Now |
|---|---|---|
| Battery: real speed / motor curve | 1.0 - 2.5, another one for each car | 0.9 - 1.3, the same for both cars. 8 of the 12 drives: 1.1 - 1.35 |
| Turning at higher speed | like at low speed | wider: curvature / (1 + 1.29 v^1.56) |
| Slowing down | time constant 0.4 s | 0.6 s: the car rolls on |
| Force lost in a curve | 0.39 per 1/m | 0.7 per 1/m |

## Result

| | Real drives | Before | Now |
|---|---|---|---|
| Error of the turning speed | - | 0.45 rad/s | 0.35 rad/s |
| Error of the speed | - | 9.2 cm/s | 8.4 cm/s |
| Time for 3.1 m (one lap) with the Ex4 driver | 39 s (19 - 68) | 13 s | 23 s |
| Line lost in a curve ("hold"), share of the time | 28 % | 28 % | 23 % |
| Searching for the line ("search") | 7 % | 4 % | 12 % |

The last three rows: median of 20 real drives, 8 simulated drives before and 16 now, 75 s each.

The best fit alone (turning error 28 % lower) made the driver lose the line too often. So the turning was made 7.5 % sharper than
that fit. It is still 21 % better than before, and near the circles that were measured on 2026-12-20.

## What Is Still Not Right

- The simulated car is still faster than most real drives. In the real drives it also stood still for about 18 % of the time.
- The speed meter of the real drives is noisy, so the motor is known less well than the turning.
- The other cars of the course were not measured. They may turn and drive a little differently.
