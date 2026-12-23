// Draws src/madplan/web/icons/goods.webp: every icon for goods in one picture.
// Run again when an icon is added, and put its name last in GOODS_ICONS in web/icons.js:
//   npm pack @iconify-json/fluent-emoji-flat@1.2.6, unpack it, then:
//   node scripts/make_goods.js <folder>/icons.json
// Needs Playwright with Chromium. A name is either one of our own drawings below or an icon in
// Microsoft's Fluent Emoji (MIT, see web/icons/LICENSES.txt).
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

const web = path.join(__dirname, "../src/madplan/web");
const list = fs.readFileSync(path.join(web, "icons.js"), "utf8");
const names = list.match(/const GOODS_ICONS = `([^`]+)`/)[1].trim().split(/\s+/);
const cols = Number(list.match(/const GOODS_COLUMNS = (\d+)/)[1]);
const fluent = JSON.parse(fs.readFileSync(process.argv[2], "utf8")).icons;
const SIZE = 96; // sharp at 32 x 32 on a phone

const p = (fill, d) => `<path fill="${fill}" d="${d}"/>`;
const r = (fill, x, y, w, h, rx = 0) => `<rect fill="${fill}" x="${x}" y="${y}" width="${w}" height="${h}" rx="${rx}"/>`;
const c = (fill, x, y, radius) => `<circle fill="${fill}" cx="${x}" cy="${y}" r="${radius}"/>`;
const e = (fill, x, y, rx, ry, turn = 0) => `<ellipse fill="${fill}" cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" transform="rotate(${turn} ${x} ${y})"/>`;
const line = (stroke, d, width = 2) => `<path fill="none" stroke="${stroke}" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round" d="${d}"/>`;

// Shapes that several goods share.
const bottle = (body, cap, label, mark) => r(cap, 13, 2, 6, 5, 1) + p(body, "M13 6h6v4c0 2 4 3 4 7v10a3 3 0 0 1-3 3h-8a3 3 0 0 1-3-3V17c0-4 4-5 4-7z") + r(label, 9, 18, 14, 7) + c(mark, 16, 21.5, 2.2);
const wine = (body, light) => {
  const glass = fluent["wine-glass"].body, drawn = glass.replace("#bb1d80", body).replace("#ff6dc6", light);
  if (drawn.includes("#bb1d80") || drawn.includes("#ff6dc6") || drawn === glass) throw new Error("The wine glass is drawn in another way now");
  return drawn;
};
const squeeze = (body, cap, label) => p(cap, "M14 2h4l1 6h-6z") + p(body, "M11 8h10l2 5v14a3 3 0 0 1-3 3h-8a3 3 0 0 1-3-3V13z") + r(label, 9, 16, 14, 8);
const paperBag = (body, fold, label, mark) => p(body, "M7 8h18v19a3 3 0 0 1-3 3H10a3 3 0 0 1-3-3z") + p(fold, "M9 3h14l2 5H7z") + r(label, 10, 13, 12, 11, 2) + mark;
const box = (body, side, mark) => r(body, 6, 3, 20, 27, 2) + p(side, "M6 5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v3H6z") + mark;
const tub = (body, lid, mark) => p(body, "M6 11h20l-2 16a3 3 0 0 1-3 3H11a3 3 0 0 1-3-3z") + r(lid, 4, 7, 24, 5, 2) + mark;
const tube = (body, cap, band) => `<g transform="rotate(-35 16 16)">${p(body, "M3 9h3l17 3v8L6 23H3z")}${r("#D3D3D3", 1.5, 8.5, 2.5, 15, 1)}${r(cap, 23, 12.5, 6, 7, 1.5)}${p(band, "M9 9.6l5 .9v11l-5 .9z")}</g>`;
const jarOf = (inside, lid) => r(lid, 8, 3, 16, 6, 2) + r("#E1F1FB", 6, 8, 20, 22, 4) + r(inside, 8, 13, 16, 15, 3) + r("#FFFFFF", 9, 16, 14, 7, 1);

