// Every product in the stores, on a page of its own under the everyday goods, and the small
// pictures of the products that are bought. Loaded before app.js, like groceries.js.
"use strict";

// Pictures -----------------------------------------------------------------------------------

const pictures = new Map(); // "store:id" -> its address, or null when it has none
const pictureKey = (store, id) => `${store}:${id}`;
const pictureImg = (src) => `<img src="${esc(src)}" alt="" loading="lazy" decoding="async">`;

/** The store's own picture of a product. Our icon stands there until it comes, and when there is none. */
function productPic(store, p, icon, size = "") {
  const key = pictureKey(store, p?.id);
  if (p?.picture) pictures.set(key, p.picture);
  const known = pictures.get(key);
  return `<span class="pic ${size}" ${p?.id && known === undefined ? `data-pic="${esc(key)}"` : ""}>${icon}${known ? pictureImg(known) : ""}</span>`;
}

let picturesAsked = false;
async function fillPictures() {
  picturesAsked = false;
  const spots = [...document.querySelectorAll("[data-pic]")];
  const missing = [...new Set(spots.map((el) => el.dataset.pic))].filter((k) => !pictures.has(k)).slice(0, 100);
  if (missing.length) {
    for (const k of missing) pictures.set(k, null); // not asked for twice
    try {
      const found = await api(`/product-pictures?keys=${encodeURIComponent(missing.join(","))}`);
      for (const [k, src] of Object.entries(found)) pictures.set(k, src);
    } catch {
      for (const k of missing) pictures.delete(k); // the icons do until the next time
      return;
    }
  }
  for (const el of document.querySelectorAll("[data-pic]")) {
    const src = pictures.get(el.dataset.pic);
    if (src === undefined) continue;
    el.removeAttribute("data-pic");
    if (src) el.insertAdjacentHTML("beforeend", pictureImg(src));
  }
}
document.addEventListener("DOMContentLoaded", () => new MutationObserver(() => {
  if (picturesAsked || state.offline || !document.querySelector("[data-pic]")) return;
  picturesAsked = true;
  setTimeout(fillPictures, 30);
}).observe(document.body, { childList: true, subtree: true }));
document.addEventListener("error", (e) => { // a picture that cannot be fetched: the icon is under it
  if (e.target.matches?.(".pic img")) e.target.remove();
}, true);

// The page -----------------------------------------------------------------------------------

const AISLES = {
  "Frugt & grønt": "Æbler", "Kød & fisk": "Hakket oksekød", "Mejeri & æg": "Mælk", "Pålæg & ost": "Skiveost",
  "Brød & kager": "Brød", "Kolonial": "Pasta", "Frost": "Vaniljeis", "Færdigretter": "Pizza", "Drikkevarer": "Sodavand",
  "Slik & snacks": "Chips", "Husholdning": "Opvaskemiddel", "Pleje": "Shampoo", "Baby": "Bleer", "Dyr": "Hundefoder",
};
const shelf = { menu: "", first: 0, q: "", section: "", offers: false, bulk: false, sure: false, products: [], more: false, next: 0, hidden: 0, updated: null, error: "", loading: false };
let shelfNo = 0;
const shelfMenu = () => MENUS.find((m) => m.key === shelf.menu);
/** The small magnifier in the cart and in each menu. ``key``: that menu's products come first. */
const searchIcon = (name, key = "") => `<button class="search-btn" data-shelf="page" data-menu="${key}" aria-label="Søg ${name}"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 21 21"/></svg></button>`;
/** Beside a folded card, not in its summary: one button inside another is not for screen readers. */
const withSearch = (card, name, key) => `<div class="searchable">${card}${state.offline ? "" : searchIcon(name, key)}</div>`;

/** Back from the search: where they came from. */
function backFromSearch() {
  const el = document.querySelector(`[data-section="${shelf.menu ? `menu-${shelf.menu}` : "cart"}"]`);
  if (el && el.getBoundingClientRect().top > innerHeight / 2) el.scrollIntoView({ block: "center" });
}
const shelfStart = () => !shelf.q && !shelf.section && !shelf.offers && !shelf.bulk;

