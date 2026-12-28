"""Start the app: python -m amazing_race

    --smoke-test RESULT_FILE    open no window; check that the (installed) program works and write what was found.
                                Used by GitHub Actions on the real installer.
"""

import multiprocessing
import sys


def drive_over_the_network() -> str:
    """Be the host and the guest at once: the video has to arrive, and the car has to move."""
    import threading
    import time

    from amazing_race.link.ex4_car_link import CarLink, CarLinkConfig
    from amazing_race.link.protocol import CONTROL_PORT, VIDEO_PATH, VIDEO_PORT
    from amazing_race.link.server import CarServer, LiveHeat

    # on Linux only an administrator may use port 554
    video = 8554 if sys.platform.startswith("linux") else VIDEO_PORT
    server = CarServer(video_ports=(video, video + 1))
    heat = LiveHeat(server, "class_mat", racing=False)
    found = []

    def guest():
        with CarLink(CarLinkConfig(ip="127.0.0.1", rtsp_url=f"rtsp://127.0.0.1:{video}{VIDEO_PATH}")) as car:
            for _ in range(20):
                picture, _, _ = car.read(5.0)
                if picture is not None:
                    found.append(picture.shape)
                car.drive(50, 40)

    thread = threading.Thread(target=guest, daemon=True)
    try:
        thread.start()
        fastest, end, last = 0.0, time.monotonic() + 60, time.monotonic()
        while thread.is_alive() and time.monotonic() < end:
            now = time.monotonic()
            heat.tick(now - last)
            last = now
            fastest = max(fastest, heat.commands[0].speed)
            time.sleep(0.02)
    finally:
        heat.close()
        server.close()
    assert len(found) == 20, f"only {len(found)} of 20 pictures arrived"
    assert fastest > 30, f"the commands did not arrive: Speed {fastest:.0f} %"
    return f"{len(found)} pictures {found[0]}, Speed {fastest:.0f} %"


def smoke_test(result_file: str) -> int:
    """Check the parts that can be missing in a packed program. 0 = everything works."""
    import importlib
    import tempfile
    import traceback
    from pathlib import Path

    lines, code = [], 0
    try:
        import cv2
        import numpy
        import onnxruntime

        from amazing_race import __version__
        from amazing_race.app.check import check_driver, first_picture
        from amazing_race.app.window import ICON, NETWORK_DRIVERS, TEMPLATE
        from amazing_race.driving.profile import profile_config
        from amazing_race.link.video import Encoder
        from amazing_race.sim.track import Track
        from amazing_race.vision.detector import Detector

        lines.append(f"version {__version__}, numpy {numpy.__version__}, cv2 {cv2.__version__}, "
                     f"onnxruntime {onnxruntime.__version__}")
        profile_config()
        assert Encoder().encode(numpy.zeros((360, 640, 3), numpy.uint8), 0, key=True), "no video"
        Detector()                       # the YOLO model is there and can be loaded
        assert ICON.is_file(), "the icon is missing"
        lines.append("tracks: " + ", ".join(Track.available()))
        picture = first_picture("class_mat")
        lines.append(f"template driver: {check_driver(TEMPLATE, picture)}")
        for path in NETWORK_DRIVERS.values():
            lines.append(f"network driver: {check_driver(path, picture)}")
        # a driver from outside that uses modules the app itself does not use, and print()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "outside_driver.py"
            path.write_text("import colorsys, fractions, sqlite3, statistics, wave, xml.dom.minidom\n"
                            "import onnxruntime\n"
                            "from amazing_race.api import Command, Driver\n"
                            "class Outside(Driver):\n"
                            "    name = 'Outside'\n"
                            "    def step(self, obs):\n"
                            "        print('hello')\n"
                            "        return Command(statistics.mean([40, 60]), 30)\n", encoding="utf-8")
            lines.append(f"outside driver: {check_driver(path, picture)}")
        lines.append(f"network: {drive_over_the_network()}")
        importlib.import_module("PySide6.QtWidgets")
        lines.append("OK")
    except BaseException:
        lines.append(traceback.format_exc())
        code = 1
    Path(result_file).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return code


def main() -> int:
    """The entry point of the program."""
    if len(sys.argv) == 3 and sys.argv[1] == "--smoke-test":
        return smoke_test(sys.argv[2])
    from amazing_race.app.window import run
    return run()


if __name__ == "__main__":
    # First of all: in a packed program every driver process starts here again, and this call takes it to its work.
    multiprocessing.freeze_support()
    sys.exit(main())
