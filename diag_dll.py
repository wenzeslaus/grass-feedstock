"""Diagnose why the GRASS libraries do not load through ctypes on Windows.

Run as: grass --tmp-project XY --exec python diag_dll.py
Each load experiment runs in a fresh Python process, because a DLL loaded
once stays in the process and would hide the next experiment.
"""

import ctypes
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback

PREFIX = os.environ["CONDA_PREFIX"]
GISBASE = glob.glob(os.path.join(PREFIX, "Library", "lib", "grass8*"))[0]
GRASS_LIB = os.path.join(GISBASE, "lib")
LIB_BIN = os.path.join(PREFIX, "Library", "bin")
SYSDIR = os.path.join(os.environ["SystemRoot"], "System32")
TOP = ["grass_gis", "grass_gproj", "grass_vector"]


def norm(p):
    return os.path.normcase(os.path.abspath(p))


def path_dirs():
    """Directories on PATH the way the GRASS loader adds them."""
    return [p for p in os.environ["PATH"].split(";") if p and os.path.exists(p)]


def is_conda(p):
    return norm(p).startswith(norm(PREFIX)) or norm(p).startswith(norm(GISBASE))


def top_dll(name):
    hits = sorted(glob.glob(os.path.join(GRASS_LIB, name + "*.dll")))
    return hits[0] if hits else None


def module_path(handle):
    buf = ctypes.create_unicode_buffer(1024)
    f = ctypes.windll.kernel32.GetModuleFileNameW
    f.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32]
    f(handle, buf, 1024)
    return buf.value


def child(spec):
    """Add DLL directories, load DLLs, print one JSON line per load."""
    for d in spec["dirs"]:
        os.add_dll_directory(d)
    for item in spec["load"]:
        try:
            h = ctypes.CDLL(item)._handle
            res = {"load": item, "ok": True, "path": module_path(h)}
        except OSError as e:
            res = {"load": item, "ok": False, "winerror": getattr(e, "winerror", None), "error": str(e)}
        print("RES " + json.dumps(res), flush=True)


def run_child(dirs, load):
    spec = json.dumps({"dirs": dirs, "load": load})
    p = subprocess.run(
        [sys.executable, os.path.abspath(__file__), "--child", spec],
        capture_output=True, text=True, errors="replace",
    )
    out = [json.loads(l[4:]) for l in p.stdout.splitlines() if l.startswith("RES ")]
    if p.returncode or len(out) != len(load):
        print("  child rc", p.returncode, p.stderr[-2000:])
    return out


def summary(results):
    return ", ".join(
        f"{os.path.basename(r['load'])}: " + ("OK" if r["ok"] else f"FAIL [WinError {r['winerror']}] {r['error']}")
        for r in results
    )


