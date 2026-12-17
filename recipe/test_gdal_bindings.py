"""Use the GDAL Python bindings and the GRASS libraries in one process"""

import tempfile
from pathlib import Path

# Both load the GDAL library, so import them together.
import grass.lib.vector  # noqa: F401
import grass.script as gs
from osgeo import gdal, gdal_array

gdal.UseExceptions()

with tempfile.TemporaryDirectory() as directory:
    file = str(Path(directory, "raster.tif"))
    gs.run_command("g.region", rows=2, cols=3)
    gs.mapcalc("raster = 10 * row() + col()")
    gs.run_command("r.out.gdal", input="raster", output=file)
    assert gdal_array.LoadFile(file).tolist() == [[11, 12, 13], [21, 22, 23]]
