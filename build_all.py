"""Build all GRASS addons with CMake against the GRASS of the active conda env.

Run inside a GRASS session, with the compiler environment active:
    grass --tmp-project XY --exec python build_all.py <addons src dir> <output dir>
Writes one ZIP file per addon (the tree g.extension unpacks into the addon
directory), logs/<addon>.log, and logs/index.log with SUCCESS or FAILED.
"""

import concurrent.futures
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

src = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2]).resolve()
jobs = int(os.environ.get("BUILD_JOBS", os.cpu_count() or 2))
prefix = Path(os.environ["CONDA_PREFIX"])
gisbase = Path(os.environ["GISBASE"])
library = prefix / "Library" if os.name == "nt" else prefix
work = out / "work"
logs = out / "logs"
logs.mkdir(parents=True, exist_ok=True)

addons = sorted(p.parent for p in src.glob("*/*/CMakeLists.txt"))
without_cmake = sorted(
    p.parent.name for p in src.glob("*/*/Makefile") if not (p.parent / "CMakeLists.txt").exists()
)


def run(cmd, cwd, log, env=None):
    with open(log, "a", encoding="utf-8", errors="replace") as f:
        f.write(f"$ {' '.join(str(c) for c in cmd)}\n")
        f.flush()
        return subprocess.run(cmd, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, env=env, check=False).returncode


def build(addon_dir):
    name = addon_dir.name
    log = logs / f"{name}.log"
    build_dir = work / name / "build"
    install_dir = work / name / "install"
    start = time.time()
    steps = {
        "configure": [
            "cmake", "-G", "Ninja", "-S", addon_dir, "-B", build_dir,
            "-DCMAKE_BUILD_TYPE=Release",
            f"-DCMAKE_PREFIX_PATH={(library / 'lib' / 'cmake').as_posix()};{library.as_posix()}",
            f"-DCMAKE_MODULE_PATH={(gisbase / 'etc' / 'cmake').as_posix()}",
            f"-DCMAKE_INSTALL_PREFIX={install_dir.as_posix()}",
            f"-DPYTHON_EXECUTABLE={Path(sys.executable).as_posix()}",
            f"-DPython3_EXECUTABLE={Path(sys.executable).as_posix()}",
            "-DSOURCE_URL=https://github.com/OSGeo/grass-addons",
        ],
        "build": ["cmake", "--build", build_dir],
        "install": ["cmake", "--install", build_dir],
    }
    failed = None
    for step, cmd in steps.items():
        if run(cmd, addon_dir, log):
            failed = step
            break
    tools = []
    runs = 0
    if not failed:
        # On Windows, a script is started by its .bat file; elsewhere, every
        # file in bin and scripts is a tool.
        tools = [
            p
            for d in ("bin", "scripts")
            for p in (install_dir / d).glob("*")
            if p.is_file() and (os.name != "nt" or p.suffix in (".exe", ".bat"))
        ]
        env = dict(os.environ, GRASS_ADDON_BASE=str(install_dir))
        env["PATH"] = os.pathsep.join([str(install_dir / "bin"), str(install_dir / "scripts"), env["PATH"]])
        for tool in tools:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"$ {tool.name} --interface-description\n")
            p = subprocess.run([str(tool), "--interface-description"], capture_output=True, text=True, errors="replace", env=env, shell=(os.name == "nt"), check=False)
            ok = p.returncode == 0 and "<task" in p.stdout
            runs += ok
            if not ok:
                with open(log, "a", encoding="utf-8") as f:
                    f.write(f"RUN FAILED ({p.returncode}):\n{(p.stdout + p.stderr)[-1500:]}\n")
        with zipfile.ZipFile(out / f"{name}.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(install_dir.rglob("*")):
                if p.is_file():
                    z.write(p, p.relative_to(install_dir).as_posix())
    shutil.rmtree(work / name, ignore_errors=True)
    return name, failed, len(tools), runs, time.time() - start


start = time.time()
results = []
with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
    for result in pool.map(build, addons):
        results.append(result)
        name, failed, n_tools, runs, seconds = result
        print(f"{name:35s} {'FAILED at ' + failed if failed else 'SUCCESS'} tools={n_tools} run_ok={runs} {seconds:.0f}s", flush=True)
shutil.rmtree(work, ignore_errors=True)

with open(logs / "index.log", "w", encoding="utf-8") as f:
    for name, failed, n_tools, runs, seconds in results:
        f.write(f"{name} {'FAILED ' + failed if failed else 'SUCCESS'} tools={n_tools} run_ok={runs} seconds={seconds:.0f}\n")
ok = [r for r in results if not r[1]]
bad = [r for r in results if r[1]]
run_bad = [r for r in ok if r[3] < r[2]]
by_step = {}
for r in bad:
    by_step.setdefault(r[1], []).append(r[0])
summary = [
    f"## Addons built with CMake against conda GRASS ({sys.platform})",
    "",
    f"- With CMakeLists.txt: {len(addons)}; without (not tried): {len(without_cmake)}",
    f"- Built and installed: {len(ok)}; failed: {len(bad)}",
    *(f"  - failed at {step}: {len(names)}: {' '.join(names)}" for step, names in by_step.items()),
    f"- Tools installed: {sum(r[2] for r in ok)}; answered --interface-description: {sum(r[3] for r in ok)}",
    f"- Addons with a tool that did not run: {len(run_bad)}: {' '.join(r[0] for r in run_bad)}",
    f"- Wall time: {(time.time() - start) / 60:.1f} min with {jobs} parallel builds; sum of addon times: {sum(r[4] for r in results) / 60:.1f} min",
    f"- Without CMakeLists.txt: {' '.join(without_cmake)}",
]
print("\n".join(summary))
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
        f.write("\n".join(summary) + "\n")