def pe_imports(path):
    import pefile

    pe = pefile.PE(path, fast_load=True)
    pe.parse_data_directories(
        directories=[
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
        ]
    )
    normal = [e.dll.decode() for e in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])]
    delay = [e.dll.decode() for e in getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", [])]
    return normal, delay


def pe_info(path):
    import pefile

    try:
        pe = pefile.PE(path, fast_load=True)
        machine = {0x8664: "x64", 0x14C: "x86", 0xAA64: "arm64"}.get(pe.FILE_HEADER.Machine, hex(pe.FILE_HEADER.Machine))
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
        ver = ""
        for fi in getattr(pe, "FileInfo", []) or []:
            for entry in fi:
                for st in getattr(entry, "StringTable", []):
                    ver = st.entries.get(b"FileVersion", b"").decode(errors="replace") or ver
        return f"{machine} {os.path.getsize(path)} B ver={ver!r}"
    except Exception as e:  # noqa: BLE001
        return f"? ({e})"


def find_in(dirs, name):
    return [os.path.join(d, name) for d in dirs if os.path.isfile(os.path.join(d, name))]


def closure(roots, good_dirs):
    """Dependency closure resolved in the conda directories (the good case)."""
    seen, todo, found, delay_only, system, missing = {}, list(roots), {}, set(), set(), set()
    while todo:
        path = todo.pop()
        name = os.path.basename(path).lower()
        if name in seen:
            continue
        seen[name] = path
        normal, delay = pe_imports(path)
        for dep, is_delay in [(d, False) for d in normal] + [(d, True) for d in delay]:
            low = dep.lower()
            if low.startswith(("api-ms-", "ext-ms-")):
                continue
            hit = find_in([os.path.dirname(path)] + good_dirs, dep)
            if hit:
                found.setdefault(low, hit[0])
                if is_delay and low not in seen:
                    delay_only.add(low)
                elif not is_delay:
                    delay_only.discard(low)
                if low not in seen:
                    todo.append(hit[0])
            elif os.path.isfile(os.path.join(SYSDIR, dep)):
                system.add(low)
            else:
                missing.add(low)
    return found, delay_only, system, missing


def main():
    pdirs = path_dirs()
    print("=== Python", sys.version, sys.executable)
    print("=== CONDA_PREFIX", PREFIX, "GISBASE", GISBASE)
    print("=== CONDA env vars", {k: v for k, v in os.environ.items() if "CONDA_DLL" in k})
    print("=== PATH entries (in order)")
    for i, p in enumerate(os.environ["PATH"].split(";")):
        print(f"  {i:2d} {'conda' if p and is_conda(p) else '     '} {'   ' if p and os.path.exists(p) else 'NO '} {p}")
    print("=== GRASS DLLs", [os.path.basename(p) for p in glob.glob(os.path.join(GRASS_LIB, "*.dll"))][:80])
    loader = os.path.join(GISBASE, "etc", "python", "grass", "lib", "ctypes_loader.py")
    src = open(loader).read()
    i = src.find("class WindowsLibraryLoader")
    print("=== Installed loader", loader, "\n" + src[i : i + 700])

    tops = [top_dll(n) for n in TOP]
    print("=== Top DLLs", tops)
    gdal = find_in([LIB_BIN], "gdal.dll") or glob.glob(os.path.join(LIB_BIN, "gdal*.dll"))
    print("=== GDAL DLL", gdal)
    conda_dirs = [p for p in pdirs if is_conda(p)]
    good_dirs = [GRASS_LIB, LIB_BIN] + [d for d in conda_dirs if norm(d) not in (norm(GRASS_LIB), norm(LIB_BIN))]
    print("=== Conda dirs", good_dirs)

    print("\n=== Direct imports")
    for t in [tops[2], gdal[0]]:
        n, d = pe_imports(t)
        print(f"  {os.path.basename(t)}: {n}\n    delay: {d}")

    found, delay_only, system, missing = closure([t for t in tops if t] + gdal[:1], good_dirs)
    print(f"\n=== Closure of grass_gis/gproj/vector + gdal: {len(found)} non-system DLLs, system {sorted(system)}, missing {sorted(missing)}, delay-only {sorted(delay_only)}")
    windir = norm(os.environ["SystemRoot"])
    others = [p for p in pdirs if not is_conda(p) and not norm(p).startswith(windir)]
    dups = {}
    for name, good in sorted(found.items()):
        hits = [h for h in find_in(others, name) if norm(os.path.dirname(h)) != norm(SYSDIR)]
        if hits:
            dups[name] = hits
            print(f"  {name}: conda {good} [{pe_info(good)}]")
            for h in hits:
                print(f"      also {h} [{pe_info(h)}]")
    print("=== Dependency names with copies in non-conda PATH dirs:", len(dups))

    print("\n=== Experiments (fresh process each); loading by full path:", [os.path.basename(t) for t in tops])
    variants = {
        "A all PATH dirs in PATH order (as the GRASS loader)": pdirs,
        "A' all PATH dirs in reverse order": pdirs[::-1],
        "B conda dirs only": good_dirs,
        "C no add_dll_directory": [],
    }
    res_a = None
    for label, dirs in variants.items():
        r = run_child(dirs, tops)
        print(f"  {label}: {summary(r)}")
        if label.startswith("A "):
            res_a = r

    print("\n=== Which copy each closure DLL resolves to, by name, with all PATH dirs (A)")
    r = run_child(pdirs, sorted(found))
    for x in r:
        where = x["path"] if x["ok"] else f"FAIL [WinError {x['winerror']}] {x['error']}"
        flag = "" if (x["ok"] and is_conda(x["path"])) else "   <-- not conda"
        print(f"  {x['load']}: {where}{flag}")

    print("\n=== Bisect: conda dirs + one other PATH dir (extra last / extra first)")
    bad_dirs = []
    for d in others:
        r1 = run_child(good_dirs + [d], tops)
        r2 = run_child([d] + good_dirs, tops)
        ok1 = all(x["ok"] for x in r1)
        ok2 = all(x["ok"] for x in r2)
        print(f"  {'ok ' if ok1 else 'BAD'} {'ok ' if ok2 else 'BAD'} {d}")
        if not (ok1 and ok2):
            print(f"      last: {summary(r1)}\n      first: {summary(r2)}")
            bad_dirs.append(d)

    print(
        "\n=== Pinpoint: conda dirs + a copy of the DLLs of a bad dir without the"
        " closure DLLs except one (so its own dependencies stay available)"
    )
    for d in bad_dirs:
        base = tempfile.mkdtemp()
        all_dlls = [f for f in os.listdir(d) if f.lower().endswith(".dll")]
        if len(all_dlls) > 600:
            print(f"  {d}: {len(all_dlls)} DLLs, too many to copy, skipped")
            continue
        for f in all_dlls:
            shutil.copy2(os.path.join(d, f), base)
        cands = [f for f in all_dlls if f.lower() in found]
        print(f"  {d}: {len(all_dlls)} DLLs, closure names here: {cands}")
        for cand in [None] + cands:
            tmp = tempfile.mkdtemp()
            for f in all_dlls:
                if f.lower() not in found or f == cand:
                    os.link(os.path.join(base, f), os.path.join(tmp, f))
            ok = []
            for dirs in (good_dirs + [tmp], [tmp] + good_dirs):
                r = run_child(dirs, tops)
                ok.append(all(x["ok"] for x in r))
            info = pe_info(os.path.join(d, cand)) if cand else "(no closure DLLs, only the others)"
            print(f"    {'ok ' if ok[0] else 'BAD'} {'ok ' if ok[1] else 'BAD'} {cand} {info} {'' if all(ok) else summary(r)}")
            shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(base, ignore_errors=True)

    print("\n=== Real import with the installed loader, real exception printed")
    code = r"""
import sys, traceback
import grass.lib.ctypes_loader as L
cls = type(L.load_library)
def call(self, libname):
    for path in self.getpaths(libname):
        try:
            return self.Lookup(path)
        except Exception as e:
            print("LOADER", libname, path, repr(e))
    raise ImportError("Could not load %s." % libname)
cls.__call__ = call
for m in ("grass.lib.gis", "grass.lib.gproj", "grass.lib.vector", "grass.pygrass.vector"):
    try:
        __import__(m)
        print("IMPORT OK", m)
    except Exception as e:
        print("IMPORT FAIL", m, repr(e))
"""
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, errors="replace")
    print((p.stdout + p.stderr)[-6000:])


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--child":
        child(json.loads(sys.argv[2]))
    else:
        try:
            main()
        except Exception:
            traceback.print_exc()
            sys.exit(1)
