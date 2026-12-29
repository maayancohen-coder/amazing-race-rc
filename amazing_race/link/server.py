"""The simulated cars on the network, and the race between the programs that connect to them.

A program that drives the real car (also the "Join a race" of this app) works here without any change, except for the
address of this computer. The first computer that connects gets the red car, the second one the blue car. Two programs on
the SAME computer cannot be told apart by their address, so there are second ports, and the program that uses them is another
driver.

    python -m amazing_race.link.server --track class_mat --laps 3
"""

import argparse
import socket
import sys
import threading
import time

from amazing_race.api import Command
from amazing_race.link.protocol import CAR_IP, CONTROL_PORT, SILENCE, STOP, VIDEO_PORT, parse, to_percent
from amazing_race.link.video import VideoServer
from amazing_race.race.heat import Heat
from amazing_race.sim.config import real_car_config
from amazing_race.sim.track import Track
from amazing_race.sim.world import COLOR_NAMES, World

GONE = 10.0                      # nothing from a program for this long: its car is free again, or out of the race [s]
FRAME = 1 / 26                   # between two pictures, like the real car's video [s]
LINK_DELAY = 0.05                # of the 0.188 s video delay of the real car, this much happens in the real network and
                                 # in the decoder of the program; the simulator adds only the rest [s]
MOVING = 10.0                    # a command of this Speed % should move the car


class Link:
    """What one car hears from its program."""

    def __init__(self):
        self.who = None                       # (address, number of the port) of the program, None = free
        self.bytes = STOP
        self.heard = -1e9                     # when the last command came
        self.commands = 0                     # how many came


class CarServer:
    """The network side of the cars: who drives which car, and the last command of everybody."""

    def __init__(self, cars: int = 2, control_ports=(CONTROL_PORT, CONTROL_PORT + 1), video_ports=(VIDEO_PORT, VIDEO_PORT + 1)):
        """Start to listen; raises OSError with a clear text when a port is taken."""
        self.links = [Link() for _ in range(cars)]
        self.locked = False                   # during a race nobody new gets a car
        self._lock = threading.Lock()
        self._sockets, self._running, self.video = [], True, None
        try:
            for port in control_ports:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self._sockets.append(s)
                s.bind(("", port))
            self.video = VideoServer(self._car_of, cars, video_ports)
        except OSError as error:
            self.close()
            raise OSError(f"The network ports of the car are taken ({error.strerror}). Is the app open twice?") from error
        for k, s in enumerate(self._sockets):
            threading.Thread(target=self._listen, args=(s, k), daemon=True).start()

    def _car_of(self, ip: str, k: int):
        """The number of the car of this program; a new program gets a free car. None = no free car."""
        with self._lock:
            for i, link in enumerate(self.links):
                if link.who == (ip, k):
                    return i
            if not self.locked:
                for i, link in enumerate(self.links):
                    if link.who is None:
                        link.who, link.heard, link.bytes, link.commands = (ip, k), time.monotonic(), STOP, 0
                        return i
        return None

    def _listen(self, s, k):
        while self._running:
            try:
                packet, address = s.recvfrom(256)
            except ConnectionResetError:
                continue                      # Windows: a program that got something from us is gone
            except OSError:
                return
            command = parse(packet)
            if command is None:
                continue
            i = self._car_of(address[0], k)
            if i is not None:
                link = self.links[i]
                link.bytes, link.heard = command, time.monotonic()
                link.commands += 1

    def command(self, i: int) -> tuple:
        """The bytes that car i follows now. No news for half a second: it stops, like the real one."""
        link = self.links[i]
        return link.bytes if time.monotonic() - link.heard < SILENCE else STOP

    def quiet_for(self, i: int) -> float:
        """How long nothing came from the program of car i [s]."""
        return time.monotonic() - self.links[i].heard

    def tidy(self):
        """Free the cars of the programs that are gone."""
        with self._lock:
            for i, link in enumerate(self.links):
                if link.who is not None and self.quiet_for(i) > GONE and not self.video.watching(i):
                    link.who = None

    def close(self):
        """Stop everything."""
        self._running = False
        for s in self._sockets:
            s.close()
        if self.video is not None:
            self.video.close()


class _Seat:
    """Stands for a driver in the rules of Heat: the real one is somewhere in the network."""

    def reset(self):
        """Nothing to do: we cannot tell a program that a race begins, and the real car cannot either."""


