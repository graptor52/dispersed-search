// Theme: follows the device; the dot in the footer switches it, as on the owner's other pages. Map paint reads the CSS tokens.
const KEY = "dispersed-demo-theme";   // index.html reads it too, before the first paint
const root = document.documentElement, mq = matchMedia("(prefers-color-scheme: dark)"), system = () => (mq.matches ? "dark" : "light");

export const tok = (n) => getComputedStyle(root).getPropertyValue(n).trim();
export const isDark = () => (root.dataset.theme || system()) === "dark";

export function initTheme(onChange) {
  document.getElementById("theme").onclick = () => {
    const next = isDark() ? "light" : "dark", same = next === system();
    if (same) delete root.dataset.theme; else root.dataset.theme = next;
    try { same ? localStorage.removeItem(KEY) : localStorage.setItem(KEY, next); } catch {}
    onChange();
  };
  mq.addEventListener("change", () => { if (!root.dataset.theme) onChange(); });
}
