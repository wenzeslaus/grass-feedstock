#!/usr/bin/env python3

############################################################################
#
# MODULE:       conda_addons_compile.py
# AUTHOR(S):    Vaclav Petras
# PURPOSE:      Compile the addons for GRASS from a conda package
# COPYRIGHT:    (C) 2026 by Vaclav Petras and the GRASS Development Team
#
# SPDX-License-Identifier: GPL-2.0-or-later
#
#############################################################################

"""Compile all addons with CMake against GRASS from a conda package

Run in a GRASS session of the conda environment with the compiler set up:

    grass --tmp-project XY --exec python conda_addons_compile.py SRC DST

SRC is the src directory of grass-addons. DST receives what the CI job for
OSGeo4W produces, so that both are bundled and deployed the same way: one
ZIP file per addon with the tree g.extension unpacks into the addon
directory, logs.zip with one log per addon and index.log, and
build-info.txt. Only addons with a CMakeLists.txt are compiled.

The exit code is 1 when no addon is compiled or more than MAX_FAILED
(environment variable, default 50) fail. Then only the logs are left in
DST, so that the addons of a broken build are not published.
"""

import concurrent.futures
import datetime
import os
import platform
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import grass.script as gs


def run(command, log, cwd=None):
    """Run command with its output appended to the log, return True on success"""
    with open(log, "a", encoding="utf-8", errors="replace") as file:
        file.write(f"$ {' '.join(str(item) for item in command)}\n")
        file.flush()
        process = subprocess.run(
            command, cwd=cwd, stdout=file, stderr=subprocess.STDOUT, check=False
        )
    return process.returncode == 0


def compile_addon(source, work, destination, cmake_options):
    """Configure, build and install one addon, return (name, error or None)"""
    name = source.name
    log = destination / "logs" / f"{name}.log"
    build = work / name / "build"
    install = work / name / "install"
    steps = {
        "configure": [
            "cmake",
            "-G",
            "Ninja",
            "-S",
            source,
            "-B",
            build,
            f"-DCMAKE_INSTALL_PREFIX={install.as_posix()}",
            *cmake_options,
        ],
        "build": ["cmake", "--build", build],
        "install": ["cmake", "--install", build],
    }
    error = None
    for step, command in steps.items():
        if not run(command, log):
            error = step
            break
    if not error:
        files = sorted(path for path in install.rglob("*") if path.is_file())
        tools = [
            path for path in files if path.parent.name in {"bin", "scripts"}
        ]
        if not tools:
            # An addon which installs no tool would be published as an
            # empty ZIP file, which g.extension would install as a success.
            error = "install (no tool installed)"
        else:
            with zipfile.ZipFile(
                destination / f"{name}.zip", "w", zipfile.ZIP_DEFLATED
            ) as archive:
                for path in files:
                    archive.write(path, path.relative_to(install).as_posix())
    shutil.rmtree(work / name, ignore_errors=True)
    return name, error


def main():
    source = Path(sys.argv[1]).resolve()
    destination = Path(sys.argv[2]).resolve()
    max_failed = int(os.environ.get("MAX_FAILED", "50"))
    work = destination / "work"
    (destination / "logs").mkdir(parents=True)

    # The same values g.extension passes to cmake for an addon.
    prefix = Path(os.environ["CONDA_PREFIX"], "Library")
    gisbase = Path(os.environ["GISBASE"])
    python = Path(sys.executable).as_posix()
    cmake_options = [
        "-DCMAKE_BUILD_TYPE=Release",
        f"-DCMAKE_PREFIX_PATH={(prefix / 'lib' / 'cmake').as_posix()};{prefix.as_posix()}",
        f"-DCMAKE_MODULE_PATH={(gisbase / 'etc' / 'cmake').as_posix()}",
        f"-DPython3_EXECUTABLE={python}",
        "-DSOURCE_URL=https://github.com/OSGeo/grass-addons",
    ]

    addons = sorted(path.parent for path in source.glob("*/*/CMakeLists.txt"))
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
        results = list(
            pool.map(
                lambda addon: compile_addon(addon, work, destination, cmake_options),
                addons,
            )
        )
    shutil.rmtree(work, ignore_errors=True)

    failed = [name for name, error in results if error]
    with open(destination / "logs" / "index.log", "w", encoding="utf-8") as index:
        for name, error in results:
            index.write(f"{name} {'FAILED at ' + error if error else 'SUCCESS'}\n")
    built = len(results) - len(failed)
    print(f"{built} addons compiled, {len(failed)} failed to compile")
    for name, error in results:
        if error:
            print(f"  {name} (at {error})")

    shutil.make_archive(str(destination / "logs"), "zip", destination, "logs")
    if not built or len(failed) > max_failed:
        for path in destination.glob("*.zip"):
            if path.name != "logs.zip":
                path.unlink()
        if not built:
            sys.exit("No addon was compiled")
        sys.exit(
            f"{len(failed)} addons failed to compile, at most {max_failed} are accepted"
        )
    shutil.rmtree(destination / "logs")

    version = gs.version()
    # The platform is the directory g.extension asks for with GRASS from
    # conda, which is conda- and the name conda uses for the platform.
    subdir = {"AMD64": "win-64", "ARM64": "win-arm64"}[platform.machine()]
    now = datetime.datetime.now(datetime.timezone.utc)
    (destination / "build-info.txt").write_text(
        f"grass_version={version['version']}\n"
        f"grass_commit={version['revision']}\n"
        f"platform=conda-{subdir}\n"
        f"addons_commit={os.environ.get('GITHUB_SHA', '')}\n"
        f"build_date={now.strftime('%Y-%m-%dT%H:%M:%SZ')}\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
