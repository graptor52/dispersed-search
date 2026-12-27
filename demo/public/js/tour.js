// The walkthrough: its words, camera and map state. Numbers in {braces} come from snapshot/stats.json, which
// tools/freeze_demo.py measures from the run, so the text can never disagree with the data.
//   view: which colors the map uses (land = all public land, flat = flat ground, rules = flat ground in and out of the monument, reach = near or far from a road, score)
export const COUNTY = "county", CLOSE = [-120.336, 35.417];

export const STEPS = [
  { title: "How much public land could you actually camp on?", view: "land", camera: COUNTY, fig: "all",
    body: "San Luis Obispo County has {land_mi2} square miles of Forest Service and BLM land. Camping outside a campground, called dispersed camping, is generally allowed on it. On a map, all of it looks open to you. I built this tool to find out how much really is." },
  { title: "About {flat_pct}% of it is flat enough", view: "flat", camera: COUNTY, fig: "flat",
    body: "I used a laser survey of the ground, with a height reading every meter, and kept the places that slope {limit}% or less, have room for a tent, and aren't on a road or built on. That leaves {flat_mi2} square miles, most of it on one wide valley floor in the east of the county." },
  { title: "Flat isn't the same as allowed", view: "rules", camera: COUNTY, fig: "left",
    body: "{nm_pct}% of that flat ground is in Carrizo Plain National Monument. National data lists the monument as open to the public, but BLM allows dispersed car camping only in parts of its foothills, not on the valley floor. Local rules like this aren't in any of the data I used, so a person still has to check. Setting the monument aside leaves {left_mi2} square miles, {left_pct}% of where this started.",
    link: ["Read BLM's rules for the monument", "https://www.blm.gov/visit/carrizo-plain-national-monument"] },
  { title: "Who can reach what's left?", view: "reach", camera: { center: [-120.38, 35.28], zoom: 9.7 }, fig: "reach",
    body: "{near_pct}% of it is within 300 feet of a road or track. Wilderness, where you have to walk in, is {wild_land_pct}% of the remaining public land and {wild_flat_pct}% of the flat ground." },
  { title: "What makes one site better than another?", view: "score", camera: { center: CLOSE, zoom: 13.6 }, fig: "weigh",
    body: "Every site gets two grades: how flat it is and how easy it is to reach. How much each should count is a judgment, not a fact, so the tool leaves it to you. Drag the slider and watch the ranking change." },
  { title: "How much does that judgment matter?", view: "score", camera: { center: CLOSE, zoom: 12.2 }, fig: "test",
    body: "Most of the best sites hold up, but not all. I count flatness for 55%. At 30%, {top_30} of the top 100 sites stay the same, and at 80%, {top_80} do. The slope limit decides how much land is on the list at all: a limit of 6% instead of 8% removes {slope6_loss}% of the ground outside the monument, and 10% adds {slope10_gain}%." },
  { title: "What does it miss?", view: "flat", camera: COUNTY, fig: "miss", camps: true,
    body: "I checked it against {camps} campgrounds already mapped on this land. It found flat ground within 150 feet of {camps_hit} of them. For random spots on the same land, that happens {random_pct}% of the time.",
    note: "The tool also can't see closures, fire restrictions, locked gates or thick brush. A high score means a place is worth checking, not that you're allowed to camp there." },
  { title: "Explore the county", view: "score", camera: { center: [-120.38, 35.28], zoom: 9.7 }, fig: "explore",
    body: "Zoom in and choose any site to see its details." },
];
export const fill = (text, stats) => text.replace(/\{(\w+)\}/g, (_, k) => { if (!(k in stats)) throw new Error("no number for " + k); return stats[k].toLocaleString("en-US"); });
