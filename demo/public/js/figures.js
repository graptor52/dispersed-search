// The small figure under each step. Each one shows the numbers its text talks about, and nothing else.
import { grade, score } from "./map.js";
const el = (tag, cls = "", text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
export const badge = (s) => el("span", `score s${grade(s)}`, String(Math.round(s)));
const acres = (m2) => { const a = m2 / 4046.86; return `${a < 10 ? a.toFixed(1) : Math.round(a).toLocaleString("en-US")} ac`; };
const dist = (m) => (m == null ? "none near" : m * 3.28084 < 1000 ? `${Math.round(m * 3.28084)} ft` : `${(m / 1609.344).toFixed(1)} mi`);
export const units = { acres, dist };

// 100 squares, one for each percent of the public land. Point at it (or tap it) and everything but the squares
// that make the point fades, with a short line over the top. There is no caption underneath.
function grid(kept, label, tip, solo) {
  const f = el("figure", "grid"), g = el("div", "cells"), n = Math.round(kept);
  g.setAttribute("role", "img"); g.setAttribute("aria-label", `${label}. ${tip}`); g.tabIndex = 0;
  // filled top to bottom, then left to right (the grid has 20 columns and 5 rows)
  const on = (i) => (i % 20) * 5 + Math.floor(i / 20) < n;
  for (let i = 0; i < 100; i++) g.append(el("i", [on(i) ? "on" : "", (solo ? i === 0 : on(i)) ? "keep" : ""].join(" ").trim()));
  const t = el("span", "tip", tip); t.setAttribute("aria-hidden", "true"); g.append(t);
  const peek = (v) => g.classList.toggle("peek", v);
  g.onpointerenter = (e) => e.pointerType === "mouse" && peek(true); g.onpointerleave = (e) => e.pointerType === "mouse" && peek(false);
  g.onclick = (e) => e.pointerType !== "mouse" && peek(); g.onfocus = () => g.matches(":focus-visible") && peek(true);   // keyboard only: a tap also focuses, and the click then toggles it
  g.onblur = () => peek(false);
  f.append(g); return f;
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
  Object.assign(i, { id: "limit", type: "range", min: 4, max: 12, step: 2, value: ctx.state.limit });
  const text = () => { t.textContent = `Steepest slope allowed: ${i.value}%`; i.setAttribute("aria-valuetext", `${i.value} percent`); };
  i.oninput = text; i.onchange = () => ctx.limit(+i.value); text(); l.append(t, i, s, el("small", "", "Right beside a road or trail, up to 12% always counts, because real campsites there are often sloped.")); return l;
}
// The best five right now.
function top(ctx, keep = () => true) {
  const o = el("ol", "top");
  o.setAttribute("aria-label", "Best five sites in the county");
  const draw = () => {
    o.replaceChildren(...rank(ctx.sites.filter(keep), ctx.state.w).slice(0, 5).map((p) => {
      const li = el("li"), b = el("button"); b.type = "button";
      b.append(badge(score(p, ctx.state.w)), el("span", "", `${acres(p.area)}, ${p.slope}% slope, ${dist(p.r)} to a road`));
      b.onclick = () => ctx.open(p, true); li.append(b); return li;
    }));
  };
  draw(); return { o, draw };
}
export const rank = (sites, w) => sites.map((p) => [score(p, w), p]).sort((x, y) => y[0] - x[0] || x[1].id - y[1].id).map((x) => x[1]);

function misses(stats) {
  const f = el("figure", "miss"); f.append(el("figcaption", "", "Mapped campgrounds"));
  const k = el("div", "key"); k.append(el("i", "hit"), el("span", "", `Found (${stats.camps_hit})`), el("i", "no"), el("span", "", `Missed (${stats.camps - stats.camps_hit})`)); f.append(k); return f;
}
const MILES = [0.25, 0.5, 1, 2, 3], SAY = ["1/4 mile", "1/2 mile", "1 mile", "2 miles", "3 miles"];
// The last step: the whole county, or only what is near a drive.
function explore(ctx) {
  const { state } = ctx, d = el("div", "explore"), n = el("p", "count"); n.setAttribute("aria-live", "polite");
  const modes = el("div", "modes"); modes.setAttribute("role", "group"); modes.setAttribute("aria-label", "What to search");
  for (const [text, on] of [["Explore the county", false], ["Build a route", true]]) { const b = el("button", "", text); b.type = "button"; b.setAttribute("aria-pressed", String(state.route === on)); b.onclick = () => state.route !== on && ctx.mode(on); modes.append(b); }
  const inside = (p) => ctx.toRoute(ctx.sites).get(p.id) <= state.miles * 1609.344, t = top(ctx, state.route ? inside : undefined), num = (v) => v.toLocaleString("en-US");
  const count = () => {
    n.textContent = state.route ? `${num(ctx.sites.filter(inside).length)} sites within ${SAY[MILES.indexOf(state.miles)]} of the route`
      : `${num(ctx.sites.filter((p) => score(p, state.w) >= state.min && (state.wild || !p.w)).length)} of ${num(ctx.sites.length)} sites shown`;
  };
  const go = () => { ctx.repaint(); t.draw(); count(); };
  const slide = (at, value, label, set) => { const l = el("label", "mix"), i = el("input"), v = el("span"); Object.assign(i, { type: "range", ...at, value }); const say = () => { v.textContent = label(+i.value); i.setAttribute("aria-valuetext", v.textContent); }; i.oninput = () => { set(+i.value); say(); go(); }; say(); l.append(v, i); return [l, i]; };
  d.append(modes);
  const check = (text, key) => { const l = el("label", "check"), c = el("input"); c.type = "checkbox"; c.checked = state[key]; c.onchange = () => { state[key] = c.checked; go(); }; l.append(c, el("span", "", text)); return l; };
  const checks = el("div", "checks"); if (!state.route) checks.append(check("Wilderness", "wild")); checks.append(check("Roads and trails", "roads"));
  if (state.route) {
    const [l, i] = slide({ min: 0, max: 4, step: 1 }, MILES.indexOf(state.miles), (k) => `Distance from the route: ${SAY[k]}`, (k) => { state.miles = MILES[k]; });
    i.onchange = ctx.routeView; d.append(l, limiter(ctx), mixer(ctx, go), n, checks);
  } else {
    d.append(limiter(ctx), mixer(ctx, go), slide({ min: 0, max: 90, step: 5 }, state.min, (v) => `Lowest score to show: ${v}`, (v) => { state.min = v; })[0], n, checks);
  }
  count(); d.append(el("h3", "", state.route ? "Best five along the route" : "Best five"), t.o); return d;
}
export function figure(name, stats, ctx) {
  if (name === "all") return grid(100, "All of the county's Forest Service and BLM land", "1 square = 1% of public land", true);
  if (name === "flat") { const f = el("div"); f.append(limiter(ctx), grid(stats.flat_pct, "The flat ground left, as a share of the public land", `${stats.flat_pct} of every 100 acres`)); return f; }
  if (name === "left") return bars([["Public land", stats.land_mi2], ["Flat enough", stats.flat_mi2], ["Outside the monument", stats.left_mi2]], "Square miles", "");
  if (name === "weigh") { const f = el("div"), t = top(ctx); f.append(mixer(ctx, () => { ctx.repaint(); t.draw(); }), el("h3", "", "Best five outside the monument"), t.o); return f; }
  if (name === "miss") return misses(stats);
  return explore(ctx);
}
