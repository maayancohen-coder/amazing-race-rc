# Packs the app into the folder dist/AmazingRace:   pyinstaller --noconfirm packaging/AmazingRace.spec
import importlib.util
import os
import sys

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.dirname(SPECPATH)
sys.path.insert(0, ROOT)

# A loaded driver may import any module of the standard library, and PyInstaller sees only what the app uses.
NOT_FOR_DRIVERS = {"antigravity", "ensurepip", "idlelib", "lib2to3", "test", "this", "tkinter", "turtle", "turtledemo"}
standard = []
for name in sorted(sys.stdlib_module_names - NOT_FOR_DRIVERS):
    if name.startswith("_") or name in sys.builtin_module_names:
        continue
    spec = importlib.util.find_spec(name)
    if spec is None:
        continue                                      # belongs to another operating system
    standard.append(name)
    if spec.submodule_search_locations:
        standard += [m for m in collect_submodules(name, on_error="ignore") if ".test" not in m]

a = Analysis(
    [os.path.join(ROOT, "amazing_race", "__main__.py")],
    pathex=[ROOT],
    datas=[
        (os.path.join(ROOT, "amazing_race", "sim", "tracks"), "amazing_race/sim/tracks"),
        (os.path.join(ROOT, "amazing_race", "driving", "profiles.json"), "amazing_race/driving"),
        (os.path.join(ROOT, "drivers"), "drivers"),
        (os.path.join(ROOT, "packaging", "app.ico"), "packaging"),
        (os.path.join(ROOT, "LICENSE"), "."),
    ],
    hiddenimports=collect_submodules("amazing_race") + ["onnxruntime"] + standard,
    excludes=["tkinter", "pytest", "PyInstaller"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="AmazingRace", console=False,
          icon=os.path.join(ROOT, "packaging", "app.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="AmazingRace")
