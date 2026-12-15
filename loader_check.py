"""Import the GRASS ctypes modules and report where sqlite3.dll came from.

Usage: python loader_check.py expect-ok|expect-error
"""
import ctypes
import os
import sys

expect = sys.argv[1]
print("python:", sys.executable)
print("PATH entries:", len(os.environ["PATH"].split(os.pathsep)))
try:
    import grass.lib.gis  # noqa: F401
    import grass.lib.proj  # noqa: F401
    import grass.lib.vector  # noqa: F401

    ok = True
except ImportError as error:
    ok = False
    print("ImportError:", error)
if ok:
    buffer = ctypes.create_unicode_buffer(1024)
    for name in ("sqlite3.dll", "gdal.dll", "libpq.dll", "libcurl.dll"):
        handle = ctypes.windll.kernel32.GetModuleHandleW(name)
        if handle:
            ctypes.windll.kernel32.GetModuleFileNameW(ctypes.c_void_p(handle), buffer, 1024)
            print(f"{name}: {buffer.value}")
        else:
            print(f"{name}: not loaded")
print("RESULT:", "imports OK" if ok else "import failed")
sys.exit(0 if ok == (expect == "expect-ok") else 1)
