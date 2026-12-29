// The walkthrough: its words, camera and map state. Numbers in {braces} come from snapshot/stats.json, which
// tools/freeze_demo.py measures from the run, so the text can never disagree with the data.
//   view: which colors the map uses (land = all public land, flat = flat ground, rules = flat ground in and out of the monument, score)
export const COUNTY = "county", CLOSE = [-120.336, 35.417];

//   link: words in the body that link out, and where to
export const STEPS = [
  { title: "Where can you camp on public lands?", view: "land", camera: COUNTY, fig: "all",
    body: "San Luis Obispo County has {land_mi2} square miles of Forest Service and Bureau of Land Management (BLM) land. You can generally camp outside of developed campgrounds in these areas, but much of the land is too steep." },
  { title: "{flat_pct}% is flat enough", view: "flat", camera: COUNTY, fig: "flat",
    body: "That's about {flat_mi2} square miles of campable ground." },
  { title: "Most of that area has tighter rules", view: "rules", camera: COUNTY, fig: "left",
    body: "{nm_pct}% is in the Carrizo Plain National Monument, a special BLM designation that can have narrower camping rules.",
    link: ["Carrizo Plain National Monument", "https://www.blm.gov/visit/carrizo-plain-national-monument"] },
  { title: "Which sites are best?", view: "score", camera: { center: CLOSE, zoom: 14.6 }, fig: "weigh",
    body: "Each site is scored on how flat it is and how easy it is to reach. You can adjust the score weights to suit your trip or preference." },
  { title: "What still gets missed?", view: "flat", camera: COUNTY, fig: "miss", camps: true,
    body: "The tool finds flat ground at {camps_hit} of the {camps} campgrounds mapped here. Some of the rest are on steeper ground, and others may be misplaced on the map.",
    note: "Temporary closures, fire restrictions, locked gates, and overgrown areas can't be seen by the tool. Users should apply the discretion warranted by dispersed camping." },
  { title: "Explore the demo", view: "score", camera: { center: [-120.38, 35.28], zoom: 9.7 }, fig: "explore",
    body: "Choose any site for details. Access the full project.",
    link: ["Access the full project", "https://github.com/graptor52/dispersed-search"] },
];
// The last step's other mode: the same search, kept to a drive (tools/demo_route.py traces it).
export const ROUTE = "The tool can search within a polygon or along a route.";
export const fill = (text, stats) => text.replace(/\{(\w+)\}/g, (_, k) => { if (!(k in stats)) throw new Error("no number for " + k); return stats[k].toLocaleString("en-US"); });
