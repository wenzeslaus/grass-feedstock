"""Try g.extension for several addon kinds in the current GRASS session.

Run as: grass --tmp-project XY --exec python gext_test.py [addon ...]
Prints one RESULT line per addon and the tail of the output on failure.
"""

import os
import shutil
import subprocess
import sys
import tempfile

ADDONS = sys.argv[1:] or ["v.centerline", "r.area", "r.stream.distance"]
print("TOOLS:", {t: shutil.which(t) for t in ("cmake", "make", "gcc", "cc", "cl", "git", "svn")})
print("ENV:", {k: os.environ.get(k) for k in ("CC", "CXX", "GISBASE", "CONDA_PREFIX", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH")})
base = tempfile.mkdtemp(prefix="addons-")
os.environ["GRASS_ADDON_BASE"] = base
failed = 0
for addon in ADDONS:
    p = subprocess.run(
        ["g.extension", f"extension={addon}"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        shell=(os.name == "nt"),
    )
    out = (p.stdout + p.stderr).strip().splitlines()
    installed = [f for _, _, fs in os.walk(base) for f in fs if f.split(".exe")[0].split(".py")[0].split(".bat")[0] == addon]
    runs = None
    if p.returncode == 0:
        env = dict(os.environ)
        env["PATH"] = os.pathsep.join([os.path.join(base, "bin"), os.path.join(base, "scripts"), env["PATH"]])
        r = subprocess.run([addon, "--interface-description"], capture_output=True, text=True, env=env, shell=(os.name == "nt"))
        runs = r.returncode == 0 and "<task" in r.stdout
        if not runs:
            out += ["--- run failed:"] + (r.stdout + r.stderr).strip().splitlines()[-8:]
    ok = p.returncode == 0 and runs
    failed += not ok
    print(f"RESULT {addon}: {'OK' if ok else 'FAIL'} (g.extension exit {p.returncode}, files {installed}, runs {runs})")
    if not ok:
        print("\n".join("    " + line for line in out[-25:]))
sys.exit(1 if failed else 0)
