"""The simulator as a car on the network. The client is ex4_car_link.py: the file with which our Ex4 program drives the real
car, copied without any change. If it works here, a program for the real car works with the simulator."""

import socket
import time

import numpy as np
import pytest

from amazing_race.driving.car_bytes import CarLinkConfig, to_bytes
from amazing_race.link import server as srv
from amazing_race.link.protocol import STOP, parse, to_percent
from amazing_race.link.server import CarServer, LiveHeat
from amazing_race.link.video import PAYLOAD, packets
from amazing_race.link.ex4_car_link import CarLink, build_packet
from amazing_race.link.ex4_car_link import CarLinkConfig as Ex4Config

HERE = "127.0.0.1"


def free_ports(kind):
    """Two free ports, so that the tests need no rights and do not disturb a running app."""
    found = []
    for _ in range(2):
        s = socket.socket(socket.AF_INET, kind)
        s.bind(("", 0))
        found.append(s)
    ports = tuple(s.getsockname()[1] for s in found)
    for s in found:
        s.close()
    return ports


@pytest.fixture
def net():
    control, video = free_ports(socket.SOCK_DGRAM), free_ports(socket.SOCK_STREAM)
    server = CarServer(2, control, video)
    server.ports = control, video
    yield server
    server.close()


def program(net, k=0, transport="udp", video=True):
    """The Ex4 program, with the address of this computer instead of the car's."""
    control, rtsp = net.ports
    return CarLink(Ex4Config(ip=HERE, control_port=control[k], rtsp_url=f"rtsp://{HERE}:{rtsp[k]}/live/ch00_1",
                             transport=transport), video=video)


def until(condition, seconds=5.0):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "it took too long"
        time.sleep(0.01)


# ------------------------------------------------------------------------------------------------- the commands
def test_packets_of_the_real_program_are_understood():
    assert parse(build_packet(0x70, 0x90)) == (0x70, 0x90)
    good = bytearray(build_packet(0x70, 0x90))
    for change in ({14: good[14] ^ 1}, {0: 0}, {15: 0}):
        bad = bytearray(good)
        for place, value in change.items():
            bad[place] = value
        assert parse(bytes(bad)) is None
    assert parse(b"") is None and parse(bytes(good) + b"x") is None


@pytest.mark.parametrize("wheel", [0, 30, 50, 80, 100])
@pytest.mark.parametrize("speed", [-100, 0, 40, 100])
def test_bytes_and_percent(wheel, speed):
    back = to_percent(*to_bytes(wheel, speed, CarLinkConfig()))
    assert back == pytest.approx((wheel, speed), abs=3.5)


def test_the_car_stops_when_the_program_is_silent(net):
    with program(net, video=False) as car:
        car.drive(70, 50)
        until(lambda: net.command(0) != STOP)
        assert net.command(0) == to_bytes(70, 50, CarLinkConfig())
        car._running = False                                    # the program froze
        until(lambda: net.command(0) == STOP, 2.0)


def test_first_red_second_blue_third_nothing(net):
    assert net._car_of("10.0.0.5", 0) == 0
    assert net._car_of("10.0.0.6", 0) == 1
    assert net._car_of("10.0.0.5", 0) == 0                      # the same computer stays with its car
    assert net._car_of("10.0.0.7", 0) is None


def test_a_car_is_free_again_when_the_program_is_gone(net, monkeypatch):
    monkeypatch.setattr(srv, "GONE", 0.05)
    assert net._car_of("10.0.0.5", 0) == 0
    time.sleep(0.1)
    net.tidy()
    assert net.links[0].who is None


def test_nobody_new_during_a_race(net):
    net.locked = True
    assert net._car_of("10.0.0.5", 0) is None


# ------------------------------------------------------------------------------------------------- the video
def test_long_pictures_are_cut_into_packets():
    out = packets([b"\x65" + bytes(5000), b"\x41abc"], 1234, 65535, 7)
    assert all(len(p) <= PAYLOAD + 12 for p in out)
    assert [int.from_bytes(p[2:4], "big") for p in out[:2]] == [65535, 0]        # the counter starts again
    assert [p[1] >> 7 for p in out] == [0] * (len(out) - 1) + [1]                # the last one is marked
    assert b"".join(p[14:] for p in out[:-1]) == bytes(5000)


