"""
native/build_native.py  (Aux2Note Spatial Audio v3 — Native C99 Builder)

Compiles `native/spatial_accel.c` into the platform shared library:
  * Windows : native/spatial_accel.dll  (MinGW gcc or MSVC cl)
  * Linux   : native/libspatial_accel.so
  * macOS   : native/libspatial_accel.dylib

Safe to run on any machine: if no C compiler is installed, Aux2Note
automatically falls back to vectorized NumPy with identical numerical results.
"""

import os
import platform
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "spatial_accel.c")


def target_lib_path():
    sys_name = platform.system().lower()
    if sys_name == "windows":
        return os.path.join(HERE, "spatial_accel.dll")
    if sys_name == "darwin":
        return os.path.join(HERE, "libspatial_accel.dylib")
    return os.path.join(HERE, "libspatial_accel.so")


def build(verbose=True):
    out = target_lib_path()
    sys_name = platform.system().lower()

    if sys_name == "windows":
        gcc = shutil.which("gcc") or shutil.which("clang")
        cl = shutil.which("cl")
        if gcc:
            cmd = [gcc, "-O3", "-shared", "-o", out, SRC, "-lm"]
        elif cl:
            cmd = [cl, "/nologo", "/O2", "/LD", SRC, f"/Fe:{out}"]
        else:
            if verbose:
                print("[spatial_native] No C compiler found (gcc/clang/cl). Using pure-NumPy fallback.")
            return None
    else:
        cc = shutil.which("gcc") or shutil.which("clang") or shutil.which("cc")
        if not cc:
            if verbose:
                print("[spatial_native] No C compiler found. Using pure-NumPy fallback.")
            return None
        cmd = [cc, "-O3", "-fPIC", "-shared", "-o", out, SRC, "-lm"]

    if verbose:
        print("[spatial_native] Building:", " ".join(cmd))
    res = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True)
    if res.returncode != 0:
        if verbose:
            print("[spatial_native] Build failed:", res.stderr.strip())
        return None
    if verbose:
        print(f"[spatial_native] Built OK: {out} ({os.path.getsize(out)} bytes)")
    return out


if __name__ == "__main__":
    p = build(verbose=True)
    sys.exit(0 if p else 1)
