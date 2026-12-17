"""Test GDAL Python bindings together with GRASS"""

import os

import grass.script as gs


def test_bindings_with_grass_libraries(tmp_path):
    """Check use of the bindings and the GRASS libraries in one process"""
    # Both load the GDAL library, so import them together.
    import grass.lib.vector  # noqa: F401
    from osgeo import gdal, gdal_array

    gdal.UseExceptions()
    project = tmp_path / "test"
    raster_file = tmp_path / "raster.tif"
    gs.create_project(project)
    with gs.setup.init(project, env=os.environ.copy()) as session:
        gs.run_command("g.region", rows=2, cols=3, env=session.env)
        gs.mapcalc("raster = 10 * row() + col()", env=session.env)
        gs.run_command(
            "r.out.gdal", input="raster", output=raster_file, env=session.env
        )
    array = gdal_array.LoadFile(str(raster_file))
    assert array.tolist() == [[11, 12, 13], [21, 22, 23]]
