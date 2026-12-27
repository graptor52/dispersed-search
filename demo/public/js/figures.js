// The small figure under each step. Each one shows the numbers its text talks about, and nothing else.
import { grade, score } from "./map.js";
const el = (tag, cls = "", text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
export const badge = (s) => el("span", `score s${grade(s)}`, String(Math.round(s)));
const acres = (m2) => { const a = m2 / 4046.86; return `${a < 10 ? a.toFixed(1) : Math.round(a).toLocaleString("en-US")} ac`; };
const dist = (m) => (m == null ? "none near" : m * 3.28084 < 1000 ? `${Math.round(m * 3.28084)} ft` : `${(m / 1609.344).toFixed(1)} mi`);
export const units = { acres, dist };

// 100 squares, one for each percent of the public land.
function grid(kept, label) {
  const f = el("figure", "grid"), g = el("div", "cells"); g.setAttribute("role", "img"); g.setAttribute("aria-label", label);
  // scattered, not a tidy block: the flat ground is
  const order = Array.from({ length: 100 }, (_, i) => (i * 37 + 11) % 100).slice(0, Math.round(kept));
  for (let i = 0; i < 100; i++) g.append(el("i", order.includes(i) ? "on" : ""));
  f.append(g, el("figcaption", "", label)); return f;
}
function bars(rows, caption, unit = "%") {
  const f = el("figure", "bars"); f.append(el("figcaption", "", caption));
  const max = Math.max(...rows.map((r) => r[1]));
  for (const [name, v, cls] of rows) {
    const r = el("div", "bar"), t = el("span", "track"), b = el("i", cls || ""); b.style.width = `${Math.max(1, (100 * v) / max)}%`;
    t.append(b); r.append(el("span", "", name), t, el("b", "", `${v}${unit}`)); f.append(r);
  }
  return f;
}
function mixer(ctx, after) {
  const l = el("label", "mix"), i = el("input"), s = el("span", "ends"), a = el("span"), b = el("span");
  Object.assign(i, { type: "range", min: 0, max: 100, step: 5, value: Math.round(ctx.state.w * 100) });
  const text = () => { a.textContent = `Accessibility ${100 - i.value}%`; b.textContent = `Flatness ${i.value}%`; i.setAttribute("aria-valuetext", `${a.textContent}, ${b.textContent}`); };
  i.oninput = () => { ctx.state.w = i.value / 100; text(); after(); };
  text(); s.append(a, b); l.append(el("span", "", "What counts more?"), i, s); return l;
}
// The steepest ground that counts as flat. Each stop is a separate run of the tool over the county.
function limiter(ctx) {
  const l = el("label", "mix"), i = el("input"), t = el("span"), s = el("span", "ends"); s.append(el("span", "", "Flatter"), el("span", "", "Steeper"));
  Object.assign(i, { type: "range", min: 4, max: 12, step: 2, value: ctx.state.limit });
  const text = () => { t.textContent = `Steepest slope allowed: ${i.value}%`; i.setAttribute("aria-valuetext", `${i.value} percent`); };
  i.oninput = text; i.onchange = () => ctx.limit(+i.value); text(); l.append(t, i, s, el("small", "", "Right beside a road or trail, up to 12% always counts, because real campsites there are often sloped.")); return l;
}
// The best five right now, with how far each moved from the default ranking.
function top(ctx) {
  const o = el("ol", "top"), base = new Map(rank(ctx.sites, 0.55).map((p, i) => [p.id, i + 1]));
  o.setAttribute("aria-label", "Best five sites in the county");
  const draw = () => {
    o.replaceChildren(...rank(ctx.sites, ctx.state.w).slice(0, 5).map((p) => {
      const li = el("li"), b = el("button"); b.type = "button"; const was = base.get(p.id);
      b.append(badge(score(p, ctx.state.w)), el("span", "", `${acres(p.area)}, ${p.slope}% slope, ${dist(p.r)} to a road`), el("small", "", ctx.state.w === 0.55 ? "" : `was ${was.toLocaleString("en-US")}`));
      b.onclick = () => ctx.open(p, true); li.append(b); return li;
    }));
  };
  draw(); return { o, draw };
}
export const rank = (sites, w) => sites.map((p) => [score(p, w), p]).sort((x, y) => y[0] - x[0] || x[1].id - y[1].id).map((x) => x[1]);

const NS = "http://www.w3.org/2000/svg";
const S = (tag, at, text) => { const e = document.createElementNS(NS, tag); for (const k in at) e.setAttribute(k, at[k]); if (text !== undefined) e.textContent = text; return e; };
// How many of the default top 100 survive at every possible weight.
function line(stats) {
  const f = el("figure", "line"), W = 340, H = 150, x = (v) => 30 + v * 300, y = (n) => 122 - n * 1.08;
  const svg = S("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": `Sites that stay in the top 100: ${stats.overlap.map(([w, n]) => `${Math.round(w * 100)}% flatness, ${n}`).join("; ")}` });
  for (const n of [0, 50, 100]) svg.append(S("line", { x1: 30, x2: 330, y1: y(n), y2: y(n), class: "rule" }), S("text", { x: 24, y: y(n) + 4, "text-anchor": "end" }, n));
  for (const v of [0, 0.5, 1]) svg.append(S("text", { x: x(v), y: 140, "text-anchor": v ? (v === 1 ? "end" : "middle") : "start" }, `${v * 100}%${v === 0.5 ? " flatness" : ""}`));
  svg.append(S("path", { d: stats.overlap.map(([w, n], i) => `${i ? "L" : "M"}${x(w)} ${y(n)}`).join(""), class: "path" }));
  const mark = S("circle", { r: 5, class: "dot" }), cur = S("line", { y1: y(100), y2: y(0), class: "cur" }), say = el("p", "say");
  const at = (i) => { const [w, n] = stats.overlap[i]; mark.setAttribute("cx", x(w)); mark.setAttribute("cy", y(n)); cur.setAttribute("x1", x(w)); cur.setAttribute("x2", x(w));
    say.textContent = w === 0.55 ? "55% flatness, my default" : `${Math.round(w * 100)}% flatness: ${n} of 100 stay`; k = i; };
  let k = stats.overlap.findIndex(([w]) => w === 0.55); svg.append(cur, mark); at(k);
  svg.onpointermove = (e) => { const r = svg.getBoundingClientRect(), v = (((e.clientX - r.left) / r.width) * W - 30) / 300; at(Math.max(0, Math.min(20, Math.round(v * 20)))); };
  svg.onkeydown = (e) => { const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (d) { e.preventDefault(); e.stopPropagation(); at(Math.max(0, Math.min(20, k + d))); } };
  f.append(el("figcaption", "", "Sites that stay in my top 100 when the weight changes"), svg, say); return f;
}
function misses(stats) {
  const f = el("figure", "miss"); f.append(el("figcaption", "", "Mapped campgrounds"));
  const k = el("div", "key"); k.append(el("i", "hit"), el("span", "", `Found (${stats.camps_hit})`), el("i", "no"), el("span", "", `Missed (${stats.camps - stats.camps_hit})`)); f.append(k); return f;
}
function explore(ctx) {
  const d = el("div", "explore"), t = top(ctx), n = el("p", "count"); n.setAttribute("aria-live", "polite");
  const count = () => { const k = ctx.sites.filter((p) => score(p, ctx.state.w) >= ctx.state.min && (ctx.state.wild || !p.w)).length; n.textContent = `${k.toLocaleString("en-US")} of ${ctx.sites.length.toLocaleString("en-US")} sites shown`; };
  const go = () => { ctx.repaint(); t.draw(); count(); };
  const min = el("label", "mix"), mi = el("input"), mv = el("span", "", ""); Object.assign(mi, { type: "range", min: 0, max: 90, step: 5, value: ctx.state.min });
  const mt = () => (mv.textContent = `Lowest score to show: ${mi.value}`); mt(); mi.oninput = () => { ctx.state.min = +mi.value; mt(); go(); }; min.append(mv, mi);
  const check = (text, key, fn = go) => { const l = el("label", "check"), c = el("input"); c.type = "checkbox"; c.checked = ctx.state[key]; c.onchange = () => { ctx.state[key] = c.checked; fn(); }; l.append(c, el("span", "", text)); return l; };
  const checks = el("div", "checks"); checks.append(check("Wilderness", "wild"), check("Roads and trails", "roads"), check("Satellite", "sat", ctx.base));
  const h = el("h3", "", "Best five"); count(); d.append(limiter(ctx), mixer(ctx, go), min, n, checks, h, t.o); return d;
}
export function figure(name, stats, ctx) {
  if (name === "all") return grid(100, "Each square is 1% of the county's Forest Service and BLM land");
  if (name === "flat") { const f = el("div"); f.append(limiter(ctx), grid(stats.flat_pct, `${stats.flat_pct} of every 100 acres are left`)); return f; }
  if (name === "left") return bars([["Public land", stats.land_mi2], ["Flat enough", stats.flat_mi2], ["Outside the monument", stats.left_mi2]], "Square miles", "");
  if (name === "reach") { const f = el("div"); f.append(bars(stats.by_road.map(([k, v], i) => [k, v, i ? "far" : ""]), "Remaining flat ground, by distance to a road"), bars([["Of the public land", stats.wild_land_pct], ["Of the flat ground", stats.wild_flat_pct]], "Wilderness share")); return f; }
  if (name === "weigh") { const f = el("div"), t = top(ctx); f.append(mixer(ctx, () => { ctx.repaint(); t.draw(); }), el("h3", "", "Best five outside the monument"), t.o); return f; }
  if (name === "test") return line(stats);
  if (name === "miss") return misses(stats);
  return explore(ctx);
}
