#!/bin/sh
# Runs the quick examples (each a few minutes at most on a first run, seconds once the elevation is cached) into examples/out/,
# then prints candidate counts so you can compare with the table in README.md after you change something.
#   sh examples/run_quick.sh
cd "$(dirname "$0")" || exit 1
mkdir -p out
for s in drive_up_small_box turnout_hunting turnouts_off_for_comparison strict_flatness with_exclusions backpacking_trail wilderness_only_terrain fast_10m_preview; do
  echo "== $s"
  dispersed run --settings settings/$s.toml --out out/$s --formats gpkg,kml,gpx 2>&1 | grep -E "Found|rror|No Forest" 
done
python3 - <<'PY'
import glob, sys
try:
    import pyogrio
except ImportError:
    sys.exit("run with the same Python as dispersed to print counts")
print(f"\n{'run':34}{'drive-in':>9}{'wilderness':>11}  best score")
for f in sorted(glob.glob("out/*.gpkg")):
    c = pyogrio.read_dataframe(f, layer="candidates", read_geometry=False)
    o = c[c.wild == 0]
    print(f"{f[4:-5]:34}{len(o):>9}{int((c.wild == 1).sum()):>11}  {o.score.max():.0f}" if len(o) else f"{f[4:-5]:34}{0:>9}{int((c.wild == 1).sum()):>11}")
PY
