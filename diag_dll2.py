"""Follow-up of diag_dll.py: missing sqlite3 symbols and search order.

Run as: grass --tmp-project XY --exec python diag_dll2.py
"""

import glob
import os
import shutil
import subprocess
import sys
import tempfile

import pefile

PREFIX = os.environ["CONDA_PREFIX"]
LIB_BIN = os.path.join(PREFIX, "Library", "bin")
GRASS_LIB = glob.glob(os.path.join(PREFIX, "Library", "lib", "grass8*", "lib"))[0]
BAD = r"C:\Program Files\Amazon\AWSCLIV2\sqlite3.dll"


def exports(path):
    pe = pefile.PE(path, fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_EXPORT"]])
    return {e.name.decode() for e in pe.DIRECTORY_ENTRY_EXPORT.symbols if e.name}


def imports_from(path, dll):
    pe = pefile.PE(path, fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
    for e in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
        if e.dll.decode().lower() == dll:
            return {i.name.decode() for i in e.imports if i.name}
    return None


good = exports(os.path.join(LIB_BIN, "sqlite3.dll"))
bad = exports(BAD)
print(f"=== sqlite3 exports: conda {len(good)}, AWS CLI {len(bad)}; missing in AWS CLI copy: {len(good - bad)}")
print("   ", sorted(good - bad))
print("=== DLLs in Library\\bin and GRASS lib that import sqlite3.dll, and the imports the AWS CLI copy lacks")
for d in (LIB_BIN, GRASS_LIB):
    for p in sorted(glob.glob(os.path.join(d, "*.dll"))):
        imp = imports_from(p, "sqlite3.dll")
        if imp:
            print(f"  {os.path.basename(p)}: imports {len(imp)}, missing {sorted(imp - bad)}")

print("=== Search order of os.add_dll_directory directories (same DLL in two dirs)")
code = r"""
import ctypes, os, sys
for d in sys.argv[1:]:
    os.add_dll_directory(d)
h = ctypes.CDLL("zlib.dll")._handle
buf = ctypes.create_unicode_buffer(1024)
f = ctypes.windll.kernel32.GetModuleFileNameW
f.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32]
f(h, buf, 1024)
print(buf.value)
"""
d1, d2 = tempfile.mkdtemp(prefix="first-"), tempfile.mkdtemp(prefix="second-")
for d in (d1, d2):
    shutil.copy2(os.path.join(LIB_BIN, "zlib.dll"), d)
for order in ([d1, d2], [d2, d1]):
    p = subprocess.run([sys.executable, "-c", code, *order], capture_output=True, text=True)
    print(f"  added {[os.path.basename(x) for x in order]} -> loaded {p.stdout.strip()} {p.stderr.strip()[-300:]}")

print("=== Without any os.add_dll_directory, where gdal.dll and sqlite3.dll load from (conda Python's own setup)")
code = r"""
import ctypes
for n in ("gdal.dll", "sqlite3.dll"):
    try:
        h = ctypes.CDLL(n)._handle
        buf = ctypes.create_unicode_buffer(1024)
        f = ctypes.windll.kernel32.GetModuleFileNameW
        f.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32]
        f(h, buf, 1024)
        print(n, "->", buf.value)
    except OSError as e:
        print(n, "FAIL", e)
"""
p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
print("  " + (p.stdout + p.stderr).strip().replace("\n", "\n  "))
p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env={**os.environ, "PATH": r"C:\Windows\System32;C:\Windows"})
print("  with PATH=System32 only: " + (p.stdout + p.stderr).strip().replace("\n", "\n  "))
