"""Replace the build directory with the installation prefix in fontcap

The CMake build of GRASS writes the list of fonts (fontcap) with the paths of
the build directory, so the fonts which come with GRASS are not found after
the installation. conda replaces the prefix when the package is installed.
"""

import os
import sys
from pathlib import Path

# LIBRARY_PREFIX is defined only on Windows.
prefix = os.environ.get("LIBRARY_PREFIX") or os.environ["PREFIX"]
build_output = str(Path(os.environ["SRC_DIR"], "build", "output"))

files = list(Path(prefix).glob("lib/grass*/etc/fontcap"))
if not files:
    sys.exit(f"No fontcap found in {prefix}")
for file in files:
    content = file.read_bytes().decode("utf-8")
    if build_output not in content:
        sys.exit(f"{build_output} not found in {file}:\n{content}")
    file.write_bytes(content.replace(build_output, prefix).encode("utf-8"))