function renderProducts() {
  $("#main").innerHTML = `
    <button class="btn small" data-shelf="close" style="margin:6px 0 10px">‹ Indkøb</button>
    <form id="shelf-form" class="addrow" role="search"><input type="search" id="shelf-q" maxlength="60" enterkeyhint="search" autocomplete="off"
      aria-label="Søg efter en vare" placeholder="${shelfMenu() ? `Søg i ${shelfMenu().name.toLowerCase()} og alt andet` : "Søg, fx kartofler"}" value="${esc(shelf.q)}"></form>
    <div id="shelf-filters"></div>
    <div id="shelf-list" aria-live="polite"></div>`;
  $("#shelf-q").addEventListener("input", (e) => {
    shelf.q = e.target.value.trim();
    clearTimeout(shelf.timer);
    shelf.timer = setTimeout(loadShelf, 250); // when they stop typing
  });
  loadShelf();
}

function shelfFilters() {
  const on = (yes) => `class="${yes ? "on" : ""}" aria-pressed="${!!yes}"`;
  return `${storeTabs((s) => `data-shelf="store" data-value="${s}"`)}
    <div class="filters" role="group" aria-label="Vis kun">
      ${shelf.section ? `<button data-shelf="section" data-value="" class="on" aria-label="Fjern ${esc(shelf.section)}">${esc(shelf.section)} ✕</button>` : ""}
      <button data-shelf="offers" ${on(shelf.offers)}>På tilbud</button>
      ${shopStore() === "nemlig" ? `<button data-shelf="bulk" ${on(shelf.bulk)}>Mængderabat</button>` : ""}
      ${ordinary() ? "" : `<button data-shelf="sure" ${on(shelf.sure)}>Skjul "${checkWords()}"</button>`}</div>`;
}

async function loadShelf(more = false) {
  const no = ++shelfNo;
  if (!$("#shelf-list")) return;
  if (shopStore() !== "nemlig") shelf.bulk = false; // only nemlig has them
  $("#shelf-filters").innerHTML = shelfFilters();
  if (shelfStart() || shelf.q.length === 1) return drawShelf();
  if (!more) Object.assign(shelf, { products: [], first: 0, hidden: 0, next: 0, more: false, error: "", loading: true });
  const slow = setTimeout(() => no === shelfNo && !more && drawShelf(), 200);
  const asked = new URLSearchParams({ store: shopStore(), q: shelf.q, offers: shelf.offers, bulk: shelf.bulk, sure: shelf.sure, offset: shelf.next });
  if (shelf.section) asked.set("section", shelf.section);
  if (shelf.menu) asked.set("menu", shelf.menu);
  let error = "";
  try {
    const found = await api(`/products?${asked}`);
    if (no !== shelfNo) return;
    shelf.products = [...shelf.products, ...found.products];
    shelf.first += found.first;
    shelf.hidden += found.hidden;
    Object.assign(shelf, { more: found.more, next: found.next, updated: found.updated });
  } catch (err) {
    if (err.status === 401 || no !== shelfNo) return;
    error = err.message;
  } finally { clearTimeout(slow); }
  Object.assign(shelf, { error, loading: false });
  drawShelf();
}

/** What is in the cart already and fits the words, before all the other products. */
function cartFoundHtml() {
  const words = shelf.q.toLowerCase().split(/\s+/).filter(Boolean);
  if (shelf.q.length < 2 || shelf.menu) return "";
  const quote = selectedQuote();
  if (!quote) { // before the prices: what they have added
    const mine = goodsItems().filter((g) => words.every((w) => g.name.toLowerCase().includes(w)));
    return mine.length ? `<h3>I kurven</h3><div class="card" id="cart-found">${mine.map(goodRow).join("")}</div><h3>Alle varer</h3>` : "";
  }
  const fits = (l) => words.every((w) => `${l.product?.name || ""} ${l.product?.brand || ""} ${lineName(l.item)}`.toLowerCase().includes(w));
  const lines = byPrice([...inCart(quote), ...pendingChecks(quote)].filter(fits));
  return lines.length ? `<h3>I kurven</h3><div class="card" id="cart-found">${lines.map((l) => {
    const g = l.grocery && goodsItems().find((x) => x.id === l.grocery);
    return `<div class="line"><div>${productPic(quote.store, l.product, goodsIcon(lineName(l.item)), "s")}<b>${esc(calm(l.product?.name) || lineName(l.item))}</b> ${!g && l.product?.quantity > 1 ? `<b>× ${l.product.quantity}</b>` : ""}
      ${l.with_gluten ? withGlutenChip : ""}${l.status === "tjek" && !isApproved(quote.store, l.product) ? lineCheck(l) : ""}
      <div class="p">${esc([l.product?.brand, shownSize(l.product?.size), boughtFor(l.item, l.product), kr(l.product?.line_total)].filter(Boolean).join(" · "))}</div></div>
      ${g ? goodStepper(g) : swapButton(quote.store, l)}</div>`;
  }).join("")}</div><h3>Alle varer</h3>` : "";
}

