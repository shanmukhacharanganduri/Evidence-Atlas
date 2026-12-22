// Runs before first paint: applies the saved appearance (no flash of the wrong theme) and loads the web font
// without blocking rendering. Text shows in the system font until, or unless, the font arrives.
try {
  const theme = localStorage.getItem("atlas.theme");
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
} catch { /* storage unavailable: follow the system setting */ }

const font = document.createElement("link");
font.rel = "stylesheet";
font.href = "https://fonts.googleapis.com/css2?family=Anek+Latin:wdth,wght@75..125,400..700&family=Martel:wght@400;700&display=swap";
document.head.append(font);
