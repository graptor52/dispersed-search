"""Author the QGIS styles shipped inside the GeoPackage (src/dispersed/styles/*.qml). Developer tool: needs PyQGIS.

    A=/Applications/QGIS-LTR.app/Contents
    QT_QPA_PLATFORM=offscreen PYTHONHOME=$A/Frameworks PYTHONPATH=$A/Resources/python3.11/site-packages \
        $A/MacOS/python3.12 tools/make_styles.py SAMPLE.gpkg        # a GeoPackage written by `dispersed run`

The styles are built with QGIS itself so they are valid for QGIS 3.x, then saved as QML and embedded at export time.
Colors and classes match the KML so every output looks the same.
"""
import sys
from pathlib import Path

from qgis.core import (QgsApplication, QgsFillSymbol, QgsMapLayer, QgsMarkerSymbol, QgsProperty, QgsRuleBasedRenderer, QgsSymbolLayer,
                       QgsVectorLayer)

OUT = Path(__file__).resolve().parent.parent / "src" / "dispersed" / "styles"
SWITCH = 12000   # candidates draw filled when zoomed out, outline only when zoomed in past 1:12,000 (the cells take over)
CELLS_FROM = 30000   # cells appear when zoomed in past 1:30,000
POINTS_FROM = 60000

# (label, filter, color) for ordinary candidates; wilderness is purple and ranked on terrain alone.
CLASSES = [("Excellent (75+)", '"wild" = 0 AND "score" >= 75', "26,122,58"), ("Good (60-75)", '"wild" = 0 AND "score" >= 60 AND "score" < 75', "109,179,91"),
           ("Fair (under 60)", '"wild" = 0 AND "score" < 60', "217,194,74"), ("Wilderness (on foot, terrain only)", '"wild" = 1', "122,75,176")]
# cells: seven score classes for ordinary land, three terrain classes for wilderness
CELL_CLASSES = [("Score 90+", '"wild" = 0 AND "cell_score" >= 90', "26,122,58"), ("80-90", '"wild" = 0 AND "cell_score" >= 80 AND "cell_score" < 90', "58,154,74"),
                ("70-80", '"wild" = 0 AND "cell_score" >= 70 AND "cell_score" < 80', "109,179,91"), ("60-70", '"wild" = 0 AND "cell_score" >= 60 AND "cell_score" < 70', "201,216,74"),
                ("50-60", '"wild" = 0 AND "cell_score" >= 50 AND "cell_score" < 60', "247,197,72"), ("40-50", '"wild" = 0 AND "cell_score" >= 40 AND "cell_score" < 50', "239,140,58"),
                ("Under 40", '"wild" = 0 AND "cell_score" < 40', "217,83,43"),
                ("Wilderness terrain 70+", '"wild" = 1 AND "cell_terrain" >= 70', "92,50,140"), ("Wilderness 50-70", '"wild" = 1 AND "cell_terrain" >= 50 AND "cell_terrain" < 70', "150,110,200"),
                ("Wilderness under 50", '"wild" = 1 AND "cell_terrain" < 50', "200,180,225")]
ALIASES = {
    "score": "Score (typical, 0-100)", "score_best": "Score of best cell", "terrain_score": "Terrain score", "access_score": "Access score",
    "rank": "Rank (best first)", "area_m2": "Flat area (m2)", "mean_slope_pct": "Mean slope (%)", "elev_m": "Elevation (m)",
    "dist_road_m": "Nearest road (m)", "dist_trail_m": "Nearest trail (m)", "dist_water_m": "Nearest water (m)", "road_class": "Road type",
    "road_status": "Forest Service road status", "land_owner": "Managed by", "land_designation": "Designation", "canopy_pct": "Tree canopy (%)",
    "wild": "Wilderness (1 = on foot only)", "acc_near_pct": "Share with near access (%)", "acc_far_pct": "Share with far access (%)",
    "candidate_id": "Candidate id", "cell_score": "Cell score (combined)", "cell_terrain": "Cell terrain score", "cell_access": "Cell access score",
    "cell_slope_pct": "Cell slope (%)", "cell_dist_road_m": "Cell nearest road (m)", "cell_dist_trail_m": "Cell nearest trail (m)", "cell_m2": "Cell area (m2)",
}


def _rules(layer, symbols):
    root = QgsRuleBasedRenderer.Rule(None)
    for label, filt, sym in symbols:
        root.appendChild(QgsRuleBasedRenderer.Rule(sym, 0, 0, filt, label))
    layer.setRenderer(QgsRuleBasedRenderer(root))


def candidates(layer):
    syms = []
    for label, filt, c in CLASSES:
        s = QgsFillSymbol.createSimple({"color": f"{c},166", "outline_color": f"{c},255", "outline_width": "0.5", "outline_width_unit": "MM"})
        # filled when zoomed out, outline only when zoomed in (the cell_detail layer fills the interior there)
        s.symbolLayer(0).setDataDefinedProperty(QgsSymbolLayer.PropertyFillColor, QgsProperty.fromExpression(
            f"if(@map_scale > {SWITCH}, color_rgba({c.replace(',', ', ')}, 166), color_rgba(0, 0, 0, 0))"))
        syms.append((label, filt, s))
    _rules(layer, syms)


def points(layer):
    syms = []
    for label, filt, c in CLASSES:
        syms.append((label, filt, QgsMarkerSymbol.createSimple({"name": "circle", "color": f"{c},255", "outline_color": "255,255,255,255", "size": "2.6", "outline_width": "0.4"})))
    _rules(layer, syms)
    layer.setScaleBasedVisibility(True)
    layer.setMinimumScale(POINTS_FROM)
    layer.setMaximumScale(0)


def cells(layer):
    syms = [(label, filt, QgsFillSymbol.createSimple({"color": f"{c},230", "outline_color": "255,255,255,90", "outline_width": "0.1"})) for label, filt, c in CELL_CLASSES]
    _rules(layer, syms)
    layer.setScaleBasedVisibility(True)
    layer.setMinimumScale(CELLS_FROM)
    layer.setMaximumScale(0)


def main(gpkg):
    app = QgsApplication([], False)
    app.initQgis()
    for name, fn in (("candidates", candidates), ("candidate_points", points), ("cell_detail", cells)):
        layer = QgsVectorLayer(f"{gpkg}|layername={name}", name, "ogr")
        assert layer.isValid(), name
        fn(layer)
        for i, f in enumerate(layer.fields()):
            if f.name() in ALIASES:
                layer.setFieldAlias(i, ALIASES[f.name()])
        OUT.mkdir(parents=True, exist_ok=True)
        msg, ok = layer.saveNamedStyle(str(OUT / f"{name}.qml"), categories=QgsMapLayer.AllStyleCategories)
        print(name, "ok" if ok else f"FAILED {msg}", (OUT / f"{name}.qml").stat().st_size, "bytes")
    app.exitQgis()


if __name__ == "__main__":
    main(sys.argv[1])
