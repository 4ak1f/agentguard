// Light or dark. The choice is remembered in this browser; without one, the computer's setting decides.
const KEY = "agentguard-theme";

export function savedTheme() {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch { /* storage can be blocked; fall back to the system setting */ }
  return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function showTheme(theme) {
  document.documentElement.dataset.theme = theme;
}

export function keepTheme(theme) {
  showTheme(theme);
  try { localStorage.setItem(KEY, theme); } catch { /* the switch still works for this visit */ }
}
