"""The commands of the real "Tech FPV Car", as our Ex4 program sends them (Ex4: src/car_link.py).

A program sends a UDP packet of 16 bytes about 20 times a second. When the packets stop, the car stops.

    byte   0 ..  8   always ca 47 d5 00 00 00 00 00 66
    byte   9         steering
    byte  10         throttle, 0x80 = stop
    byte  14         byte 9 XOR byte 10 XOR byte 11
    byte  15         always 99
"""

from amazing_race.driving.car_bytes import CarLinkConfig

CAR_IP = "172.16.11.1"           # the address of the real car in its own WiFi
CONTROL_PORT = 23458
VIDEO_PORT = 554
VIDEO_PATH = "/live/ch00_1"
START, END = bytes.fromhex("ca 47 d5"), 0x99
SILENCE = 0.5                    # no packet for this long: the car stops [s]

_CAR = CarLinkConfig()
STOP = (_CAR.steer_center, _CAR.throttle_stop)


def parse(packet: bytes):
    """(steering, throttle) bytes of a command packet, or None when the car would not understand it."""
    if len(packet) != 16 or packet[:3] != START or packet[15] != END:
        return None
    if packet[9] ^ packet[10] ^ packet[11] != packet[14]:
        return None
    return packet[9], packet[10]


def to_percent(steering: int, throttle: int) -> tuple:
    """(wheel, speed) in % of these bytes: the opposite of car_bytes.to_bytes."""
    side = steering - _CAR.steer_center
    full = _CAR.steer_right_range if side > 0 else _CAR.steer_left_range
    wheel = 50 + 50 * side / full
    push = throttle - _CAR.throttle_stop
    if abs(push) < _CAR.throttle_deadband:
        speed = 0.0
    else:
        most = _CAR.throttle_forward_max if push > 0 else _CAR.throttle_reverse_max
        speed = 100 * (abs(push) - _CAR.throttle_deadband) / (most - _CAR.throttle_deadband) * (1 if push > 0 else -1)
    return min(max(wheel, 0.0), 100.0), min(max(speed, -100.0), 100.0)
