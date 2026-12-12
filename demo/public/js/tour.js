// The walkthrough: data first. Each step says where the camera goes, which layers show and how to color them.
// MEADOW is a real ~10 ha flat patch cluster in the frozen SLO snapshot (ids 881, 893, 894).
const MEADOW = [-120.3537, 35.3553];

export const STEPS = [
  { title: "Where to camp, scored", camera: { center: [-120.3, 35.375], zoom: 10.7 }, layers: ["land", "flat"], mode: "combined",
    body: "This is the result: flat, reachable ground on public land in the San Luis Obispo backcountry (about 20 by 20 km of Los Padres National Forest and BLM), shaded by how much good ground each square holds. Click a square to zoom in. The next six steps show how it is made.",
    note: "Dispersed camping is generally allowed on Forest Service and BLM land, so the tool starts there and nowhere else." },
  { title: "Only land you can use", camera: { center: [-120.31, 35.395], zoom: 11.9 }, layers: ["land", "excl", "flat"], mode: "combined", min: 0,
    body: "Forest and BLM boundaries include private ranches. The tool intersects them with BLM's Surface Management Agency ownership layer to carve out those inholdings, then drops developed land and a strip beside highways. Grey is excluded; every colored patch sits on land you can use." },
  { title: "Flat ground, from lidar", camera: { center: MEADOW, zoom: 13.4 }, layers: ["land", "flat"], mode: "terrain", focus: MEADOW,
    body: "A 1 m elevation model (USGS 3DEP) is smoothed, and anywhere steeper than 8% is thrown out. What is left are flat patches big enough to pitch a tent, scored on flatness and size. Zoom in and they resolve into 25 m cells." },
  { title: "How easy is it to reach?", camera: { center: MEADOW, zoom: 14.7 }, layers: ["land", "roads", "flat"], mode: "access", focus: MEADOW,
    body: "Each cell is scored by exact distance to the nearest road or trail, decaying smoothly. Same patch, same flat ground, but the score falls off with distance from the road. Poor access lowers a score; it never removes a spot." },
  { title: "One score per cell", camera: { center: MEADOW, zoom: 14.7 }, layers: ["land", "roads", "flat"], mode: "combined", focus: MEADOW,
    body: "Terrain and access combine into one score for every cell, so a big patch is not graded by one averaged number. Tap any cell: the popup shows its own score, the patch's typical and best cell, and a bar for how much of the patch is near, middling or far." },
  { title: "Roads and Forest Service status", camera: { center: [-120.3, 35.372], zoom: 12.3 }, layers: ["land", "roads", "mvum", "flat"], mode: "combined",
    body: "Roads and trails come from OpenStreetMap. Where a spot sits on a Forest Service route, the popup reports its Motor Vehicle Use Map status (orange lines here). It is informational: the tool does not decide where you may drive or park." },
  { title: "What it cannot know", camera: { center: [-120.3, 35.37], zoom: 10.1 }, layers: ["flat", "land", "excl", "mvum"], mode: "combined", last: true,
    body: "Fire restrictions, closures, road washouts, brush too thick to pitch in, and signs on the ground are all out of reach. Treat every cell as a lead, then open its Google Maps link to check the imagery. Now it is yours: switch to Explore to filter and recolor.",
    note: "A planning tool, not a permission slip." },
];
