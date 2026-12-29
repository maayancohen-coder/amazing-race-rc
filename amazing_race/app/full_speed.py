"""Asks Windows not to slow this program down when another window is in front of it. The host has to send its video also while
the user looks at the window of a driver."""

import ctypes
import sys


class _Throttling(ctypes.Structure):
    _fields_ = [("version", ctypes.c_ulong), ("control", ctypes.c_ulong), ("state", ctypes.c_ulong)]


def full_speed() -> bool:
    """True when Windows agreed. Other systems do not need it (the Mac: "LSAppNapIsDisabled" in the .spec file)."""
    if sys.platform != "win32":
        return False
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
    # 1: save power by running slower, 4: wake up late from a sleep. control: we decide about both; state 0: neither of them
    wish = _Throttling(1, 1 | 4, 0)
    return bool(kernel.SetProcessInformation(kernel.GetCurrentProcess(), 4, ctypes.byref(wish), ctypes.sizeof(wish)))