const DRAWN = {
  toothpaste: tube("#F4F4F4", "#0074BA", "#00A6ED"),
  paste: tube("#F92F60", "#FFFFFF", "#FFB02E"),
  shampoo: r("#636363", 14, 4, 4, 6) + p("#636363", "M8 3h10a2 2 0 0 1 2 2v1H11a3 3 0 0 0-3 1z") + r("#8D65C5", 7, 9, 18, 21, 4) + r("#E6D7F5", 10, 15, 12, 9, 2),
  deodorant: p("#F4F4F4", "M10 11V7a6 5 0 0 1 12 0v4z") + r("#00A6ED", 8, 10, 16, 20, 3) + r("#CAE9FB", 11, 16, 10, 8, 2),
  hairspray: r("#9B9B9B", 13, 2, 6, 5, 1) + r("#F92F60", 10, 7, 12, 23, 3) + r("#FFD3DE", 10, 14, 12, 8),
  detergent: p("#0074BA", "M9 3h7v5H9z") + p("#00A6ED", "M8 7h9l7 5a5 5 0 0 1 2 4v11a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3V11a4 4 0 0 1 3-4z") + p("#F4F4F4", "M18.5 12.5l4 3v5h-4z") + r("#FFFFFF", 8, 17, 9, 8, 2) + c("#FFB02E", 12.5, 21, 2.3),
  dishtabs: r("#00A6ED", 3, 8, 26, 17, 4) + p("#F4F4F4", "M3 17h26v4a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4z") + c("#F8312F", 16, 16.5, 4.5),
  dishsoap: squeeze("#86D72F", "#F4F4F4", "#FFFFFF") + p("#00A6ED", "M16 17c1.5 2 2.5 2.8 2.5 4a2.5 2.5 0 0 1-5 0c0-1.2 1-2 2.5-4z"),
  cleaner: p("#F8312F", "M9 3h12v4l3 3h-4l-2-2v4h-5V8H9z") + p("#FFB02E", "M12 12h7l4 6v9a3 3 0 0 1-3 3h-9a3 3 0 0 1-3-3v-9z") + r("#FFFFFF", 10, 19, 11, 7, 2),
  sugar: paperBag("#F4F4F4", "#D3D3D3", "#FF8687", r("#FFFFFF", 12.5, 17, 4, 4, 0.6) + r("#FFFFFF", 16, 15, 4, 4, 0.6)),
  flour: paperBag("#F3D8B6", "#D9B48A", "#FFFFFF", p("#8C5543", "M12 18h8a4 4 0 0 1-8 0z") + line("#8C5543", "M19.5 18l2-2", 1.5)),
  coffeebag: paperBag("#6D4534", "#4B2F24", "#D3883E", e("#4B2F24", 16, 18.5, 3, 4.3, 30) + line("#D3883E", "M17.5 15.5c-2 2-.800 4-3 6", 1)),
  cereal: box("#FFB02E", "#FF822D", p("#FFFFFF", "M10 18h12a6 6 0 0 1-12 0z") + c("#D3883E", 13, 17, 1.6) + c("#D3883E", 16, 16, 1.6) + c("#D3883E", 19, 17, 1.6)),
  oil: bottle("#FCD53F", "#44911B", "#FFF7D6", "#86A93B"),
  vinegar: bottle("#8C5543", "#321B41", "#F4F4F4", "#8C5543"),
  soda: bottle("#6D4534", "#F8312F", "#F8312F", "#FFFFFF"),
  fizz: bottle("#FF822D", "#44911B", "#FFFFFF", "#FF822D"),
  water: bottle("#A6DCF7", "#0074BA", "#0074BA", "#FFFFFF"),
  // Fluent's glass, with the wine in another colour. Theirs is pink: here that would be a rosé.
  "red-wine": wine("#8E1230", "#C8375A"),
  "white-wine": wine("#EFD35F", "#FFF1A8"),
  "rose-wine": wine("#FF9A8F", "#FFD0C8"),
  // Wine we do not know the colour of: a bottle, so nothing is seen in it.
  wine: r("#A56953", 13, 1, 6, 5, 1) + p("#4F6B57", "M13 5h6v6c0 3 4 3 4 8v9a3 3 0 0 1-3 3h-8a3 3 0 0 1-3-3v-9c0-5 4-5 4-8z") + r("#FFF3D6", 9, 19, 14, 7) + line("#A88B5A", "M12 21.500h8M13.500 23.800h5", 1.2),
  cider: bottle("#86A93B", "#FCD53F", "#FFF3D6", "#FFF3D6") + p("#F8312F", "M16 20c3.500-1.500 4 1 3 3-1 2-2 1.700-3 1.500-1 .2-2 .5-3-1.500-1-2-.5-4.500 3-3z") + line("#44911B", "M16 20c0-1 .5-1.500 1.500-1.700", 1),
  energy: r("#9B9B9B", 10, 2, 12, 28, 3) + r("#2B2F77", 8, 5, 16, 22, 2) + p("#FCD53F", "M18 7l-7 10h4l-2 8 8-11h-4.500z"),
  juice: bottle("#FFB02E", "#F4F4F4", "#FFFFFF", "#86D72F"),
  syrup: bottle("#CA0B4A", "#F4F4F4", "#FFFFFF", "#CA0B4A"),
  ketchup: squeeze("#F8312F", "#F4F4F4", "#FFFFFF") + e("#F8312F", 16, 20.3, 3, 2.7) + p("#44911B", "M14.5 17.6h3l-1.5 1.5z"),
  mustard: squeeze("#FCD53F", "#F8312F", "#FFFFFF") + c("#D3883E", 16, 20, 2.2),
  mayo: squeeze("#FFF3D6", "#0074BA", "#00A6ED") + e("#FFFFFF", 16, 20, 3.5, 2.5),
  kitchenroll: r("#A56953", 13, 1.5, 6, 4, 1) + r("#F4F4F4", 6, 4, 20, 25, 3) + e("#D3D3D3", 16, 5.5, 10, 2.5) + e("#A56953", 16, 5.5, 3, 1) + line("#A6DCF7", "M7 13h18M7 21h18", 1.5) + line("#D3D3D3", "M20 9v19", 1),
  foil: `<g transform="rotate(-20 16 16)">${r("#9B9B9B", 3, 11, 26, 10, 5)}${r("#D3D3D3", 3, 11, 24, 5, 2.5)}${p("#E6E6E6", "M6 18h20v9l-3-2-3 2-4-2-3 2-4-2-3 2z")}${c("#636363", 28, 16, 2)}</g>`,
  bakingpaper: `<g transform="rotate(-20 16 16)">${r("#D9B48A", 3, 9, 26, 10, 5)}${p("#F3D8B6", "M6 16h20v11H6z")}${c("#8C5543", 28, 14, 2)}</g>`,
  binbag: p("#4A4A4A", "M12 9h8c6 5 8 10 7 16-.500 3-2.5 5-5 5H10c-2.5 0-4.5-2-5-5-1-6 1-11 7-16z") + p("#636363", "M10 3l6 3 6-3-2 7h-8z") + r("#F8312F", 11.5, 8.5, 9, 2.5, 1.2) + line("#7A7A7A", "M10 17c-1.5 3-1.5 6-1 8", 1.5),
  freezerbag: r("#CAE9FB", 5, 4, 22, 26, 3) + r("#0074BA", 5, 4, 22, 5, 2) + r("#FFFFFF", 9, 13, 14, 5, 1) + c("#F92F60", 12, 24, 2.5) + c("#F92F60", 18, 25, 2.5) + c("#CA0B4A", 21.5, 22, 2),
  diaper: p("#F4F4F4", "M3 8h26v6c-6 1-8 5-9 11h-8C11 19 9 15 3 14z") + r("#A6DCF7", 3, 8, 26, 3) + r("#FFB02E", 4, 11, 4, 3, 1) + r("#FFB02E", 24, 11, 4, 3, 1) + c("#00A6ED", 16, 17, 2),
  wipes: r("#00A6ED", 3, 13, 26, 14, 3) + r("#CAE9FB", 8, 11, 16, 6, 3) + p("#FFFFFF", "M12 14c0-5 3-4 4-8 2 3 5 3 4 8z"),
  pads: r("#FFD3DE", 9, 2, 14, 28, 7) + r("#FFFFFF", 12, 5, 8, 22, 4) + r("#FF8687", 6, 12, 4, 8, 2) + r("#FF8687", 22, 12, 4, 8, 2),
  cotton: line("#00A6ED", "M8 24L24 8M8 8l16 16", 2) + [[7, 25], [25, 7], [7, 7], [25, 25]].map(([x, y]) => c("#E6E6E6", x, y, 3.5)).join(""),
  napkins: p("#F92F60", "M4 6h20v20H4z") + p("#FF8687", "M8 9h20v20H8z") + p("#FFD3DE", "M28 9v20H8z"),
  yoghurt: tub("#FFFFFF", "#00A6ED", p("#CAE9FB", "M6.3 14h19.4l-1 8H7.3z") + c("#F92F60", 14, 18, 2.5) + c("#F92F60", 18.5, 18.5, 2)),
  softcheese: tub("#FFF3D6", "#44911B", r("#86D72F", 10, 16, 12, 6, 3)),
  margarine: tub("#FCD53F", "#F8312F", r("#FFFFFF", 10, 16, 12, 6, 3)),
  carton: p("#D3D3D3", "M10 3h12v4H10z") + p("#00A6ED", "M10 7h12l4 6H6z") + r("#F4F4F4", 6, 13, 20, 17, 2) + p("#CAE9FB", "M6 22c5-4 8 3 12 0s5-2 8-1v7a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2z"),
  plantmilk: p("#D9B48A", "M10 3h12v4H10z") + p("#44911B", "M10 7h12l4 6H6z") + r("#FFF3D6", 6, 13, 20, 17, 2) + p("#86D72F", "M11 26c0-6 4-9 10-9 0 6-4 9-10 9z"),
  spice: r("#F8312F", 10, 2, 12, 8, 2) + r("#E1F1FB", 8, 9, 16, 21, 3) + r("#FF822D", 10, 13, 12, 15, 2) + r("#FFFFFF", 10, 17, 12, 6),
  jam: jarOf("#CA0B4A", "#F92F60"),
  spread: jarOf("#A56953", "#FFB02E"),
  pickles: jarOf("#86A93B", "#44911B"),
  sauce: jarOf("#F8312F", "#44911B"),
  curry: jarOf("#FFB02E", "#8C5543"),
  stock: `<g transform="rotate(-12 16 16)">${r("#FFB02E", 6, 8, 20, 18, 2)}${p("#FCD53F", "M6 10a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v3H6z")}${r("#F8312F", 10, 16, 12, 6, 1)}</g>`,
  chips: p("#F8312F", "M7 3h18l-1 4 1.5 9L24 26l1 4H7l1-4-1.5-10L8 7z") + p("#FCD53F", "M8 6h16v2H8zM8 25h16v2H8z") + e("#FFB02E", 14, 16, 5, 3.5, -20) + e("#FCD53F", 18, 18.5, 5, 3.5, 15),
  sausage: `<g transform="rotate(-35 16 16)">${r("#A5402D", 2, 8, 28, 7, 3.5)}${r("#D6573D", 2, 17, 28, 7, 3.5)}${line("#FF9A7A", "M7 19.5h4M14 19.5h4M21 19.5h4", 1.5)}${line("#D6573D", "M7 10.5h4M14 10.5h4M21 10.5h4", 1.5)}</g>`,
  mince: r("#4A4A4A", 3, 11, 26, 16, 3) + [[8, 14], [13, 12], [18, 13], [24, 14], [10, 19], [16, 18], [22, 19], [8, 23], [14, 23.5], [20, 23.5], [25, 22]].map(([x, y], i) => e(i % 2 ? "#E4573D" : "#C43B34", x, y, 4, 2.6, i * 25)).join(""),
  salami: c("#A5402D", 13, 14, 10.5) + c("#E4573D", 13, 14, 9) + c("#A5402D", 20, 20, 9.5) + c("#E4573D", 20, 20, 8) + [[17, 17], [22, 16.5], [19, 22], [24, 21], [15.5, 21.5], [8, 10], [12, 8], [8, 16]].map(([x, y]) => c("#FFD3C4", x, y, 1.3)).join(""),
  hamslice: p("#FF8687", "M16 4c8 0 12 5 12 12s-5 12-12 12S4 23 4 16 8 4 16 4z") + p("#FFD3DE", "M16 7c6 0 9 4 9 9s-4 9-9 9-9-4-9-9 3-9 9-9z") + line("#FF8687", "M12 12c3 2 6-1 8 2M11 18c3 2 6-1 9 2", 1.5),
  pate: p("#D3D3D3", "M4 14h24l-3 13H7z") + p("#A56953", "M5 14c1-6 21-6 22 0z") + r("#E6E6E6", 3, 13, 26, 3, 1.5) + line("#D9B48A", "M11 11.5h3M18 11h3", 1.2),
  salmon: p("#FF822D", "M4 20C6 10 16 5 27 6c2 6-1 14-8 18-6 3-12 2-15-4z") + line("#FFC59A", "M9 21c1-5 4-9 9-11M14 23c1-5 4-10 9-13M20 21c0-4 2-7 5-9", 1.8) + p("#9B9B9B", "M4 20c3 6 9 7 15 4l1 2c-7 4-14 2-16-6z"),
  tofu: p("#F4F4F4", "M4 12l12-5 12 5-12 5z") + p("#E6DCC8", "M4 12v9l12 5v-9z") + p("#FFF3D6", "M28 12v9l-12 5v-9z"),
  beetroot: p("#44911B", "M15 13C9 11 8 6 9 2c4 1 6 5 7 9 1-5 4-8 8-9 0 5-2 9-7 11z") + p("#8B1A4F", "M16 11c7 0 10 4 9 9-1 4-6 6-8 6l-1 5-1-5c-2 0-7-2-8-6-1-5 2-9 9-9z") + line("#CA0B4A", "M10 17c0 2 1 4 3 5", 1.5),
  cabbage: c("#44911B", 16, 17, 13) + c("#86D72F", 16, 16, 11) + p("#B4E56F", "M16 8c5 1 7 5 6 9s-4 6-7 6-7-3-7-7 3-8 8-8z") + line("#F4FFE0", "M16 27V13M16 20l6-5M16 18l-5-4", 1.3),
  redcabbage: c("#5B2A86", 16, 17, 13) + c("#8D65C5", 16, 16, 11) + p("#B99AE0", "M16 8c5 1 7 5 6 9s-4 6-7 6-7-3-7-7 3-8 8-8z") + line("#F4ECFF", "M16 27V13M16 20l6-5M16 18l-5-4", 1.3),
  cauliflower: p("#44911B", "M3 16c4 1 6 3 13 3s9-2 13-3c0 8-5 14-13 14S3 24 3 16z") + [[9, 14, 5], [16, 10, 6], [23, 14, 5], [13, 17, 5], [19, 17, 5]].map(([x, y, s]) => c("#FFF7E6", x, y, s)).join("") + c("#F3E3C2", 13, 12, 1.3) + c("#F3E3C2", 19, 14, 1.3),
  leek: `<g transform="rotate(35 16 16)">${p("#44911B", "M12 14L8 1l6 4 2-4 2 4 6-4-4 13z")}${p("#86D72F", "M12 12h8v7h-8z")}${r("#F4F4F4", 12, 18, 8, 11, 3)}${line("#D3D3D3", "M14 30v1.5M16 30v1.5M18 30v1.5", 1)}</g>`,
  celery: p("#44911B", "M9 9C6 7 6 3 10 2c1 2 3 1 4 1s4-3 6 0c4 0 5 5 2 7z") + p("#86D72F", "M9 8h4l1 20c0 2-3 2-4 0zM19 8h4l-1 20c-1 2-4 2-4 0z") + p("#B4E56F", "M13.5 7h5l-1 22c0 1.5-3 1.5-3 0z"),
  celeriac: p("#44911B", "M12 10L10 2l4 4 2-4 2 4 4-4-2 8z") + p("#E0C79B", "M16 8c8 0 12 5 11 11-1 7-6 10-11 10S6 26 5 19C4 13 8 8 16 8z") + line("#A88B5A", "M9 16h4M19 14h4M11 22h3M19 21h4M15 26h3", 1.5),
  asparagus: [[8, "#44911B"], [16, "#86D72F"], [24, "#44911B"]].map(([x, f]) => p(f, `M${x - 3} 12c0-6 2-9 3-10 1 1 3 4 3 10v16a1.5 1.5 0 0 1-1.5 1.5h-3A1.5 1.5 0 0 1 ${x - 3} 28z`) + line("#2F6612", `M${x - 1.5} 9l1.5-2 1.5 2M${x - 1} 16l1-1.5 1 1.5`, 1.2)).join("") + r("#F92F60", 3, 20, 26, 3, 1.5),
  squash: `<g transform="rotate(-40 16 16)">${r("#44911B", 2, 11, 25, 10, 5)}${line("#86D72F", "M6 14h16M6 18h14", 1.3)}${r("#86A93B", 26, 13.5, 4, 5, 1.5)}</g>`,
  pumpkin: p("#44911B", "M14 9c0-3 1-5 4-6l1 2c-2 1-2 2-2 4z") + e("#FF822D", 9.5, 19, 7, 9) + e("#FF822D", 22.5, 19, 7, 9) + e("#FFB02E", 16, 19, 6, 10),
  parsnip: `<g transform="rotate(40 16 16)">${p("#44911B", "M14 9L10 1l5 3 1-3 1 3 5-3-4 8z")}${p("#F3E3C2", "M10 11c0-3 12-3 12 0 0 7-4 14-6 20-2-6-6-13-6-20z")}${line("#D9B48A", "M12 14h3M17 18h2.5M13.5 21h2", 1.2)}</g>`,
  radish: p("#44911B", "M15 13C9 11 8 6 9 2c4 1 6 5 7 9 1-5 4-8 8-9 0 5-2 9-7 11z") + p("#F92F60", "M16 11c7 0 10 4 9 9-1 5-6 7-8 7l-1 4-1-4c-2 0-7-2-8-7-1-5 2-9 9-9z") + p("#FFD3DE", "M10 24.5h12c-2 2-4 2.500-5 2.500l-1 4-1-4c-1 0-3-.5-5-2.500z") + line("#FF8687", "M10 17c0 2 0.500 3 1.500 4.500", 1.5),
  plum: p("#44911B", "M16 8c1-4 4-6 8-5-1 4-4 6-8 5z") + p("#6A3A9C", "M16 8c7-3 12 3 11 10-1 6-5 11-11 11S6 24 5 18C4 11 9 5 16 8z") + line("#A27BD1", "M16 9c-2 5-2 10 0 17", 1.5),
  raspberry: p("#44911B", "M9 8c3-3 5-2 7-5 2 3 4 2 7 5-3 3-11 3-14 0z") + [[11, 11], [16, 10.5], [21, 11], [9, 15.5], [13.5, 15.5], [18.5, 15.5], [23, 15.5], [11, 20], [16, 20], [21, 20], [13.5, 24.5], [18.5, 24.5], [16, 28]].map(([x, y], i) => c(i % 2 ? "#F92F60" : "#CA0B4A", x, y, 3)).join(""),
  pomegranate: p("#CA0B4A", "M13 3l3 3 3-3 1 5c5 1 8 5 8 10 0 7-5 12-12 12S4 25 4 18c0-5 3-9 8-10z") + p("#FFD3DE", "M16 11c5 0 8 3 8 7s-3 8-8 8-8-4-8-8 3-7 8-7z") + [[12, 16], [16, 14.5], [20, 16], [13, 20.5], [17, 19], [20, 21], [16, 23.5]].map(([x, y]) => c("#F92F60", x, y, 1.7)).join(""),
  seeds: e("#D9B48A", 10, 11, 3, 5, -30) + e("#A56953", 21, 9, 3, 5, 35) + e("#F3D8B6", 16, 18, 3, 5, 10) + e("#D9B48A", 24, 20, 3, 5, -20) + e("#A56953", 8, 23, 3, 5, 50) + e("#D9B48A", 18, 27, 3, 4, 80),
  legumes: p("#A5402D", "M6 13h20c0-4-20-4-20 0z") + [[10, 11], [14, 10], [18, 10], [22, 11], [12, 12.5], [16, 12], [20, 12.5]].map(([x, y], i) => e(i % 2 ? "#D6573D" : "#FF822D", x, y, 2.6, 1.8, i * 20)).join("") + p("#00A6ED", "M3 13h26c0 8-5 14-13 14S3 21 3 13z") + r("#0074BA", 11, 26, 10, 3, 1),
  frozen: r("#A6DCF7", 5, 3, 22, 27, 3) + r("#0074BA", 5, 3, 22, 6, 3) + line("#FFFFFF", "M16 12v14M10 15.5l12 7M22 15.5l-12 7", 2),
  dogfood: r("#F8312F", 5, 6, 22, 24, 3) + r("#CA0B4A", 5, 3, 22, 6, 2) + c("#FFFFFF", 16, 19, 7.5) + e("#8C5543", 16, 21, 3, 2.5) + c("#8C5543", 12, 17.5, 1.5) + c("#8C5543", 14.5, 15.5, 1.5) + c("#8C5543", 17.5, 15.5, 1.5) + c("#8C5543", 20, 17.5, 1.5),
  matches: r("#00A6ED", 4, 14, 24, 15, 2) + r("#8C5543", 4, 24, 24, 5, 1) + [[9, 8], [16, 5], [23, 8]].map(([x, y]) => r("#F3D8B6", x - 1, y, 2, 12) + e("#F8312F", x, y, 2, 3)).join("") + r("#0074BA", 4, 14, 24, 3),
};

