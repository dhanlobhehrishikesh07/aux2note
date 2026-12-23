"""
native/build_native.py  (Aux2Note Spatial Audio v3 / Phase B Pro — Native C99 Builder)
"""
import glob, os, platform, shutil, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "spatial_accel.c")

def target_lib_path():
    sys_name = platform.system().lower()
    if sys_name == "windows": return os.path.join(HERE, "spatial_accel.dll")
    if sys_name == "darwin": return os.path.join(HERE, "libspatial_accel.dylib")
    return os.path.join(HERE, "libspatial_accel.so")

def find_compiler():
    sys_name = platform.system().lower()
    if sys_name == "windows":
        for nm in ("gcc", "clang"):
            p = shutil.which(nm)
            if p: return ("gcc", p)
        candidates = [
            r"C:\msys64\ucrt64\bin\gcc.exe",
            r"C:\msys64\mingw64\bin\gcc.exe",
            r"C:\mingw64\bin\gcc.exe",
            r"C:\TDM-GCC-64\bin\gcc.exe",
            r"C:\Program Files\LLVM\bin\clang.exe",
        ]
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            candidates.extend(glob.glob(os.path.join(local_app, "Microsoft", "WinGet", "Packages", "*MinGW*", "*", "bin", "gcc.exe")))
            candidates.extend(glob.glob(os.path.join(local_app, "Microsoft", "WinGet", "Packages", "*WinLibs*", "*", "bin", "gcc.exe")))
            candidates.extend(glob.glob(os.path.join(local_app, "Programs", "mingw*", "bin", "gcc.exe")))
        for c in candidates:
            if os.path.isfile(c): return ("gcc", c)
        cl = shutil.which("cl")
        if cl: return ("msvc", cl)
        return (None, None)
    for nm in ("gcc", "clang", "cc"):
        p = shutil.which(nm)
        if p: return ("gcc", p)
    return (None, None)

def build(verbose=True):
    out = target_lib_path()
    sys_name = platform.system().lower()
    kind, cc = find_compiler()
    if not cc:
        if verbose:
            print("[spatial_native] No C compiler found (gcc/clang/cl). Using optimized NumPy fallback.")
        return None
    if sys_name == "windows":
        cmd = [cc, "/nologo", "/O2", "/LD", SRC, f"/Fe:{out}"] if kind == "msvc" else [cc, "-O3", "-march=native", "-shared", "-o", out, SRC, "-lm"]
    else:
        cmd = [cc, "-O3", "-fPIC", "-shared", "-o", out, SRC, "-lm"]
    if verbose: print(f"[spatial_native] Building: {' '.join(cmd)}")
    env = dict(os.environ)
    if sys_name == "windows" and cc:
        env["PATH"] = os.path.dirname(cc) + os.pathsep + env.get("PATH", "")
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if r.returncode != 0 and "-march=native" in cmd:
        cmd = [x for x in cmd if x != "-march=native"]
        r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        if verbose: print(f"[spatial_native] Build failed (exit {r.returncode}): {r.stderr.strip()}")
        return None
    if verbose and os.path.isfile(out):
        print(f"[spatial_native] Built OK: {out} ({os.path.getsize(out)} bytes)")
    return out

if __name__ == "__main__":
    build(verbose=True)
