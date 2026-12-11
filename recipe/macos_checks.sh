#!/bin/bash
# TEST ONLY: informative checks, never fail the build.
echo "===== macOS checks ====="
cfg=$(find "$PREFIX/lib" -name config.h -path "*grass*" | head -1)
echo "config.h: $cfg"
grep -E "HAVE_BZLIB_H|HAVE_ZSTD_H|HAVE_LIBINTL_H|USE_NLS" "$cfg"
ls -l "$PREFIX/include/libintl.h" || echo "CHECK libintl.h: MISSING"
grass --tmp-project XY --exec sh -c '
  g.region rows=100 cols=100 &&
  GRASS_COMPRESSOR=BZIP2 r.mapcalc "bz = row() * col()" &&
  r.compress -p map=bz && r.univar -g map=bz | head -3' \
  && echo "CHECK bzip2 raster: OK" || echo "CHECK bzip2 raster: FAILED"
grass --tmp-project XY --exec sh -c '
  g.extension extension=r.area && r.area --help 2>&1 | head -3' \
  && echo "CHECK g.extension C addon (r.area): OK" || echo "CHECK g.extension C addon (r.area): FAILED"
grass --tmp-project XY --exec sh -c '
  g.extension extension=v.centerline && v.centerline --help 2>&1 | head -3' \
  && echo "CHECK g.extension Python addon (v.centerline): OK" || echo "CHECK g.extension Python addon (v.centerline): FAILED"
grass --tmp-project XY --exec python -c "import grass.lib.gis as g; g.G_gisinit(\"t\"); print(\"ctypes OK\")" \
  && echo "CHECK ctypes: OK" || echo "CHECK ctypes: FAILED"
echo "===== end macOS checks ====="
exit 0
