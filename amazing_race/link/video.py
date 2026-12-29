"""The video of the car: an RTSP server that sends H.264, like the camera of the real car.

RTSP is a conversation in text over TCP ("describe the video", "send it to my port 5000", "play"). The video itself comes in
RTP packets, over UDP or inside the same TCP connection, whatever the program asks for.
"""

import base64
import queue
import random
import re
import socket
import struct
import threading
import time
from fractions import Fraction

import av
import cv2
import numpy as np

SIZE = (1280, 720)               # of the real car's video
BITRATE = 3_000_000
KEY_EVERY = 25                   # a complete picture after this many: a program that lost a packet recovers
PAYLOAD = 1400                   # the most bytes in one packet
CLOCK = 90000                    # RTP counts the time in 1/90000 s


class Encoder:
    """Pictures -> H.264, without delay: every picture comes out at once."""

    def __init__(self, size=SIZE):
        """`size` = width, height of the video."""
        self.size = size
        self._codec = av.CodecContext.create("libx264", "w")
        self._codec.width, self._codec.height = size
        self._codec.pix_fmt = "yuv420p"
        self._codec.time_base = Fraction(1, CLOCK)
        self._codec.framerate = Fraction(25, 1)
        self._codec.bit_rate = BITRATE
        self._codec.gop_size = KEY_EVERY
        self._codec.thread_count = 1
        self._codec.options = {"preset": "ultrafast", "tune": "zerolatency", "x264-params": "repeat-headers=1:annexb=1:scenecut=0"}

    def encode(self, picture, stamp: int, key: bool = False) -> list:
        """The parts (NAL units) of this picture (BGR). key: make it a complete one, for somebody who starts to watch."""
        if (picture.shape[1], picture.shape[0]) != self.size:
            picture = cv2.resize(picture, self.size, interpolation=cv2.INTER_LINEAR)
        yuv = cv2.cvtColor(picture, cv2.COLOR_BGR2YUV_I420)
        frame = av.VideoFrame.from_ndarray(yuv, format="yuv420p")
        frame.pts = stamp
        frame.time_base = Fraction(1, CLOCK)
        if key:
            frame.pict_type = av.video.frame.PictureType.I
        data = b"".join(bytes(p) for p in self._codec.encode(frame))
        return [part.rstrip(b"\0") for part in re.split(b"\0\0\0?\1", data) if part]


def packets(parts, stamp: int, number: int, source: int) -> list:
    """The RTP packets of one picture (RFC 6184). number: of the first packet."""
    pieces = []
    for part in parts:
        if len(part) <= PAYLOAD:
            pieces.append(part)
            continue
        kind, rest = part[0], part[1:]                          # too long: cut it (FU-A)
        for i in range(0, len(rest), PAYLOAD - 2):
            first, last = i == 0, i + PAYLOAD - 2 >= len(rest)
            pieces.append(bytes([kind & 0x60 | 28, first << 7 | last << 6 | kind & 0x1F]) + rest[i:i + PAYLOAD - 2])
    return [struct.pack("!BBHII", 0x80, 96 | (k == len(pieces) - 1) << 7, (number + k) & 0xFFFF, stamp & 0xFFFFFFFF, source) + p
            for k, p in enumerate(pieces)]


class _Viewer:
    """One program that watches the video."""

    def __init__(self, address, send):
        self.address, self.send = address, send                 # send(packet)
        self.number, self.source = random.randrange(65536), random.randrange(1 << 32)
        self.fresh = True                                       # it needs a complete picture first
        self.shown = 0                                          # pictures so far
        self.pending = queue.Queue(maxsize=2)
        self.alive = True
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while self.alive:
            item = self.pending.get()
            if item is None:
                return
            for packet in packets(*item, self.number, self.source):
                try:
                    self.send(packet)
                except OSError:
                    self.alive = False
                    return
                self.number = (self.number + 1) & 0xFFFF

    def needs_complete(self) -> bool:
        """A program often throws the first pictures away while it opens the video. It should not wait a whole second for
        the next complete one, so in the beginning there are more of them."""
        return self.fresh or (self.shown < 40 and self.shown % 4 == 0)

    def give(self, parts, stamp):
        """Send a picture; if the network is too slow, it waits for the next complete one."""
        try:
            self.pending.put_nowait((parts, stamp))
        except queue.Full:
            self.fresh = True

    def stop(self):
        self.alive = False
        try:
            self.pending.put_nowait(None)
        except queue.Full:
            pass


