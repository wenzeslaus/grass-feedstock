"""Run selected GRASS pytest files from the source against the installed package.

The test files and their conftest.py files come from the source tarball
(test/source_files in meta.yaml); the list is in packaging_tests.txt.
The tests create their own data, nothing is downloaded.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

grass = shutil.which("grass")
python_path = subprocess.run(
    [grass, "--config", "python_path"], capture_output=True, text=True, check=True
).stdout.strip()
os.environ["PYTHONPATH"] = os.pathsep.join(
    filter(None, [python_path, os.environ.get("PYTHONPATH")])
)
sys.path.insert(0, python_path)

import grass as grass_package  # noqa: E402

print("grass package imported from", grass_package.__file__)

tests = Path(__file__).with_name("packaging_tests.txt").read_text().split()
args = ["-p", "no:cacheprovider", "-ra", "--durations=10", *tests]
if sys.platform == "win32":
    # Known to fail with MSVC builds, as in GRASS CI (pytest_args_msvc_deselect.txt)
    args.append(
        "--deselect=python/grass/script/tests/"
        "grass_script_setup_lib_loading_test.py::test_grass_lib_usable_after_init"
    )
sys.exit(pytest.main(args))