@pytest.mark.parametrize("transport", ["udp", "tcp"])
def test_the_real_program_gets_the_video(net, transport):
    import threading
    left_red = np.full((360, 640, 3), 128, np.uint8)
    left_red[:, :320] = (0, 0, 220)
    running = True

    def film():
        while running:
            net.video.show(0, left_red)
            time.sleep(0.04)
    threading.Thread(target=film, daemon=True).start()
    try:
        with program(net, transport=transport) as car:
            for _ in range(5):
                frame, _, _ = car.read()
            assert frame.shape == (720, 1280, 3)                                 # like the real car
            b, g, r = frame[300, 300].astype(int)
            assert r > 180 and g < 60 and abs(int(frame[300, 1000, 1]) - 128) < 15
    finally:
        running = False


def test_strange_visitors_do_no_harm(net):
    port = net.ports[1][0]
    for text in (b"GET / HTTP/1.1\r\n\r\n", b"\0" * 9000, b"DESCRIBE x RTSP/1.0\r\nContent-Length: -5\r\n\r\n",
                 b"PLAY rtsp://x/live/ch00_1 RTSP/1.0\r\nCSeq: 1\r\n\r\n", b"$"):
        with socket.create_connection((HERE, port), timeout=2) as s:
            s.sendall(text)
            s.settimeout(0.3)
            try:
                s.recv(1000)
            except OSError:
                pass
    with socket.create_connection((HERE, port), timeout=2) as s:
        s.sendall(b"OPTIONS * RTSP/1.0\r\nCSeq: 3\r\n\r\n")
        assert b"200 OK" in s.recv(1000)
    assert net.links[0].who is None


# ------------------------------------------------------------------------------------------------- driving
def test_the_real_program_drives_the_car(net):
    heat = LiveHeat(net, "class_mat", racing=False)
    heat.world.pictures = lambda *_: [None, None]                  # not needed here
    start = heat.world.cars[0].state.x, heat.world.cars[0].state.y
    with program(net, video=False) as car:
        car.drive(50, 60)
        until(lambda: net.command(0) != STOP)
        for _ in range(25):
            car.drive(50, 60)
            heat.tick(0.04)
    now = heat.world.cars[0].state
    assert np.hypot(now.x - start[0], now.y - start[1]) > 0.05
    assert heat.world.cars[0].car.real.last_bytes == to_bytes(50, 60, CarLinkConfig())
    assert heat.world.cars[1].state.speed_mps == 0              # the other car did not move
    heat.close()


def test_a_race_waits_for_the_start_and_a_lost_program_is_out(net, monkeypatch):
    monkeypatch.setattr(srv, "GONE", 0.2)
    heat = LiveHeat(net, "class_mat", laps=1)
    heat.world.pictures = lambda *_: [None, None]
    a = program(net, 0, video=False)
    until(lambda: net.links[0].who)                             # the first one gets the red car
    with a, program(net, 1, video=False) as b:
        a.drive(50, 60)
        b.drive(50, 60)
        until(lambda: net.command(0) != STOP and net.command(1) != STOP)
        heat.tick(1.0, held=True)
        assert heat.time == 0 and heat.world.cars[0].state.speed_mps == 0
        heat.tick(0.04)
        assert heat.driving == [True, True]
        b._running = False
        time.sleep(0.4)
        a.drive(50, 60)
        heat.tick(0.04)
    assert heat.driving == [True, False] and "not connected" in heat.results[1].error
    heat.close()


def test_a_program_that_lost_the_road_is_put_back_once(net):
    """Other programs of the course stop there and wait for a person who carries the car back."""
    heat = LiveHeat(net, "class_mat", racing=False)
    heat.world.pictures = lambda *_: [None, None]
    car = heat.world.cars[0]
    for _ in range(125):
        heat.tick(0.04)
    assert car.state.rescues == 0                               # it never drove: it waits
    net.command = lambda i: (0xFF, 0x98) if i == 0 else STOP    # full right, and off the road
    for _ in range(60):
        heat.tick(0.04)
    net.command = lambda i: STOP
    for _ in range(250):
        heat.tick(0.04)
    assert car.state.rescues == 1 and abs(car.state.offset) < 0.01
    heat.close()


def test_tracks_with_hills_work_with_the_simple_car(net):
    heat = LiveHeat(net, "hill", racing=False)
    assert not heat.real and heat.tick(0.04)
    heat.close()


