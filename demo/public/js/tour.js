// The walkthrough, scripted: each step names where the camera goes, what is on, how it is colored and the basemap.
// Optional extras: `reveal` (groups that build in after the camera arrives), `popup` (short popup on a site once the
// camera arrives), `then` (a second phase: after the basemap has swapped, set these layers). Everything is user-paced.
export const MACHESNA = [[-120.3032, 35.2509], [-120.1658, 35.336]];   // Machesna Mountain Wilderness extent
export const SITE1 = [-120.22283, 35.29906];                            // 35°17'56.6"N 120°13'22.2"W, in the wilderness
export const SITE2 = [-120.33633, 35.41719];                            // 35°25'01.9"N 120°20'10.8"W, ordinary Forest Service land

export const STEPS = [
  { title: "Public land only", camera: { bounds: MACHESNA }, layers: ["land"], reveal: ["land"], mode: "combined", sat: false,
    body: "Dispersed camping is generally allowed on Forest Service and BLM land, so the tool starts there and nowhere else. This is the Machesna Mountain Wilderness and the public land around it. Private ranches inside are carved out using BLM's ownership layer.",
    note: "Ground rules vary by area; the tool finds candidates, not permission." },
  { title: "Flat ground, from lidar", camera: { center: SITE1, zoom: 15.4 }, layers: ["land", "flat", "wild"], mode: "terrain", min: 0, sat: false, focus: SITE1,
    popup: { at: SITE1, layers: ["wild-cells", "cells", "wild-patches", "patches"] },
    body: "Each square is 600 m across and shaded by how much good ground it holds. Zoom in and it resolves to 25 m cells. Ground comes from a 1 m lidar elevation model (USGS 3DEP): anywhere steeper than 8% is thrown out. The terrain score is how flat a cell is and how big its patch is. This one sits in wilderness, so it is on foot only and scored on terrain alone." },
  { title: "What it looks like", camera: { center: SITE1, zoom: 16.3 }, layers: ["land", "flat", "wild"], mode: "terrain", min: 0, sat: true, focus: SITE1,
    then: { layers: ["land"] },
    body: "The same ground on satellite, with the candidate layers off. Imagery is the quickest check on brush, rock and the real surface before you commit to a spot." },
  { title: "How easy is it to reach?", camera: { center: SITE2, zoom: 15 }, layers: ["land", "flat", "roads", "mvum", "water"], mode: "access", sat: false, focus: SITE2,
    body: "Each cell's access score falls smoothly with its distance to the nearest road or trail: about 100 beside one, 37 at 400 m. Roads and trails are from OpenStreetMap; orange lines are Forest Service motor-vehicle routes, shown for information. Blue is water: ponds are cut out of flat ground and no setback is applied (your call). Poor access lowers a score but never removes a spot." },
  { title: "One score per cell", camera: { center: SITE2, zoom: 15 }, layers: ["land", "flat", "roads", "mvum", "water"], mode: "combined", sat: false, focus: SITE2, last: true,
    body: "Terrain and access blend (55 / 45) into one score for every cell, so a big patch is not graded by one averaged number. Tap any cell for its own score, the patch's typical and best cell, and how much of the patch is near, middling or far. Now it is yours: switch to Explore to filter and recolor.",
    note: "A planning tool, not a permission slip: fire restrictions, closures, washouts and signs are out of its reach." },
];