function drawShelf() {
  const el = $("#shelf-list");
  if (!el || state.tab !== "varer") return;
  if (shelfStart()) {
    if (shelf.menu) return void (el.innerHTML = "");
    const aisles = Object.entries(AISLES).filter(([name]) => !(name === "Slik & snacks" && state.profile.hide_treats));
    el.innerHTML = `<h3>Eller vælg en afdeling</h3><div class="good-tiles">${aisles.map(([name, icon]) => `<div class="good-tile">
      <button class="good-tap" data-shelf="section" data-value="${esc(name)}">${goodsIcon(icon)}<span>${esc(name)}</span></button></div>`).join("")}</div>`;
    return;
  }
  if (shelf.q.length === 1) return void (el.innerHTML = `<p class="center muted">Skriv mindst to bogstaver.</p>`);
  const mine = cartFoundHtml();
  if (shelf.loading) return void (el.innerHTML = `${mine}<div class="center"><div class="spinner"></div></div>`);
  if (shelf.error) return void (el.innerHTML = `${mine}<div class="note">${esc(shelf.error)}</div>`);
  const gluten = ordinary() ? "jeres allergener" : `gluten${allergies().length ? " eller jeres allergener" : ""}`;
  el.innerHTML = `${mine}
    ${shelf.products.length ? shelfRows()
      : `<p class="center muted">${shelf.updated ? "Ingen varer fundet. Prøv et kortere ord." : "Varerne er ikke hentet endnu. Det sker om natten."}</p>`}
    ${shelf.more ? `<button class="btn" data-shelf="more">Vis flere</button>` : ""}
    ${shelf.q && !shelf.more ? `<button class="btn ${shelf.products.length ? "" : "primary"} by-name" data-shelf="name"><span>＋ Tilføj "${esc(shelf.q)}"<small>${shelf.products.length ? "Appen finder en vare, der passer" : "Så står den på listen"}</small></span></button>` : ""}
    ${shelf.hidden ? `<p class="muted small">${plural(shelf.hidden)} med ${gluten} er skjult.</p>` : ""}
    ${shelf.updated ? `<p class="muted small">Priser og varedeklarationer er hentet ${when(shelf.updated)}. Lageret tjekkes, når I lægger i kurven.</p>` : ""}`;
}

/** From a menu: its own products, and then all the others. */
function shelfRows() {
  const rows = shelf.products.map(shelfRow);
  const card = (some) => `<div class="card offers">${some.join("")}</div>`;
  const m = shelfMenu();
  if (!m || !shelf.first || !shelf.q) return card(rows);
  const rest = rows.slice(shelf.first);
  return `<h3>${m.name}</h3>${card(rows.slice(0, shelf.first))}${rest.length ? `<h3>Andre varer</h3>${card(rest)}` : ""}`;
}

const shelfItem = (p) => goodsItems().find((g) => g.pins?.[p.store]?.id === p.id);
const checkChip = (g) => (g?.status === "uncertain" ? checkMark(g.allergens) : "");
const shelfPrice = (p) => `<b>${kr(p.price)}</b>${p.before_price ? `<small class="before">${kr(p.before_price)}</small>` : ""}`;

/** A long offer text would push the name away, and a "before" price already stands under the price. */
function shelfChips(p) {
  const offer = p.offer_text && !(p.before_price && /^Tilbud, før/.test(p.offer_text)) ? p.offer_text : "";
  return `${p.favourite ? favouriteChip : ""}${offer ? `<span class="chip">${esc(offer)}</span>` : ""}${p.available ? "" : `<span class="chip red">udsolgt</span>`}
    ${p.gluten?.status === "safe" && !ordinary() ? `<span class="chip green">✓ ${p.gluten.declared ? "uden gluten" : "glutenfri"}</span>` : ""}${checkChip(p.gluten)}${traceChip(p.gluten)}
    ${p.allergy ? `<span class="chip green">${esc(p.allergy)}</span>` : ""}`;
}

