"""Wheel and Speed as the bytes of the real car (from Ex4 src/car_link.py).

The simulator of the real car needs them: its motor and steering were measured in these bytes.
The WiFi connection to the car stayed in Ex4.
"""

from dataclasses import dataclass


@dataclass
class CarLinkConfig:
    """The car's addresses, the steering and throttle bytes, and the safety limits."""

    ip: str = "172.16.11.1"
    control_port: int = 23458
    rtsp_url: str = "rtsp://172.16.11.1/live/ch00_1"

    # steering byte. MEASURED 2026-12-22: our car drives straight at 0x70 (0x80 pulls right, 0x6B left)
    steer_center: int = 0x70
    steer_range: int = 0x40
    # The two sides may differ (on our car the wheels turn LESS to the left). Set the byte change at
    # which the wheels stop turning further on each side (find it with drive_manual); None = steer_range.
    # MEASURED 2026-12-20 (docs/turns.md): turning circle to the LEFT 6.2 car lengths at 0x40, 5.1 at 0x60,
    # 4.5 at 0x7F; to the RIGHT 2.85 at 0x40. So the left side uses the whole byte range.
    steer_left_range: int = 0x6F      # from 0x70 down to byte 1, the same full-left byte as before
    steer_right_range: int = 0x5F     # full right at byte 0xCF: what the best real run (2026-12-22 01:29) drove with
                                      # (telemetry: wheel 100 -> byte 207). 0x40 from the new 0x70 center would be
                                      # only 0xB0, less than the 0xC0 the right circle (2.85) was measured at (#34)
    steer_invert: bool = False        # set True if Wheel > 50 turns the car LEFT

    # throttle byte: 0x80 = stop; above = forward, below = reverse (unless inverted)
    throttle_stop: int = 0x80
    throttle_deadband: int = 0x04     # smallest change that makes the motor move (calibrate!)
    throttle_forward_max: int = 0x40  # change from stop at Speed = 100 % (raise for more top speed)
    throttle_reverse_max: int = 0x14  # change from stop at Speed = -100 %
    throttle_invert: bool = False     # set True if positive Speed drives BACKWARD

    transport: str = "udp"            # video over "udp" (less delay) or "tcp"
    decoder_threads: int = 1          # 1 = no frame-threading delay (see VideoStream); 0 = all CPU cores

    max_speed: float = 100.0          # safety limit on |Speed| [%]; lower it for first tests
    send_hz: float = 20.0             # heartbeat rate
    command_timeout: float = 0.5      # stop the car if the program sends no command for this long [s]


def to_bytes(wheel: float, speed: float, cfg: CarLinkConfig):
    """Convert Wheel % and Speed % to the car's steering and throttle bytes."""
    wheel = min(max(wheel, 0.0), 100.0)
    speed = min(max(speed, -cfg.max_speed), cfg.max_speed)

    side_range = cfg.steer_right_range if wheel > 50 else cfg.steer_left_range
    steer = (wheel - 50.0) / 50.0 * (side_range if side_range is not None else cfg.steer_range)
    if cfg.steer_invert:
        steer = -steer
    steering = int(round(cfg.steer_center + steer))

    if abs(speed) < 0.5:
        delta = 0.0
    elif speed > 0:
        delta = cfg.throttle_deadband + (cfg.throttle_forward_max - cfg.throttle_deadband) * speed / 100.0
    else:
        delta = -(cfg.throttle_deadband + (cfg.throttle_reverse_max - cfg.throttle_deadband) * -speed / 100.0)
    if cfg.throttle_invert:
        delta = -delta
    throttle = int(round(cfg.throttle_stop + delta))
    return min(max(steering, 0), 255), min(max(throttle, 0), 255)
