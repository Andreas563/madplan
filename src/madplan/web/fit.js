// Chrome on Android can be set to "Desktop site". It then ignores the viewport line above and
// lays the page out ~980 px wide, so everything is tiny. Scale it back to the phone's width.
(() => {
  const fit = () => {
    const phone = navigator.maxTouchPoints > 0 && Math.min(screen.width, screen.height) < 600;
    const z = phone && innerWidth > screen.width * 1.2 ? innerWidth / screen.width : 1;
    document.documentElement.style.zoom = z === 1 ? "" : z;
    document.documentElement.style.setProperty("--z", z);
  };
  fit();
  addEventListener("resize", fit);
})();