function shelfRow(p, i) {
  const item = shelfItem(p);
  return `<div class="shelf-row"><button class="shelf-open" data-shelf="open" data-i="${i}">
      ${productPic(p.store, p, goodsIcon(p.name, p.category, "", p.drink))}
      <span class="what"><b>${esc(calm(p.title))}</b><small>${esc([p.brand, p.size].filter(Boolean).join(" · "))}</small>
        <span class="tags">${shelfChips(p)}</span></span>
      <span class="price">${shelfPrice(p)}</span></button>
    ${item ? goodStepper(item) : `<span class="good-qty"><button data-shelf="add" data-i="${i}" aria-label="Læg ${esc(calm(p.title))} på listen">+</button></span>`}</div>`;
}

const shelfSheetHtml = (p, i) => `<div id="shelf-sheet"><div class="shelf-top">${productPic(p.store, p, goodsIcon(p.name, p.category, "", p.drink), "l")}
    <div><h2>${esc(calm(p.title))}</h2><p class="muted small">${esc([storeName(p.store), p.brand, p.size].filter(Boolean).join(" · "))}</p>
      <div class="price">${shelfPrice(p)}</div></div></div>
  <div class="tags">${shelfChips(p)}</div>
  ${p.gluten && !ordinary() ? `<p class="small">${esc(p.gluten.reason)}</p>` : ""}
  ${p.waiting ? `<p class="muted small">Henter varedeklarationen…</p>` : p.declaration
    ? `<h3>Varedeklaration</h3><p class="small">${esc(p.declaration)}</p><p class="muted small">Læst hos butikken ${p.checked ? when(p.checked) : "tidligere"}. Pakken gælder, hvis den siger noget andet.</p>`
    : p.gluten ? `<p class="muted small">Butikken viser ingen varedeklaration. Se på pakken.</p>` : ""}
  <div class="spacer"></div>
  ${shelfItem(p) ? `<div class="note">✓ På jeres indkøbsliste</div>`
    : i === null || p.gluten?.status === "contains" ? "" : `<button class="btn primary" data-shelf="add" data-i="${i}">＋ Læg på indkøbslisten</button>`}</div>`;

/** ``i``: its place on this page, for the button that adds it. */
async function openProduct(p, i = null) {
  openSheet(shelfSheetHtml({ ...p, waiting: true }, i));
  try {
    Object.assign(p, await api(`/products/${encodeURIComponent(p.store)}/${encodeURIComponent(p.id)}`));
  } catch (err) {
    if (err.status === 401) return;
  }
  if ($("#shelf-sheet")) $("#sheet-body").innerHTML = shelfSheetHtml(p, i);
  drawShelf(); // the ingredient list may have changed the answer
}

document.addEventListener("click", async (e) => {
  const el = e.target.closest("[data-shelf]");
  if (!el || el.disabled) return;
  const { shelf: action, value } = el.dataset;
  const i = Number(el.dataset.i);
  switch (action) {
    case "page":
      Object.assign(shelf, { q: "", section: "", offers: false, bulk: false, menu: el.dataset.menu });
      show("varer");
      return $("#shelf-q")?.focus(); // ready to type
    case "close": return show("indkob");
    case "store":
      moveShopping(value);
      return loadShelf();
    case "section": shelf.section = value; window.scrollTo(0, 0); return loadShelf();
    case "sure": shelf.sure = !shelf.sure; return loadShelf();
    case "offers": case "bulk": {
      const on = !shelf[action];
      Object.assign(shelf, { offers: false, bulk: false, [action]: on });
      return loadShelf();
    }
    case "more": el.disabled = true; return loadShelf(true);
    case "name":
      el.disabled = true;
      try {
        await addGood(shelf.q);
      } catch (err) {
        if (err.status !== 401) toast(err.message, true);
      }
      return drawShelf();
    case "open": return openProduct(shelf.products[i], i);
    case "add": {
      const p = shelf.products[i];
      el.disabled = true; // two quick taps are one
      closeSheet();
      moveShopping(p.store); // the shopping is where they look
      try {
        await addGood(calm(p.title).slice(0, 60), 1, { ...chosenGood(p), category: p.category }, { drink: p.drink });
      } catch (err) {
        if (err.status !== 401) toast(err.message, true);
      }
      return drawShelf();
    }
  }
});
document.addEventListener("submit", (e) => {
  if (e.target.id !== "shelf-form") return;
  e.preventDefault();
  $("#shelf-q").blur(); // the keyboard hides the answers
  clearTimeout(shelf.timer);
  loadShelf();
});
