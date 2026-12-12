const esc = (v) => String(v).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const nil = (v) => v === null || v === undefined || v === "null";
const m = (v) => (nil(v) ? "—" : `${v} m`);
const row = (k, v) => `<tr><td>${k}</td><td>${v}</td></tr>`;

// Stacked bar: share of the patch's area with near / middling / far road or trail access.
function accBar(p) {
  const near = +p.acc_near_pct, far = +p.acc_far_pct, mid = Math.max(0, 100 - near - far);
  return `<div class="accbar" role="img" aria-label="${near}% near, ${mid}% middling, ${far}% far"><i class="n" style="width:${near}%"></i><i class="m" style="width:${mid}%"></i><i class="f" style="width:${far}%"></i></div>` +
    `<small>${near}% near · ${far}% far · farthest ${m(p.max_dist_road_m)}</small>`;
}

export function popupHTML(p, lngLat) {
  const cell = p.cell_score !== undefined
    ? `<tr class="sec"><td colspan="2">This cell</td></tr>${row("Combined", p.cell_score)}${row("Terrain / access", `${p.cell_terrain} / ${p.cell_access}`)}${row("Slope", `${p.cell_slope_pct}%`)}${row("Nearest road", m(p.cell_dist_road_m))}${row("Nearest trail", m(p.cell_dist_trail_m))}` : "";
  const patch = `<tr class="sec"><td colspan="2">Whole patch</td></tr>${row("Rank", `#${p.rank}`)}${row("Typical / best cell", `${p.score} / ${p.score_best}`)}${row("Terrain score", p.terrain_score)}${p.acc_near_pct !== undefined ? row("Access falloff", accBar(p)) : ""}${row("Flat area", `${Number(p.area_m2).toLocaleString("en-US")} m²`)}${row("Mean slope", `${p.mean_slope_pct}%`)}${row("Elevation", `${p.elev_m} m`)}${row("Best road", `${m(p.dist_road_m)} (${esc(p.road_class)})`)}${row("Forest road status", esc(p.road_status))}${row("Nearest water", m(p.dist_water_m))}${row("Tree canopy", nil(p.canopy_pct) ? "—" : `${p.canopy_pct}%`)}${row("Land", esc(p.land_owner))}`;
  return `<div class="pop"><h3>Candidate</h3><table>${cell}${patch}</table>` +
    `<p class="fine">Local rules vary by road and area; water setback is your call.</p>` +
    `<a target="_blank" rel="noopener" href="https://www.google.com/maps/search/?api=1&query=${lngLat.lat},${lngLat.lng}">Open in Google Maps</a></div>`;
}

// Cell and patch tiles carry most fields; patch-level extras (access falloff, slope, best road) come from spots.geojson by id.
export function bindPopups(map, spots) {
  const byId = new Map(spots.features.map((f) => [f.properties.id, f.properties]));
  const open = (e) => { const p = e.features[0].properties;
    // Open on whichever side of the click has more room, and cap the height to that room so it never runs off the map.
    const h = map.getContainer().clientHeight, y = map.project(e.lngLat).y, below = h - y, above = y;
    const anchor = below >= above ? "top" : "bottom", room = Math.max(160, Math.min(440, Math.max(below, above) - 28));
    const pop = new maplibregl.Popup({ maxWidth: "330px", anchor, focusAfterOpen: false }).setLngLat(e.lngLat)
      .setHTML(popupHTML({ ...byId.get(p.id), ...p }, e.lngLat)).addTo(map);
    pop.getElement().style.setProperty("--pop-h", `${room - 24}px`); };
  for (const l of ["cells", "patches"]) {
    map.on("click", l, (e) => { if (l === "patches" && map.getZoom() >= 12.5) return; open(e); });
    map.on("mouseenter", l, () => (map.getCanvas().style.cursor = "pointer"));
    map.on("mouseleave", l, () => (map.getCanvas().style.cursor = ""));
  }
}