class VideoServer:
    """The RTSP server of all the cars.

    on_watch(ip, k) -> the number of the car whose video this program gets, or None. k: which of the ports it uses."""

    def __init__(self, on_watch, cars: int = 2, ports=(554,), size=SIZE):
        """Start to listen; raises OSError when a port is taken."""
        self.on_watch, self.size = on_watch, size
        self.viewers = [[] for _ in range(cars)]
        self._encoders = [Encoder(size) for _ in range(cars)]
        self._lock = threading.Lock()
        self._start = time.monotonic()
        # what the decoder has to know before the first picture
        head = Encoder(size).encode(np.zeros((size[1], size[0], 3), np.uint8), 0, key=True)
        self._sps, self._pps = (next(p for p in head if p[0] & 0x1F == kind) for kind in (7, 8))
        self._running = True
        self._listeners = []
        try:
            for k, port in enumerate(ports):
                self._listeners.append(socket.create_server(("", port)))
        except OSError:
            self.close()
            raise
        for k, listener in enumerate(self._listeners):
            threading.Thread(target=self._accept, args=(listener, k), daemon=True).start()

    # ------------------------------------------------------------------------------------------------- pictures
    def show(self, i: int, picture):
        """Send the new picture of car i to everybody who watches it."""
        with self._lock:
            watching = self.viewers[i] = [v for v in self.viewers[i] if v.alive]
        if not watching:
            return
        stamp = int((time.monotonic() - self._start) * CLOCK)
        parts = self._encoders[i].encode(picture, stamp, key=any(v.needs_complete() for v in watching))
        complete = any(p[0] & 0x1F == 5 for p in parts)
        for viewer in watching:
            if viewer.fresh and not complete:
                continue
            viewer.fresh = False
            viewer.shown += 1
            viewer.give(parts, stamp)

    def watching(self, i: int) -> bool:
        """Somebody watches the video of car i."""
        return any(v.alive for v in self.viewers[i])

    def drop(self, i: int):
        """Stop all the videos of car i."""
        with self._lock:
            for viewer in self.viewers[i]:
                viewer.stop()
            self.viewers[i] = []

    def close(self):
        """Stop everything."""
        self._running = False
        for listener in self._listeners:
            listener.close()
        for i in range(len(self.viewers)):
            self.drop(i)

    # --------------------------------------------------------------------------------------------- conversation
    def _accept(self, listener, k):
        while self._running:
            try:
                connection, address = listener.accept()
            except OSError:
                return
            threading.Thread(target=self._talk, args=(connection, address, k), daemon=True).start()

    def _talk(self, connection, address, k):
        """One program. Everything that it sends is checked: it can be anybody in the network."""
        connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        connection.settimeout(90)
        session, send, udp, viewer, car = f"{random.randrange(1 << 40):x}", None, [], None, None
        writing = threading.Lock()
        data = b""
        try:
            while self._running:
                while data[:1] == b"$":                         # a report about the video inside TCP: not needed
                    while len(data) < 4 or len(data) < 4 + int.from_bytes(data[2:4], "big"):
                        data += self._more(connection)
                    data = data[4 + int.from_bytes(data[2:4], "big"):]
                if b"\r\n\r\n" not in data:
                    if len(data) > 8192:
                        return
                    data += self._more(connection)
                    continue
                text, data = data.split(b"\r\n\r\n", 1)
                lines = text.decode("latin-1").split("\r\n")
                command, _, target = lines[0].partition(" ")
                target = target.rsplit(" ", 1)[0]
                fields = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
                length = fields.get("content-length", "0")
                if not length.isdigit() or int(length) > 8192:
                    return
                while len(data) < int(length):
                    data += self._more(connection)
                data = data[int(length):]
                status, extra, body = "200 OK", {}, b""
                if command == "OPTIONS":
                    extra["Public"] = "OPTIONS, DESCRIBE, SETUP, PLAY, GET_PARAMETER, TEARDOWN"
                elif command == "DESCRIBE":
                    if re.search(r"/live/ch0\d_\d", target):
                        body = self._describe(connection.getsockname()[0])
                        extra |= {"Content-Type": "application/sdp", "Content-Base": target.rstrip("/") + "/"}
                    else:
                        status = "404 Not Found"
                elif command == "SETUP":
                    asked = fields.get("transport", "")
                    ports, channel = re.search(r"client_port=(\d+)", asked), re.search(r"interleaved=(\d+)", asked)
                    if ports and "TCP" not in asked and 1023 < int(ports[1]) < 65535:
                        for s in udp:
                            s.close()
                        udp = self._two_ports()
                        there = address[0], int(ports[1])
                        send = (lambda packet, s=udp[0], to=there: s.sendto(packet, to))
                        here = udp[0].getsockname()[1]
                        extra["Transport"] = f"RTP/AVP;unicast;client_port={ports[1]}-{int(ports[1]) + 1};server_port={here}-{here + 1}"
                    elif "TCP" in asked:
                        number = int(channel[1]) & 0xFF if channel else 0

                        def send(packet, number=number):
                            with writing:
                                connection.sendall(struct.pack("!BBH", 0x24, number, len(packet)) + packet)
                        extra["Transport"] = f"RTP/AVP/TCP;unicast;interleaved={number}-{number + 1}"
                    else:
                        status = "461 Unsupported Transport"
                    extra["Session"] = f"{session};timeout=60"
                elif command == "PLAY":
                    car = self.on_watch(address[0], k) if send else None
                    if car is None:
                        status = "453 Not Enough Bandwidth"             # both cars have a driver already
                    elif viewer is None:
                        extra |= {"Session": session, "Range": "npt=0.000-"}
                elif command == "TEARDOWN":
                    extra["Session"] = session
                elif command in ("GET_PARAMETER", "SET_PARAMETER"):
                    extra["Session"] = session
                else:
                    status = "501 Not Implemented"
                answer = f"RTSP/1.0 {status}\r\nCSeq: {fields.get('cseq', '0')[:20]}\r\n"
                answer += "".join(f"{k}: {v}\r\n" for k, v in extra.items())
                if body:
                    answer += f"Content-Length: {len(body)}\r\n"
                with writing:
                    connection.sendall(answer.encode() + b"\r\n" + body)
                if command == "PLAY" and car is not None and viewer is None:
                    viewer = _Viewer(address, send)
                    with self._lock:
                        self.viewers[car].append(viewer)
                if command == "TEARDOWN":
                    return
        except (OSError, ValueError):
            pass                                                # the program is gone
        finally:
            if viewer is not None:
                viewer.stop()
            connection.close()
            for s in udp:
                s.close()

    @staticmethod
    def _more(connection) -> bytes:
        data = connection.recv(4096)
        if not data:
            raise ConnectionError
        return data

    @staticmethod
    def _two_ports():
        """Two free UDP ports in a row, the first one even: one for the video, one for reports."""
        for _ in range(200):
            port = random.randrange(20000, 60000, 2)
            pair = []
            try:
                for k in (0, 1):
                    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    pair.append(s)
                    s.bind(("", port + k))
                pair[0].setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 20)
                return pair
            except OSError:
                for s in pair:
                    s.close()
        raise OSError("no free ports")

    def _describe(self, ip: str) -> bytes:
        """What kind of video this is (SDP)."""
        sets = ",".join(base64.b64encode(p).decode() for p in (self._sps, self._pps))
        return "\r\n".join([
            "v=0", f"o=- 0 0 IN IP4 {ip}", "s=live", "c=IN IP4 0.0.0.0", "t=0 0", "a=control:*", "a=range:npt=0-",
            f"m=video 0 RTP/AVP 96", "a=rtpmap:96 H264/90000",
            f"a=fmtp:96 packetization-mode=1;profile-level-id={self._sps[1:4].hex()};sprop-parameter-sets={sets}",
            "a=control:track0", ""]).encode()
