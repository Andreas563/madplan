// Chrome on Android can be set to "Desktop site". It then ignores the viewport line above and
// lays the page out ~980 px wide, so everything is tiny. Scale it back to the phone's width.
(() => {
  const fit = () => {
    const phone = navigator.maxTouchPoints > 0 && Math.min(screen.width, screen.height) < 600;
    const z = phone && innerWidth > screen.width * 1.2 ? innerWidth / screen.width : 1;
    document.documentElement.style.zoom = z === 1 ? "" : z;
    document.documentElement.style.setProperty("--z", z);
    document.documentElement.classList.toggle("phone", phone || innerWidth <= 700);
  };
  fit();
  addEventListener("resize", fit);
})();

// Light or dark. Runs before the page is drawn so a phone in dark mode never sees a white flash.
// Until someone taps the sun/moon the app follows the phone's own setting.
(() => {
  const KEY = "madplan.theme";
  const media = matchMedia("(prefers-color-scheme: dark)");
  const saved = () => { try { return localStorage.getItem(KEY); } catch { return null; } };
  const dark = () => (saved() || (media.matches ? "dark" : "light")) === "dark";
  const apply = () => {
    const d = dark();
    const s = saved();
    if (s) document.documentElement.dataset.theme = s;
    else delete document.documentElement.dataset.theme;
    let meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = d ? "#111513" : "#f4f2ec";
    const btn = document.getElementById("theme");
    if (btn) {
      btn.textContent = d ? "☀️" : "🌙";
      btn.setAttribute("aria-label", d ? "Skift til lyst" : "Skift til mørkt");
    }
  };
  apply();
  media.addEventListener("change", apply);
  document.addEventListener("DOMContentLoaded", () => {
    apply();
    document.getElementById("theme")?.addEventListener("click", () => {
      try { localStorage.setItem(KEY, dark() ? "light" : "dark"); } catch {}
      apply();
    });
  });
})();
