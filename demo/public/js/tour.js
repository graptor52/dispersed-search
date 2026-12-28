// The walkthrough: its words, camera and map state. Numbers in {braces} come from snapshot/stats.json, which
// tools/freeze_demo.py measures from the run, so the text can never disagree with the data.
//   view: which colors the map uses (land = all public land, flat = flat ground, rules = flat ground in and out of the monument, score)
export const COUNTY = "county", CLOSE = [-120.336, 35.417];

//   source: where that step's data comes from, shown under the figure
export const STEPS = [
  { title: "How much public land can you camp on?", view: "land", camera: COUNTY, fig: "all",
    body: "San Luis Obispo County has {land_mi2} square miles of Forest Service and Bureau of Land Management (BLM) land. You can generally camp there outside a campground. Most of it is too steep.",
    source: "Land: US Geological Survey and BLM" },
  { title: "{flat_pct}% is flat enough", view: "flat", camera: COUNTY, fig: "flat",
    body: "That's {flat_mi2} square miles with room for a tent and no road or building on it. A slope of {limit}% rises {limit} feet for every 100 feet you walk.",
    source: "Elevation: US Geological Survey, measured by laser from a plane, in 1-meter detail. Roads: OpenStreetMap" },
  { title: "Most of that is in one national monument", view: "rules", camera: COUNTY, fig: "left",
    body: "{nm_pct}% is in Carrizo Plain, where BLM allows car camping only in parts of the foothills. The national land data just calls it open, so local rules have to be checked by hand.",
    link: ["BLM's rules for Carrizo Plain", "https://www.blm.gov/visit/carrizo-plain-national-monument"] },
  { title: "Which sites are best?", view: "score", camera: { center: CLOSE, zoom: 13.6 }, fig: "weigh",
    body: "Each site is scored on how flat it is and how easy it is to reach. You decide which counts more.",
    source: "Roads and trails: OpenStreetMap" },
  { title: "What does it miss?", view: "flat", camera: COUNTY, fig: "miss", camps: true,
    body: "It finds flat ground within 150 feet of {camps_hit} of the {camps} campgrounds mapped here. Random spots on the same land pass {random_pct}% of the time.",
    note: "It can't see closures, fire restrictions, locked gates or thick brush. Check before you go.",
    source: "Campgrounds: OpenStreetMap" },
  { title: "Try it yourself", view: "score", camera: { center: [-120.38, 35.28], zoom: 9.7 }, fig: "explore",
    body: "Choose any site for details." },
];
// The last step's other mode: the same search, kept to a drive (tools/demo_route.py traces it).
export const ROUTE = "Only the sites near a drive. This one takes back roads from Highway 58 to Parkhill Road.";
export const fill = (text, stats) => text.replace(/\{(\w+)\}/g, (_, k) => { if (!(k in stats)) throw new Error("no number for " + k); return stats[k].toLocaleString("en-US"); });