class LiveHeat(Heat):
    """A race in real time between programs in the network. racing=False: free driving, without laps and winner."""

    def __init__(self, server: CarServer, track: str, laps: int = 3, time_limit: float = 180.0, style: str = None,
                 front: int = 0, cars: int = 2, racing: bool = True, detector=None, hide_free: bool = False):
        """hide_free: in free driving, a car without a driver is not on the track, so it does not stand in the way."""
        self.server, self.racing = server, racing
        self._ticks, self._hide_free = 0, hide_free and not racing
        self._drove = [None] * cars                          # how often the car was put back before it drove last
        self.real = not Track.load(track).hills              # the real car was never measured on a hill
        super().__init__(track, [_Seat() for _ in range(cars)], laps if racing else None,
                         time_limit if racing else float("inf"), style, front, detector=detector)

    def _make_world(self, *options):
        world = World(*options, real=self.real)
        if self.real:
            for car in world.cars:
                car.cfg.camera.delay = max(0.0, real_car_config().camera.delay - LINK_DELAY)
                car.cfg.camera.jpeg_quality = 0              # the video is really compressed: no need to imitate it
        return world

    def _stands(self, i):
        """Many programs stop when they lose the road, and wait for a person to put the car back. So a car that drove and
        stopped is stuck too, but only once: a car that only waits for its program stays where it is."""
        if not self.world.on_track[i] or not super()._stands(i):
            self._drove[i] = self.world.cars[i].state.rescues
            return False
        return abs(self.commands[i].speed) >= MOVING or self._drove[i] == self.world.cars[i].state.rescues

    def tick(self, dt: float, held: bool = False) -> bool:
        """`dt` seconds of real time have passed: move the cars and send the new pictures. held: before the start, the cars
        do not move. False = the race is over."""
        if self.over:
            return False
        if self._hide_free:
            for i, link in enumerate(self.server.links):
                if (link.who is not None) != self.world.on_track[i]:
                    self.world.remove(i) if self.world.on_track[i] else self.world.add(i)
        if not held:
            raw = [self.server.command(i) for i in range(len(self.drivers))]
            self.commands = [Command(*to_percent(*b)) for b in raw]
            while dt > 1e-6 and not self.over:
                part = min(dt, 0.04)                         # a slow computer: fewer pictures, the same movement
                self._move(part, raw)
                dt -= part
            for i, driving in enumerate(self.driving):
                if self.racing and driving and self.server.quiet_for(i) > GONE:
                    self._fail(i, ConnectionError("The program of this car is not connected any more."))
        if self.over:
            return False
        # a car without a driver: only a slow picture for the window of the host. Drawing takes most of the time
        self._ticks += 1
        wanted = [i for i in range(len(self.drivers)) if self.server.video.watching(i) or (self._ticks + i * 4) % 8 == 0]
        self.pictures = self.world.pictures(self.pictures, wanted)
        list(self._yolo.map(self._send, range(len(self.pictures))))
        return True

    def _send(self, i):
        if self.pictures[i] is not None:
            self.server.video.show(i, self.pictures[i])


def addresses() -> list:
    """The addresses of this computer in its networks, the most useful first."""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))                      # sends nothing; only asks which network would be used
            found.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        found += [a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    # CAR_IP: only programs on this computer reach it (link/bridge.py)
    return [a for a in dict.fromkeys(found) if a != CAR_IP and not a.startswith(("127.", "169.254."))] or ["127.0.0.1"]


def main(arguments=None) -> int:
    """Without a window: free driving until somebody presses Ctrl+C."""
    p = argparse.ArgumentParser(prog="python -m amazing_race.link.server")
    p.add_argument("--track", default="class_mat", choices=Track.available())
    p.add_argument("--laps", type=int, help="a race of so many laps for the programs that are connected; default: free driving")
    p.add_argument("--cars", type=int, default=2, choices=(1, 2))
    a = p.parse_args(arguments)
    server = CarServer(a.cars)
    print("The car is at " + " or ".join(addresses()) + f"   (video {VIDEO_PORT}, commands {CONTROL_PORT})", flush=True)
    heat = LiveHeat(server, a.track, laps=a.laps, cars=a.cars, racing=bool(a.laps))
    last = time.monotonic()
    try:
        ready = not a.laps
        while True:
            now = time.monotonic()
            ready = ready or all(link.commands for link in server.links)
            if not heat.tick(now - last, held=not ready):
                break
            last = now
            if not a.laps:
                server.tidy()
            if heat.frame % 26 == 0:
                print("\r" + "   ".join(f"{COLOR_NAMES[i]}: {link.who[0] if link.who else 'free'}, lap {len(r.lap_times) + 1}"
                                        for i, (link, r) in enumerate(zip(server.links, heat.results))) + "    ", end="", flush=True)
            time.sleep(max(0.0, FRAME - (time.monotonic() - now)))
        for i, r in enumerate(heat.results):
            print(f"\n{COLOR_NAMES[i]}: {len(r.lap_times)} laps in {r.total_time:.2f} s, off track {r.off_track}, contacts {r.contacts}")
    except KeyboardInterrupt:
        pass
    finally:
        heat.close()
        server.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
