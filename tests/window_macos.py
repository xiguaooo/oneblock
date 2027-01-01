"""Post only to owned player PIDs; never send to the foreground desktop."""

from ctypes import *
from pathlib import Path
import os, subprocess, time


class Pt(Structure):
    _fields_ = [("x", c_double), ("y", c_double)]


class Rect(Structure):
    _fields_ = [("p", Pt), ("size", Pt)]


cg = CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
release = CDLL(
    "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
).CFRelease
release.argtypes = [c_void_p]
cg.CGDisplayBounds.restype = Rect
area = cg.CGDisplayBounds(cg.CGMainDisplayID()).size
cg.CGEventCreateKeyboardEvent.argtypes = [c_void_p, c_uint16, c_bool]
cg.CGEventCreateMouseEvent.argtypes = [c_void_p, c_uint32, Pt, c_uint32]
cg.CGEventCreateKeyboardEvent.restype = cg.CGEventCreateMouseEvent.restype = c_void_p
cg.CGEventPostToPid.argtypes = [c_int, c_void_p]


def post(proc, event):
    if proc.poll() is None:
        cg.CGEventPostToPid(proc.pid, event)
    release(event)


for name, cmd in [
    ("python", ["python3", "main.py"]),
    ("cpp", ["./game"]),
    ("rust", ["target/debug/oneblock-player"]),
    ("java", ["java", "Main"]),
]:
    target = Path("showcase/evidence").absolute() / (name + ".png")
    mark = target.stat().st_mtime_ns if target.exists() else 0
    env = dict(os.environ, OB_CAPTURE=str(target))
    env.pop("PYTHONPATH", None)
    print("---", name, flush=True)
    with subprocess.Popen(cmd, cwd="showcase/" + name, env=env) as proc:
        start = time.monotonic()
        while (
            proc.poll() is None
            and time.monotonic() - start < 30
            and (not target.exists() or target.stat().st_mtime_ns == mark)
        ):
            time.sleep(0.02)
        if (
            proc.poll() is None
            and target.exists()
            and target.stat().st_mtime_ns != mark
            and cg.CGPreflightPostEventAccess()
        ):
            for down in [True, False]:
                post(proc, cg.CGEventCreateKeyboardEvent(None, 2, down))
                time.sleep(0.20 if down else 0.07)
            for ev in [5, 1, 6, 2]:
                post(
                    proc,
                    cg.CGEventCreateMouseEvent(
                        None, ev, Pt(area.x / 2 - 125, area.y / 2 + 40), 0
                    ),
                )
                time.sleep(0.11)
            post(proc, cg.CGEventCreateKeyboardEvent(None, 53, True))
            time.sleep(0.05)
            post(proc, cg.CGEventCreateKeyboardEvent(None, 53, False))
        try:
            rc = proc.wait(timeout=6)
        except subprocess.TimeoutExpired:
            proc.terminate()
            rc = proc.wait(timeout=5)
        print("exit", rc, "seconds", round(time.monotonic() - start, 2), flush=True)