const picture = (name) => {
  const body = DRAWN[name] || fluent[name]?.body;
  if (!body) throw new Error(`No icon called ${name}`);
  return `data:image/svg+xml;base64,${Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" width="${SIZE}" height="${SIZE}" viewBox="0 0 32 32">${body}</svg>`).toString("base64")}`;
};

(async () => {
  const urls = names.map(picture);
  const unused = Object.keys(DRAWN).filter((n) => !names.includes(n));
  if (unused.length) console.warn("Not in GOODS_ICONS:", unused.join(" "));
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const sheet = await page.evaluate(async ({ urls, cols, SIZE }) => {
    const canvas = document.createElement("canvas");
    canvas.width = cols * SIZE;
    canvas.height = Math.ceil(urls.length / cols) * SIZE;
    const ctx = canvas.getContext("2d");
    for (const [i, url] of urls.entries()) {
      const img = new Image();
      img.src = url;
      await img.decode();
      // A little air, so a neighbour never shows at the edge.
      ctx.drawImage(img, (i % cols) * SIZE + 3, Math.floor(i / cols) * SIZE + 3, SIZE - 6, SIZE - 6);
    }
    return canvas.toDataURL("image/webp", 0.85);
  }, { urls, cols, SIZE });
  fs.writeFileSync(path.join(web, "icons/goods.webp"), Buffer.from(sheet.split(",")[1], "base64"));
  await browser.close();
})();
