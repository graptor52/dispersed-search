// The opening: the title alone, then the grid fills in and makes its point, then both move to their places in the
// panel while the map appears. The map loads underneath meanwhile. Any press, key or scroll skips it.
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

export async function intro() {
  const root = document.documentElement, box = document.getElementById("intro");
  if (!root.classList.contains("intro")) return box.remove();
  const p = box.querySelector("p"), title = document.getElementById("title"), real = document.querySelector("#fig .cells"), grid = box.querySelector(".cells");
  let over = false; const events = ["pointerdown", "keydown", "wheel"];
  const end = () => {
    if (over) return; over = true;
    root.classList.remove("intro"); box.remove(); events.forEach((e) => removeEventListener(e, skip, true));
    try { sessionStorage.setItem("dispersed-demo-intro", "1"); } catch {}
  };
  const skip = (e) => { if (e.type === "keydown") { if (e.metaKey || e.ctrlKey || e.altKey) return; e.stopPropagation(); } end(); };
  events.forEach((e) => addEventListener(e, skip, { capture: true, passive: true }));

  grid.append(...[...real.children].map((c) => c.cloneNode(true)));
  const squares = [...grid.querySelectorAll("i")];
  squares.forEach((s, i) => s.animate({ opacity: [0, 1] }, { duration: 260, delay: 350 + (i % 20) * 32 + Math.floor(i / 20) * 24, fill: "backwards" }));
  await wait(1400); if (over) return;
  grid.classList.add("peek"); await wait(1350); if (over) return;
  grid.classList.remove("peek"); await wait(300); if (over) return;

  // Each word goes to where the same word sits in the panel, however the title wraps there.
  const text = title.firstChild, spots = [...text.data.matchAll(/\S+/g)].map((m) => { const r = document.createRange(); r.setStart(text, m.index); r.setEnd(text, m.index + m[0].length); return [m[0], r.getBoundingClientRect()]; });
  p.replaceChildren(...spots.flatMap(([w], i) => { const s = document.createElement("span"); s.textContent = w; return i ? [" ", s] : [s]; }));
  const how = { duration: 750, easing: "cubic-bezier(.6,0,.2,1)", fill: "forwards" };
  const to = (el, b) => { const a = el.getBoundingClientRect(); return [el, `translate(${b.left - a.left}px,${b.top - a.top}px) scale(${b.width / a.width})`]; };
  const moves = [...[...p.children].map((s, i) => to(s, spots[i][1])), to(grid, real.getBoundingClientRect())];   // measure everything, then move
  // Words that end up on a lower line fade across, or they would run into the first line on the way.
  const down = (i) => i < spots.length && spots[i][1].top > spots[0][1].top + 4;
  const done = moves.map(([el, t], i) => el.animate(down(i) ? [{ opacity: 1, transform: "none" }, { opacity: 0, transform: "none", offset: 0.25 }, { opacity: 0, transform: t, offset: 0.26 }, { opacity: 0, transform: t, offset: 0.93 }, { opacity: 1, transform: t }] : { transform: ["none", t] }, how).finished);
  const bg = getComputedStyle(box).backgroundColor;
  done.push(box.animate({ backgroundColor: [bg, "transparent"] }, { ...how, easing: "ease-in" }).finished);
  await Promise.all(done).catch(() => {}); end();
}
