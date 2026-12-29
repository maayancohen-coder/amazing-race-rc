"""Lets a program for the real car drive the car of another computer, without any change in the program.

The program always talks to 172.16.11.1. So this computer takes that address for itself, only inside the computer, and passes
everything on to the host:

    the driver's own program  <-->  172.16.11.1 (this file)  <-->  the host: link/server.py

The video always comes from the host inside the TCP connection that starts here. So no firewall on this computer has to be
opened, also when the program asks for video over UDP.
"""

import ctypes
import re
import socket
import subprocess
import sys
import threading
import time

from amazing_race.link.protocol import CAR_IP, CONTROL_PORT, VIDEO_PORT, parse
from amazing_race.link.server import addresses
from amazing_race.link.video import VideoServer

MOST = 65536                     # longer messages are not from a car


# -------------------------------------------------------------------------------------------- the address of the car
def has_address(ip: str = CAR_IP) -> bool:
    """This computer has this address now."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.bind((ip, 0))
        except OSError:
            return False
    return True


def address_command(add: bool) -> str:
    """The command that gives the address of the car to this computer, or takes it back. It reaches only programs on the same
    computer, and it is forgotten when the computer restarts."""
    if sys.platform == "win32":                              # interface 1: the "loopback", the network inside the computer
        return (f"interface ipv4 add address 1 {CAR_IP} 255.255.255.255 store=active" if add
                else f"interface ipv4 delete address 1 {CAR_IP} store=active")
    if sys.platform == "darwin":
        return f"/sbin/ifconfig lo0 {'alias' if add else '-alias'} {CAR_IP}"
    return f"ip addr {'add' if add else 'del'} {CAR_IP}/32 dev lo"


def change_address(add: bool, seconds: float = 15.0):
    """Ask the user for the permission of an administrator, and do it. Raises PermissionError when it did not work."""
    if has_address() == add:
        return
    command = address_command(add)
    if sys.platform == "win32":
        ctypes.windll.shell32.ShellExecuteW(None, "runas", "netsh", command, None, 0)
    elif sys.platform == "darwin":
        subprocess.run(["osascript", "-e", f'do shell script "{command}" with administrator privileges'], capture_output=True)
    end = time.monotonic() + seconds
    while has_address() != add:
        if time.monotonic() > end:
            raise PermissionError(f"The computer did not {'take' if add else 'give back'} the address {CAR_IP}.")
        time.sleep(0.1)


def is_here(host: str) -> bool:
    """The host is this computer."""
    return host == "localhost" or host.startswith("127.") or host in addresses()


# ------------------------------------------------------------------------------------------------------- the messages
class _Reader:
    """Cuts what comes from one side into whole messages."""

    def __init__(self, connection):
        self.connection, self.data = connection, b""

    def _need(self, n):
        while len(self.data) < n:
            more = self.connection.recv(65536)
            if not more:
                raise ConnectionError
            self.data += more

    def next(self) -> tuple:
        """(head, body) of a text message, or (None, a piece of video with its 4 bytes in front)."""
        self._need(1)
        if self.data[:1] == b"$":
            self._need(4)
            n = 4 + int.from_bytes(self.data[2:4], "big")
            self._need(n)
            piece, self.data = self.data[:n], self.data[n:]
            return None, piece
        while b"\r\n\r\n" not in self.data:
            if len(self.data) > MOST:
                raise ConnectionError
            self._need(len(self.data) + 1)
        head, self.data = self.data.split(b"\r\n\r\n", 1)
        length = re.search(rb"(?im)^content-length:\s*(\d{1,5})\s*$", head.replace(b"\r", b""))
        n = int(length[1]) if length else 0
        self._need(n)
        body, self.data = self.data[:n], self.data[n:]
        return head, body


class Bridge:
    """Stands on the computer of the driver and looks like the car."""

    def __init__(self, host: str, ports=(CONTROL_PORT, VIDEO_PORT), host_ports=(CONTROL_PORT, VIDEO_PORT)):
        """Start to listen; raises OSError when another program uses the ports."""
        self.host, self.host_ports = host, host_ports
        self.last_video = self.last_command = float("-inf")
        self._running = True
        self._own = {CAR_IP, "127.0.0.1", *addresses()}
        self._commands = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # not only on 172.16.11.1: a Mac lets a normal program use port 554 only on all the addresses together
            self._commands.bind(("", ports[0]))
            self._listener = socket.create_server(("", ports[1]))
        except OSError:
            self._commands.close()
            self._out.close()
            raise
        for work in (self._pass_commands, self._accept):
            threading.Thread(target=work, daemon=True).start()

    @property
    def video(self) -> bool:
        """The video of the car arrives at the program."""
        return time.monotonic() - self.last_video < 1.0

    @property
    def commands(self) -> bool:
        """The program sends commands."""
        return time.monotonic() - self.last_command < 1.0

    def close(self):
        """Stop everything."""
        self._running = False
        for s in (self._commands, self._out, self._listener):
            s.close()

    def _pass_commands(self):
        while self._running:
            try:
                packet, address = self._commands.recvfrom(64)
                if address[0] in self._own and parse(packet) is not None:
                    self._out.sendto(packet, (self.host, self.host_ports[0]))
                    self.last_command = time.monotonic()
            except OSError:                                  # closed, or the network is away for a moment
                time.sleep(0.01)

    def _accept(self):
        while self._running:
            try:
                connection, address = self._listener.accept()
            except OSError:
                return
            if address[0] in self._own:                      # only for programs on this computer
                threading.Thread(target=self._talk, args=(connection,), daemon=True).start()
            else:
                connection.close()

    def _talk(self, program):
        """One conversation about the video: from the program to the host here, and back in a second thread."""
        udp = []                                             # [our two sockets, the address of the program]
        host = None
        try:
            host = socket.create_connection((self.host, self.host_ports[1]), 5)
            for s in (program, host):
                s.settimeout(None)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(target=self._back, args=(host, program, udp), daemon=True).start()
            reader = _Reader(program)
            while self._running:
                head, body = reader.next()
                if head is None:
                    continue                                 # a report about the video: nobody needs it
                port = re.search(rb"client_port=(\d{4,5})", head)
                if head.startswith(b"SETUP") and port and b"/TCP" not in head and 1023 < int(port[1]) < 65535:
                    udp[:] = [VideoServer._two_ports(), (program.getpeername()[0], int(port[1]))]
                    head = re.sub(rb"(?im)^transport:[^\r\n]*", b"Transport: RTP/AVP/TCP;unicast;interleaved=0-1", head)
                host.sendall(head + b"\r\n\r\n" + body)
        except OSError:
            pass                                             # one of them is gone
        finally:
            for s in (program, host, *(udp[0] if udp else ())):
                if s is not None:
                    _end(s)

    def _back(self, host, program, udp):
        reader = _Reader(host)
        try:
            while self._running:
                head, body = reader.next()
                if head is None:
                    if udp:
                        udp[0][0].sendto(body[4:], udp[1])
                    else:
                        program.sendall(body)
                    self.last_video = time.monotonic()
                    continue
                if udp:
                    here, there = udp[0][0].getsockname()[1], udp[1][1]
                    ports = f"client_port={there}-{there + 1};server_port={here}-{here + 1}"
                    head = re.sub(rb"(?im)^transport:[^\r\n]*", f"Transport: RTP/AVP;unicast;{ports}".encode(), head)
                program.sendall(head + b"\r\n\r\n" + body)
        except OSError:
            pass
        finally:
            _end(program)                                    # wakes the other thread
            _end(host)


def _end(s):
    try:
        s.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    s.close()