def test_two_real_cars_see_each_other():
    from amazing_race.sim.world import World
    world = World("class_mat", cars=2, seed=1, real=True)
    a, b = world.cars
    a.place(20)
    b.place(60)
    for car in world.cars:
        car._poses.clear()
        car._poses.append((0.0, car.state.x, car.state.y, car.state.heading, 0.0))
    with_car = a._picture()
    a.others = []
    changed = np.abs(with_car.astype(int) - a._picture()).max(axis=2) > 60
    assert changed.sum() > 500
    world.close()


# ------------------------------------------------------------------------------------------------ the driver's side
@pytest.mark.parametrize("transport", ["udp", "tcp"])
def test_the_real_program_drives_through_the_bridge(net, transport):
    import threading

    from amazing_race.link.bridge import Bridge
    mine = free_ports(socket.SOCK_DGRAM)[0], free_ports(socket.SOCK_STREAM)[0]
    bridge = Bridge(HERE, mine, (net.ports[0][0], net.ports[1][0]))
    running = True

    def film():
        while running:
            net.video.show(0, np.full((360, 640, 3), (0, 0, 220), np.uint8))
            time.sleep(0.04)
    threading.Thread(target=film, daemon=True).start()
    assert not bridge.video and not bridge.commands
    config = Ex4Config(ip=HERE, control_port=mine[0], rtsp_url=f"rtsp://{HERE}:{mine[1]}/live/ch00_1", transport=transport)
    with CarLink(config) as car:
        picture, _, _ = car.read(5.0)
        assert picture.shape == (720, 1280, 3) and picture[360, 640, 2] > 180
        car.drive(50, 60)
        until(lambda: net.command(0) != STOP)
        assert bridge.video and bridge.commands
    until(lambda: not net.video.watching(0))                    # the host learns that the program is gone
    running = False
    bridge.close()


def test_the_bridge_when_the_host_is_gone():
    from amazing_race.link.bridge import Bridge
    mine = free_ports(socket.SOCK_DGRAM)[0], free_ports(socket.SOCK_STREAM)[0]
    bridge = Bridge(HERE, mine, (free_ports(socket.SOCK_DGRAM)[0], free_ports(socket.SOCK_STREAM)[0]))
    with socket.create_connection((HERE, mine[1])) as s:
        s.settimeout(5)
        s.sendall(b"OPTIONS rtsp://172.16.11.1/live/ch00_1 RTSP/1.0\r\nCSeq: 1\r\n\r\n")
        try:
            assert s.recv(100) == b""
        except ConnectionError:
            pass
    bridge.close()


def test_the_address_of_the_bridge_is_not_for_others(monkeypatch):
    monkeypatch.setattr(srv.socket, "getaddrinfo", lambda *a: [(0, 0, 0, "", (ip, 0)) for ip in ("172.16.11.1", "192.168.1.7")])
    assert "172.16.11.1" not in srv.addresses() and "192.168.1.7" in srv.addresses()


def test_only_cars_with_a_driver_are_drawn_every_time(net, monkeypatch):
    """Drawing takes most of the time of the host."""
    heat = LiveHeat(net, "class_mat", racing=False)
    drawn = [0, 0]
    for i, car in enumerate(heat.world.cars):
        def draw(i=i, old=car._picture):
            drawn[i] += 1
            return old()
        monkeypatch.setattr(car, "_picture", draw)
    monkeypatch.setattr(net.video, "watching", lambda i: i == 0)
    for _ in range(16):
        heat.tick(0.04)
    assert drawn == [16, 2] and all(p is not None for p in heat.pictures)
    heat.close()


def test_a_car_without_a_driver_does_not_stand_in_the_way(net):
    heat = LiveHeat(net, "class_mat", racing=False, hide_free=True)
    heat.tick(0.04)
    assert heat.world.on_track == [False, False] and heat.pictures == [None, None]
    net.links[1].who = ("10.0.0.5", 0)
    red, blue = heat.world.cars
    red.place(blue._last_good)                                  # it does not matter where a hidden car is
    heat.tick(0.04)
    assert heat.world.on_track == [False, True] and heat.pictures[1] is not None and not blue.others
    net.links[0].who = ("10.0.0.6", 0)                          # now it has a driver: beside the other one, not inside it
    heat.tick(0.04)
    assert all(heat.world.on_track) and red.others == [blue] and heat.world._overlap() is None
    heat.close()
