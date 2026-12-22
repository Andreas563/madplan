// Draws src/madplan/web/icons/flags.webp: every flag in the recipes tab in one picture.
// Run again when a country is added, and put its code last in FLAGS in web/places.js:
//   npm pack flag-icons@7.9.0, unpack it, then: node scripts/make_flags.js <folder>/flags/4x3
// Needs Playwright with Chromium. The flags are pictures and not emoji, as Windows has no flag emoji.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

const from = process.argv[2];
const web = path.join(__dirname, "../src/madplan/web");
const places = fs.readFileSync(path.join(web, "places.js"), "utf8");
const codes = places.match(/const FLAGS = "([A-Z ]+)"/)[1].split(" ");
const cols = Number(places.match(/const FLAG_COLUMNS = (\d+)/)[1]);
const [W, H] = [108, 81]; // sharp at 36 x 27 on a phone

const svg = (code) => fs.readFileSync(path.join(from, `${code.toLowerCase()}.svg`), "utf8");
/** Hawaii is not in flag-icons: eight stripes with the British flag in the corner. */
function hawaii() {
  const stripes = ["#fff", "#c8102e", "#012169", "#fff", "#c8102e", "#012169", "#fff", "#c8102e"];
  const british = Buffer.from(svg("GB")).toString("base64");
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 480">${stripes.map((c, i) => `<path fill="${c}" d="M0 ${i * 60}h640v60H0z"/>`).join("")}
    <image href="data:image/svg+xml;base64,${british}" width="320" height="240"/></svg>`;
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const urls = codes.map((c) => `data:image/svg+xml;base64,${Buffer.from(c === "HI" ? hawaii() : svg(c)).toString("base64")}`);
  const picture = await page.evaluate(async ({ urls, cols, W, H }) => {
    const canvas = document.createElement("canvas");
    canvas.width = cols * W;
    canvas.height = Math.ceil(urls.length / cols) * H;
    const ctx = canvas.getContext("2d");
    ctx.imageSmoothingQuality = "high";
    for (const [i, url] of urls.entries()) {
      const img = new Image();
      img.width = W * 4;
      img.height = H * 4;
      img.src = url;
      await img.decode();
      ctx.drawImage(img, (i % cols) * W, Math.floor(i / cols) * H, W, H);
    }
    return canvas.toDataURL("image/webp", 0.9);
  }, { urls, cols, W, H });
  fs.writeFileSync(path.join(web, "icons/flags.webp"), Buffer.from(picture.split(",")[1], "base64"));
  await browser.close();
})();
