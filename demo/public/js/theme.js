// Theme: follows the device; the footer control cycles auto -> light -> dark. Map paint reads the CSS tokens.
const KEY = "dispersed-demo-theme";
const root = document.documentElement;
const mq = matchMedia("(prefers-color-scheme: dark)");
let pref = "auto";
try { pref = localStorage.getItem(KEY) || "auto"; } catch {}

export const tok = n => getComputedStyle(root).getPropertyValue(n).trim();
export const isDark = () => (pref === "auto" ? mq.matches : pref === "dark");
export const rgba = (hex, a) => {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`;
};

export function applyTheme() {
  if (pref === "auto") root.removeAttribute("data-theme"); else root.dataset.theme = pref;
  const label = { auto: "Auto", light: "Light", dark: "Dark" }[pref];
  document.getElementById("theme-l").textContent = label;
  document.getElementById("theme").setAttribute("aria-label", `Theme: ${label.toLowerCase()}. Activate to change.`);
}
export function initTheme(onChange) {
  applyTheme();
  document.getElementById("theme").onclick = () => {
    pref = { auto: "light", light: "dark", dark: "auto" }[pref];
    try { pref === "auto" ? localStorage.removeItem(KEY) : localStorage.setItem(KEY, pref); } catch {}
    applyTheme(); onChange();
  };
  mq.addEventListener("change", () => { if (pref === "auto") onChange(); });
}
