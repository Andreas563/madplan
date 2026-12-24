// Everyday goods beside the meal plan: milk, coffee, toilet paper ... Loaded before app.js, whose
// helpers (state, api, esc, openSheet ...) are used here only after both are loaded.
"use strict";

const FIRST_GOODS_OFFERS = 3;
const goods = {
  list: null, // the server's answer: items, regulars, plan_id ...
  shown: undefined, // the plan it was asked for
  found: null, // the last search
  query: "",
  pick: null, // {id, store}: choosing another product for a good, not adding one
  store: "alle",
  pricing: null, // the price look that is running
  groups: null, // the long list of everyday goods: [{name, goods}]
  offers: null, // everyday goods on offer that are not on the list
  offersProfile: null, // the settings they were rated for
  offersFor: undefined, // the plan and the goods it was asked for
  allOffers: false,
  open: { daily: true, drinks: false, cart: false }, // the sections that are folded out
  drinks: { groups: null, group: "", store: null, key: null, answer: null, error: null, locked: false, all: false, gluten: false },
};
try { Object.assign(goods.open, JSON.parse(localStorage.getItem("madplan.sektioner") || "{}")); } catch { /* not ours */ }

const PAPER_RULE = { good: "toiletpapir", needs: ["3-lags"], only: true };
const wished = () => state.profile?.favourite_products || [];
const favourites = () => wished().filter((f) => !f.only);
const paperRule = () => wished().find((f) => f.only && f.good === PAPER_RULE.good && f.needs.includes("3-lags"));
const withGlutenChip = `<span class="chip red">med gluten</span>`;
const favouriteChip = `<span class="chip green">♥ favorit</span>`;
const pickedChip = `<span class="chip green">valgt af jer</span>`;
/** Why the app bought this one, when it is their own choice. */
const choiceChip = (line) => (line?.favourite ? favouriteChip : line?.picked ? pickedChip : "");
/** "Skift" on a line in the shopping. `more`: what stands on the button. */
function swapButton(store, line, more = "Skift") {
  if (line.with_gluten || state.offline || state.plan?.purchase) return "";
  return `<button class="btn small" data-good="swap" data-store="${esc(store)}" data-line="${esc(line.item)}" ${line.grocery ? `data-id="${esc(line.grocery)}"` : ""}
    aria-label="Skift ${esc(lineName(line.item))}">${more}</button>`;
}

const capital = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const plural = (n) => `${n} ${n === 1 ? "vare" : "varer"}`;
const goodsItems = () => goods.list?.items || [];
/** What kind of drink a good or a product in the cart is, if they chose it as one: then it has the same icon everywhere. */
function knownDrink(name) {
  const same = (n) => lineName(n).toLowerCase() === lineName(String(name || "")).toLowerCase();
  const of = (list) => list.find((g) => g.drink && (same(g.name) || Object.values(g.pins || {}).some((p) => same(p.name))))?.drink;
  return of(goodsItems()) || of(goods.list?.regulars || []) || null;
}
const goodsHere = () => !!goods.list && !!state.plan && goods.list.plan_id === state.plan.id;
const goodsQuery = () => (state.plan ? `?plan_id=${encodeURIComponent(state.plan.id)}` : "");
/** The filled cart is older than the list. */
const goodsOutdated = () => goodsHere() && goods.list.cart_outdated;
/** Also bought for the plan, and nobody has said that it is meant. */
const openDoubles = () => (goodsHere() ? goodsItems().filter((g) => g.in_plan && !g.double_ok) : []);
const goodLine = (quote, id) => quote?.lines.find((l) => l.grocery === id);

function takeGoods(list) {
  goods.list = list;
  goods.shown = state.plan?.id;
}

async function loadGoods() {
  if (state.offline || !state.me) return;
  try {
    takeGoods(await api(`/groceries${goodsQuery()}`));
  } catch (err) {
    if (err.status === 401) throw err;
    return; // the plan still works without them
  }
  redrawGoods();
}

/** Do the saved prices hold exactly these goods? */
function goodsPriced() {
  if (!goodsHere() || !state.comparison) return true;
  const want = goodsItems().map((g) => `${g.id}:${g.quantity}`).sort().join();
  return state.comparison.stores.filter((q) => q.ok).every((q) =>
    q.lines.filter((l) => l.grocery).map((l) => `${l.grocery}:${lineAmount(l.item).replace(/\D/g, "")}`).sort().join() === want);
}

/** Find the new goods in the stores. One look at a time; a change meanwhile gives one more. */
function priceGoods() {
  if (!goodsHere() || !state.comparison || state.offline || state.plan.purchase) return Promise.resolve();
  if (sealed() && state.sealedStores.length && !Vault.current()) return Promise.resolve(); // asked for at "Læg i kurv"
  if (goods.pricing) { goods.pricing.again = true; return goods.pricing.promise; }
  const look = { again: false };
  goods.pricing = look;
  look.promise = (async () => {
    try {
      do {
        look.again = false;
        const { id } = state.plan;
        const fresh = await api(`/groceries/prices?plan_id=${encodeURIComponent(id)}`, { method: "POST", unlocked: true, timeout: PRICE_WAIT });
        if (state.plan?.id !== id) return;
        if (fresh) state.comparison = fresh;
      } while (look.again);
    } catch (err) {
      if (err.status !== 401) toast("Prisen på de nye varer kunne ikke hentes. Prøv Opdater priser.", true);
    } finally {
      goods.pricing = null;
      if (state.tab === "indkob" && state.plan) renderShop();
      renderCta();
    }
  })();
  redrawGoods();
  renderCta(); // "Læg i kurv" waits for them
  return look.promise;
}

/** A change on the server, then the list again, then the prices. */
async function changeGoods(path, options) {
  try {
    takeGoods(await api(path, options));
  } catch (err) {
    if (err.status !== 401) toast(err.message, true);
    if (err.status === 404) await loadGoods(); // the other phone removed it
    throw err;
  }
  redrawGoods();
  renderCta();
  priceGoods(); // not awaited: more can be added meanwhile
}

/** New contents, with the keyboard's place kept on the same button. */
function redrawIn(el, html) {
  const at = el.contains(document.activeElement) ? document.activeElement : null;
  const same = at?.dataset.good && ["good", "id", "name", "store"].filter((k) => at.dataset[k])
    .map((k) => `[data-${k}="${CSS.escape(at.dataset[k])}"]`).join("");
  const drink = at?.name === "drink" && `[name=drink][value="${CSS.escape(at.value)}"]`;
  el.innerHTML = html;
  if (same || drink) el.querySelector(same || drink)?.focus({ preventScroll: true });
}

function redrawGoods() {
  if (state.tab !== "indkob") return;
  const el = $("#goods");
  if (el) redrawIn(el, goodsHtml());
  const list = $("#goods-list");
  if (list) list.innerHTML = goodsTicks(state.plan);
  const cart = $("#plain-cart");
  if (cart && state.plan?.emptied) return void renderShop(); // the first good, or the last one gone
  if (cart && state.plan) { cart.innerHTML = plainCart(state.plan); showTicks(); }
}

// What an offer saves ------------------------------------------------------------------------

/** "−25%" when the store itself sells it as a percentage off, else whole kroner, rounded up.
    Empty when the store does not say what it costs without the offer. */
function savingText(offerText, normal, count, pay) {
  const m = /(?:spar|rabat|[-−÷])\s*(\d{1,2})\s*%|(\d{1,2})\s*%\s*(?:rabat|off)/i.exec(offerText || "");
  if (m) return `−${m[1] || m[2]}%`;
  const ore = (n) => Math.round(Number(n) * 100);
  const saved = normal == null ? 0 : ore(normal) * count - ore(pay);
  return saved > 0 ? `−${Math.ceil(saved / 100)} kr` : "";
}
const offerSaving = (o) => savingText(o.offer_text, o.normal_price, o.multi?.count || 1, o.multi ? o.multi.total : o.price);
function productSaving(p) {
  const text = p && savingText(p.offer_text, p.normal_price, p.quantity, p.line_total);
  return text || p?.offer_text ? `<span class="chip green">${text ? `tilbud ${text}` : "tilbud"}</span>` : "";
}

// On the shopping page -----------------------------------------------------------------------

function goodChips(g, line) {
  const chips = g.with_gluten ? [withGlutenChip] : [];
  if (choiceChip(line)) chips.push(choiceChip(line));
  if (line?.favourite_note) chips.push(`<span class="chip yellow">ikke jeres valg</span>`);
  if (g.in_plan) chips.push(`<span class="chip ${g.double_ok ? "" : "yellow"}">også i madplanen: ${esc(lineAmount(g.in_plan.line))}</span>`);
  if (line?.status === "tjek" && !isApproved(selectedQuote().store, line.product)) chips.push(`<span class="chip yellow">tjek etiketten</span>`);
  if (line?.withdrawn) chips.push(`<span class="chip red">godkendt vare passer ikke længere</span>`);
  if (line?.status === "ikke_glutenfri" && !line.withdrawn) chips.push(`<span class="chip red">${line.gluten?.allergens?.length ? `kun med ${esc(listed(line.gluten.allergens))}` : "ingen glutenfri fundet"}</span>`);
  if (line?.status === "mangler") chips.push(`<span class="chip red">ikke fundet</span>`);
  if (line?.product) chips.push(productSaving(line.product));
  if (!line && !g.with_gluten && g.gluten?.status === "contains") chips.push(`<span class="chip yellow">skal være glutenfri</span>`);
  return chips.length ? `<span class="tags">${chips.join("")}</span>` : "";
}

function goodRow(g) {
  const line = goodsHere() ? goodLine(selectedQuote(), g.id) : null;
  const p = ["ok", "tjek"].includes(line?.status) ? line.product : null;
  // Before the prices are there: the product they chose themselves, in the store they look at or another.
  const store = p ? selectedQuote().store : [selectedStore(), ...Object.keys(g.pins)].find((s) => g.pins[s]);
  const chosen = p || g.pins[store];
  const made = p ? [p.brand, calm(p.name), p.size].filter(Boolean).join(" · ") : "";
  const price = p ? kr(p.line_total) : goodsHere() && goods.pricing ? "…" : "";
  return `<div class="good">
    ${chosen ? productPic(store, chosen, goodsIcon(g.name)) : goodsIcon(g.name)}
    <button class="good-name" data-good="open" data-id="${esc(g.id)}"><b>${esc(capital(g.name))}</b>
      ${made ? `<small>${esc(made)}</small>` : line?.status === "mangler" && line.note ? `<small>${esc(line.note)}</small>` : ""}${goodChips(g, line)}</button>
    ${price ? `<b class="good-price">${price}</b>` : "<span></span>"}
    <span class="good-tools">${goodStepper(g)}
      <button class="good-bin" data-good="remove" data-id="${esc(g.id)}" aria-label="Fjern ${esc(g.name)}">🗑️ Fjern</button></span>
  </div>`;
}

/** − 2 + for something on the list. One less than one takes it off. */
const goodStepper = (g) => `<span class="good-qty">
  <button data-good="less" data-id="${esc(g.id)}" aria-label="${g.quantity > 1 ? "Én færre" : "Fjern"} ${esc(g.name)}">−</button>
  <b>${g.quantity}</b>
  <button data-good="more" data-id="${esc(g.id)}" aria-label="Én mere ${esc(g.name)}">+</button></span>`;

function againChips(max) {
  const on = new Set(goodsItems().map((g) => g.name.toLowerCase()));
  return (goods.list?.regulars || []).filter((r) => !on.has(r.name.toLowerCase())).slice(0, max)
    .map((r) => `<button class="add-chip" data-good="again" data-id="${esc(r.id)}">${goodsIcon(r.name, "", "s")}+ ${esc(capital(r.name))}</button>`).join("");
}

function goodsHtml() {
  if (state.offline) return "";
  const items = goodsItems();
  const later = goods.list && !goodsHere();
  const when = later && goods.list.week_start ? `uge ${isoWeek(goods.list.week_start)}` : "jeres næste madplan";
  const chips = againChips(6);
  return `${dueHtml()}
    <details class="card goods" data-section="daily" ${goods.open.daily ? "open" : ""}>
      <summary><span>Daglivarer${items.length ? ` <span class="chip">${items.length} på listen</span>` : ""}</span></summary>
      ${later ? `<p class="muted small">${state.plan ? "Denne uge er købt eller slut. " : ""}Varer her kommer med i ${esc(when)}.</p>` : ""}
      ${items.map(goodRow).join("") || `<p class="muted small">Mælk, kaffe, toiletpapir og andet, I mangler ved siden af madplanen.</p>`}
      ${chips ? `<div class="add-chips" aria-label="Køb igen">${chips}</div>` : ""}
      <div class="stack"><button class="btn" data-good="add">＋ Tilføj daglivarer</button>
</div>
      ${goodsOffersHtml()}
    </details>
    ${drinksHtml()}`;
}

// Drinks in the chosen store --------------------------------------------------------------------

/** The store chosen above. Without one to choose there: the one they pick here. */
function drinkStore() {
  const stores = state.profile?.stores || [];
  return selectedQuote()?.store || [goods.drinks.store, chosenStore(), state.profile?.home_store].find((s) => stores.includes(s)) || stores[0];
}

const drinkOnList = (o) => goodsItems().find((g) => g.pins[o.store]?.id === o.id);

/** Beer with gluten is a list of its own, so it never stands among the gluten-free. */
const beerWithGluten = () => goods.drinks.group === "glutenfri-ol" && goods.drinks.gluten;
const drinkGroup = () => (beerWithGluten() ? "ol-med-gluten" : goods.drinks.group);

/** Ask when they look at another kind, or when another store is chosen. */
async function loadDrinks() {
  const d = goods.drinks;
  if (!goods.open.drinks || !state.me || state.offline) return;
  const rated = offersProfile(); // rated for these allergies
  if (d.groupsFor !== rated) {
    d.groupsFor = rated;
    try {
      d.groups = await api("/groceries/drinks");
      if (!d.groups.some((g) => g.key === d.group)) d.group = "";
    } catch (err) {
      if (err.status === 401) return;
      d.groups ||= [];
      d.error = err.message;
    }
    redrawGoods();
  }
  const store = drinkStore();
  const group = drinkGroup();
  const key = `${group}|${store}|${rated}`;
  if (!d.group || !store || d.key === key) return;
  Object.assign(d, { key, answer: null, error: null, locked: false, all: false });
  redrawGoods();
  let answer = null, problem = {};
  try {
    answer = await api(`/groceries/drinks/${encodeURIComponent(group)}?store=${encodeURIComponent(store)}`, { unlocked: true });
  } catch (err) {
    if (err.status === 401) return;
    problem = err.status === 423 ? { locked: true } : { error: err.message };
  }
  if (d.key !== key) return; // another kind or store meanwhile
  Object.assign(d, { answer, ...problem });
  redrawGoods();
}

const FIRST_DRINKS = 12;

const drinksHead = (store) => `<summary><span>Drikkevarer <span class="chip">${esc(storeName(store))}</span></span></summary>`;

function drinksHtml() {
  loadDrinks(); // not awaited: drawn again when they come
  const d = goods.drinks;
  const store = drinkStore();
  if (!store) return "";
  const stores = selectedQuote() ? [] : state.profile.stores;
  if (!goods.open.drinks) return `<details class="card goods" data-section="drinks">${drinksHead(store)}</details>`;
  return `<details class="card goods" data-section="drinks" open>${drinksHead(store)}
    ${stores.length > 1 ? `<div class="filters" role="group" aria-label="Butik">${stores.map((s) => `<button data-good="drink-store" data-store="${esc(s)}" aria-pressed="${s === store}" class="${s === store ? "on" : ""}">${esc(storeName(s))}</button>`).join("")}</div>` : ""}
    ${d.groups?.length ? choices("drink", "Hvad vil I se?", d.groups.map((g) => [g.key, g.name]), d.group)
      : d.error ? "" : `<div class="center"><div class="spinner"></div></div>`}
    <div aria-live="polite">${drinksFoundHtml(store)}</div>
  </details>`;
}

function drinksFoundHtml(store) {
  const d = goods.drinks;
  if (d.error) return `<div class="note">${esc(friendlyStoreError(d.error))}</div>`;
  if (!d.group) return "";
  if (d.locked) return `<p class="muted small">${esc(storeName(store))} kræver jeres login.</p><button class="btn" data-good="drink-unlock">Lås op og vis varerne</button>`;
  if (!d.answer) return `<div class="center"><div class="spinner"></div><p class="muted">Ser hos ${esc(storeName(store))}…</p></div>`;
  const { products, hidden, more, failed } = d.answer;
  const name = d.groups.find((g) => g.key === d.group).name;
  const rest = products.length - FIRST_DRINKS;
  const gluten = beerWithGluten();
  const free = d.group === "glutenfri-ol" && !gluten;
  return `
    ${gluten ? `<div class="note"><b>Øl med gluten.</b> Kun til jer, der tåler det. Appen foreslår dem aldrig og husker dem ikke.</div>
      <button class="btn" data-good="beer-gluten">Tilbage til glutenfri øl</button>` : ""}
    ${failed ? `<div class="note">${products.length ? "Ikke alt kunne hentes. " : ""}${esc(friendlyStoreError(failed))}</div>` : ""}
    ${products.length ? `<p class="muted small">${plural(products.length)} hos ${esc(storeName(store))}. Tryk på en vare for at vælge den til eller fra.</p>`
      : failed ? "" : `<p class="muted">${esc(storeName(store))} viser ingen varer under ${gluten ? "øl med gluten" : esc(name)} lige nu.</p>`}
    ${(d.all ? products : products.slice(0, FIRST_DRINKS)).map(drinkRow).join("")}
    ${rest > 0 ? `<button class="btn ghost" data-good="drinks-more">${d.all ? "Vis færre" : `Vis ${rest} mere`}</button>` : ""}
    ${hidden ? `<p class="muted small">${free ? `${plural(hidden)} med gluten er skjult, fordi øl brygges på byg eller hvede.` : `${plural(hidden)}, der ikke passer til jer, er skjult.`}</p>` : ""}
    ${free ? `<button class="btn" data-good="beer-gluten">Vis almindelige øl, med gluten</button>` : ""}
    ${more ? `<p class="muted small">Butikken viser kun et udvalg her. Mangler I en bestemt, så søg på navnet under Tilføj daglivarer.</p>` : ""}`;
}

function drinkRow(o) {
  const item = drinkOnList(o);
  const unsure = o.gluten?.status === "uncertain";
  return `<div class="good ${item ? "on" : ""}">
    ${goodsIcon(o.good, "drikkevarer", "", o.drink)}
    <button class="good-name" data-good="drink" data-store="${esc(o.store)}" data-id="${esc(o.id)}" aria-pressed="${!!item}"><b>${item ? "✓ " : ""}${esc(o.title)}</b>
      <small>${esc([o.brand, o.short_size, kr(o.price)].filter(Boolean).join(" · "))}</small>
      ${unsure ? `<small>${esc(o.gluten.reason)}</small>` : ""}
      <span class="tags">${o.gluten?.status === "contains" ? withGlutenChip : ""}${o.gluten?.status === "safe" && goods.drinks.group === "glutenfri-ol" && !beerWithGluten() ? `<span class="chip green">glutenfri</span>` : ""}
        ${unsure ? `<span class="chip yellow">tjek etiketten</span>` : ""}${traceChip(o.gluten)}
        ${o.multi ? `<span class="chip">${o.multi.count} for ${kr(o.multi.total)}</span>` : ""}${offerSaving(o) ? `<span class="chip green">${offerSaving(o)}</span>` : ""}</span></button>
    ${item ? goodStepper(item) : `<span class="good-qty"><button data-good="drink" data-store="${esc(o.store)}" data-id="${esc(o.id)}" aria-label="Tilføj ${esc(o.title)}">+</button></span>`}
  </div>`;
}

// Time to buy again, and favourites --------------------------------------------------------------

const days = (n) => `${n} ${n === 1 ? "dag" : "dage"}`;

/** What is about to run out, from how often they have bought it. */
function dueHtml() {
  const due = (goods.list?.due || []).filter((d) => !onList(d.name));
  return due.length ? `<h3>Tid til at købe igen</h3>
    <div class="card goods">${due.map((d) => `<div class="good due">
      ${goodsIcon(d.name)}
      <div class="good-name"><b>${esc(capital(d.name))}</b><small>Købt for ${days(d.days_since)} siden. Holder normalt ca. ${days(d.lasts_days)}.</small></div>
      <span class="good-qty"><button class="btn small" data-good="later" data-id="${esc(d.id)}" aria-label="Ikke nu: ${esc(d.name)}">Ikke nu</button>
        <button data-good="again" data-id="${esc(d.id)}" aria-label="Tilføj ${esc(d.name)}">+</button></span></div>`).join("")}</div>` : "";
}

/** Lines in the shopping where what they chose could not be used, and what is bought instead. */
function favouritesMissing(quote) {
  const lines = (quote?.lines || []).filter((l) => l.favourite_note);
  return lines.length ? `<h3>Ikke jeres valg</h3>
    <div class="card">${lines.map((l) => `<div class="line"><div>${goodsIcon(lineName(l.item), "", "s")}${esc(capital(lineName(l.item)))}
      <div class="p">${esc(l.favourite_note)} ${["ok", "tjek"].includes(l.status) && l.product
        ? `I stedet: ${esc([l.product.brand, calm(l.product.name)].filter(Boolean).join(" "))}, ${kr(l.product.line_total)}.` : "Der er ikke valgt en anden."}</div></div>${swapButton(quote.store, l)}</div>`).join("")}</div>` : "";
}

/** Under Indstillinger. */
function favouritesHtml() {
  const list = favourites();
  const other = wished().filter((f) => f.only && f !== paperRule());
  const row = (f) => `<div class="line"><div>${goodsIcon(f.good, "", "s")}${esc(f.name)}
    <div class="p">Når I køber ${esc(f.good)}${f.only ? ", aldrig andet" : ""}</div>
    ${Object.entries(f.pins).map(([s, p]) => `<div class="p">${esc(storeName(s))}: ${esc(calm(p.name))}</div>`).join("")}</div>
    <button class="btn small" data-good="unfavourite" data-id="${esc(f.id)}" aria-label="Fjern ${esc(f.name)}">Fjern</button></div>`;
  return `<h3>Faste favoritter</h3>
    <div class="card">
      ${[...list, ...other].map(row).join("") || `<p class="muted small">Ingen endnu.</p>`}
      <p class="muted small">Appen vælger favoritten først, også når andet er på tilbud. Er den udsolgt, tager den en anden og siger til. Tryk på Skift eller ♡ ved en vare under Indkøb. Gluten og allergier tjekkes stadig.</p>
      <label class="toggle"><span>Toiletpapir altid 3-lags<small>Findes det ikke, siger appen til i stedet for at vælge andet</small></span>
        <input type="checkbox" id="paper-rule" ${paperRule() ? "checked" : ""}></label>
    </div>`;
}

// Only these: other settings may have edits that are not saved yet.
function takeFavourites(list) {
  for (const p of [state.profile, state.savedProfile]) if (p) p.favourite_products = clone(list);
}

async function changeFavourites(path, options) {
  takeFavourites((await api(`/profile/favourite-products${path}`, options)).favourite_products);
  goods.offersFor = undefined;
  state.comparisonLoaded = false; // the server knows whether the prices still hold
  await loadGoods();
  await loadComparison();
  priceGoods(); // not awaited
  if (state.tab === "indkob") renderShop();
  if (state.tab === "os") renderSettings();
  renderCta();
}

const addFavourite = (body) => changeFavourites("", { method: "POST", body });
const removeFavourite = (id) => changeFavourites(`/${encodeURIComponent(id)}`, { method: "DELETE" });

// On offer --------------------------------------------------------------------------------------

const onList = (name) => goodsItems().find((g) => g.name.toLowerCase() === name.toLowerCase());

/** Ask for the offers when the shopping page shows another plan or another list. */
async function loadGoodsOffers() {
  if (!goods.list || !state.me || state.offline) return;
  if (goods.offersProfile !== offersProfile()) goods.offers = null; // rated for other allergies
  goods.offersProfile = offersProfile();
  const key = `${goods.list.plan_id}|${goods.offersProfile}|${goodsItems().map((g) => g.name).sort().join("|")}`;
  if (goods.offersFor === key) return;
  goods.offersFor = key;
  let found = goods.offers || [];
  try {
    found = (await api(`/groceries/offers${goodsQuery() || "?"}&wait=false`)).offers;
  } catch { /* the list works without them */ }
  if (goods.offersFor !== key) return; // the list changed meanwhile, and a newer question is asked
  goods.offers = found;
  redrawGoods();
}

/** Everyday goods on offer in the chosen store. Before a store is chosen: in all of them. */
function goodsOffersHtml() {
  loadGoodsOffers(); // not awaited: the list is drawn again when they come
  if (state.plan?.purchase && goodsHere()) return "";
  const store = selectedQuote()?.store;
  const list = (goods.offers || []).filter((o) => (!store || o.store === store) && !onList(o.good) && !onList(o.title));
  const looking = !goods.offers || (!goods.offers.length && offersUpdating());
  if (!looking && !list.length) return "";
  const rest = list.length - FIRST_GOODS_OFFERS;
  return `<h3 class="inner">På tilbud${store ? ` hos ${esc(storeName(store))}` : ""}</h3>
      ${looking ? `<p class="muted small">Ser efter ugens tilbud…</p>` : ""}
      ${(goods.allOffers ? list : list.slice(0, FIRST_GOODS_OFFERS)).map((o) => goodsOfferRow(o, !store)).join("")}
      ${rest > 0 ? `<button class="btn ghost" data-good="offers-more">${goods.allOffers ? "Vis færre" : `Vis ${rest} mere`}</button>` : ""}`;
}

function goodsOfferRow(o, withStore) {
  const food = o.section !== "home";
  const chips = [
    o.favourite ? favouriteChip : "",
    offerSaving(o) ? `<span class="chip green">${offerSaving(o)}</span>` : "",
    food || !o.allergy ? "" : `<span class="chip green">${esc(o.allergy)}</span>`,
    food && o.gluten?.status === "uncertain" ? `<span class="chip yellow">tjek gluten</span>` : "",
    food ? traceChip(o.gluten) : "",
    o.regular ? `<span class="chip">køber I tit</span>` : "",
  ].join("");
  return `<div class="good">
    ${goodsIcon(o.name, o.aisle, "", o.drink)}
    <button class="good-name" data-action="open-offer" data-store="${esc(o.store)}" data-id="${esc(o.id)}"><b>${esc(o.title)}</b>
      <small>${esc([o.brand, o.short_size, withStore ? storeName(o.store) : ""].filter(Boolean).join(" · "))}</small>
      <span class="tags">${chips}</span></button>
    <span class="good-side"><span class="good-qty"><b class="good-price">${o.multi ? `${o.multi.count} for ${kr(o.multi.total)}` : kr(o.price)}</b>
      <button data-good="offer" data-store="${esc(o.store)}" data-id="${esc(o.id)}" aria-label="Læg ${esc(o.title)} i indkøbet">+</button></span></span>
  </div>`;
}

/** The goods on the list they tick off in the store. */
function goodsTicks(plan, stores = state.profile.stores) {
  if (!goodsHere() || !plan || !goodsItems().length) return "";
  return `<h3>Daglivarer</h3><div class="card">${goodsLines(tickedItems(plan.id), stores)}</div>`;
}
const goodsLines = (ticked, stores) => goodsItems().map((g) => {
    const key = `daglig:${g.id}`;
    const warn = g.with_gluten ? "" : g.gluten?.status === "contains" ? "skal være glutenfri" : g.gluten?.status === "uncertain" ? "tjek etiketten" : "";
    const pins = Object.entries(g.pins).filter(([s]) => stores.includes(s)).map(([s, p]) => `${storeName(s)}: ${calm(p.name)}`).join(" · ");
    return `<label class="line buy"><span><input type="checkbox" data-buy="${esc(key)}" ${ticked.has(key) ? "checked" : ""}>
      ${goodsIcon(g.name, "", "s")}${esc(capital(g.name))}${g.with_gluten ? ` ${withGlutenChip}` : ""}${warn ? ` <span class="chip yellow">${warn}</span>` : ""}${g.in_plan ? ` <span class="chip">også i madplanen</span>` : ""}
      ${pins ? `<small class="made">${esc(pins)}</small>` : ""}</span><span class="muted small">${g.quantity > 1 ? `${g.quantity} stk` : ""}</span></label>`;
  }).join("");

const goodsText = (done) => (goodsHere() ? goodsItems().filter((g) => !done.has(`daglig:${g.id}`)).map((g) => `${capital(g.name)}${g.quantity > 1 ? ` ${g.quantity} stk` : ""}`) : []);

/** "Heraf daglivarer 120 kr", as the total is for the whole shopping. */
function goodsShare(quote) {
  const sum = (quote?.lines || []).filter((l) => l.grocery && ["ok", "tjek"].includes(l.status))
    .reduce((n, l) => n + Number(l.product?.line_total || 0), 0);
  return sum ? `<div class="muted small">Heraf daglivarer ${kr(sum)}</div>` : "";
}

function doublesHtml() {
  const list = openDoubles();
  return list.length ? `<h3>Købes også til madplanen</h3>
    <div class="card" style="box-shadow:none;background:var(--bg)">${list.map((g) => `<div class="check">
      <div>${goodsIcon(g.name, "", "s")}<b>${esc(capital(g.name))}</b> <span class="muted small">${g.quantity > 1 ? `${g.quantity} stk. ` : ""}ekstra</span></div>
      <div class="muted small">Madplanen køber ${esc(g.in_plan.name)} ${esc(lineAmount(g.in_plan.line))}.</div>
      <div class="btns"><button class="btn small primary" data-good="double-yes" data-id="${esc(g.id)}">Køb ekstra</button>
        <button class="btn small danger" data-good="double-no" data-id="${esc(g.id)}">Fjern den ekstra</button></div></div>`).join("")}</div>` : "";
}

// Sheets -------------------------------------------------------------------------------------

function addSheet(pick = null) {
  Object.assign(goods, { pick, found: null, store: "alle", query: pick ? pick.query : "" });
  openSheet(`<h2>${pick ? `Skift ${esc(pick.query)} hos ${esc(storeName(pick.store))}` : "Tilføj daglivarer"}</h2>
    ${pick ? `<div id="swap-now">${swapNow(pick)}</div>` : ""}
    <form id="goods-form" class="addrow"><input type="search" id="goods-q" maxlength="60" enterkeyhint="search" autocomplete="off"
      aria-label="Søg efter en vare" placeholder="Fx kaffe eller toiletpapir" value="${esc(goods.query)}">
      <button class="btn small primary" type="submit">Søg</button></form>
    <div id="goods-found" aria-live="polite">${pick ? "" : beforeSearch()}</div>`);
  if (pick) return searchGoods();
  $("#goods-q").addEventListener("input", (e) => { // the list narrows down while they type
    searchNo++; // a search that is running is for the old words
    goods.query = e.target.value.trim();
    goods.found = null;
    $("#goods-found").innerHTML = beforeSearch();
  });
  loadGoodsGroups();
}

/** The line in the saved prices that they want another product for. */
const pickLine = ({ id, line, store }) => (goodsHere() || line ? state.comparison?.stores.find((q) => q.store === store)?.lines
  .find((l) => (id ? l.grocery === id : l.item === line)) : null);

/** What is bought now, and a way back when they chose it themselves. */
function swapNow(pick) {
  const line = pickLine(pick);
  const p = ["ok", "tjek"].includes(line?.status) ? line.product : null;
  const item = pick.id && goodsItems().find((g) => g.id === pick.id);
  const own = line?.picked || !!item?.pins[pick.store];
  if (!p && !own) return "";
  return `<div class="line"><div>${p ? `${productPic(pick.store, p, goodsIcon(p.name, p.category || ""), "s")}<b>${esc(calm(p.name))}</b> ${own ? pickedChip : choiceChip(line)}
      <div class="p">${esc(["Valgt nu", p.brand, p.size, kr(p.line_total)].filter(Boolean).join(" · "))}</div>` : `<b>${esc(calm(item.pins[pick.store].name))}</b> ${pickedChip}`}</div>
    ${own || line?.favourite ? `<button class="btn small" data-good="swap-back">${own ? "Lad appen vælge" : "Glem favorit"}</button>` : ""}</div>`;
}

// Sold out: near kinds the store does have. Only a suggestion, and checked again when it is chosen.
const instead = new Map(); // {plan, store and line: the products, or null while we ask}
const insteadKey = (store, l) => [state.plan?.id, store, l.grocery || l.item].join("|");

/** Ask once for each line that is missing. */
async function findInstead(quote) {
  if (!quote || state.offline || state.plan?.purchase || (sealed() && state.sealedStores.length && !Vault.current())) return;
  for (const l of quote.lines.filter((x) => x.status === "mangler")) {
    const key = insteadKey(quote.store, l);
    if (instead.has(key)) continue;
    instead.set(key, null);
    const ask = new URLSearchParams({ store: quote.store, plan_id: state.plan.id, [l.grocery ? "grocery" : "line"]: l.grocery || l.item });
    try {
      instead.set(key, await api(`/substitutes?${ask}`, { unlocked: true }));
    } catch { instead.delete(key); return; } // asked again the next time the page is drawn
    const el = document.querySelector(`[data-instead="${CSS.escape(key)}"]`);
    if (el) el.innerHTML = insteadRows(key);
  }
}

function insteadRows(key) {
  const found = instead.get(key) || [];
  return (found.length ? `<div class="muted small">Køb i stedet</div>` : "") + found.map((p, i) => `<div class="line"><div>${productPic(p.store, p, goodsIcon(p.name, p.category || ""), "s")}<b>${esc(calm(p.title))}</b>
      ${p.gluten?.status === "uncertain" ? `<span class="chip yellow">tjek etiketten</span>` : ""}
      <div class="p">${esc([p.brand, shownSize(p.size), kr(p.price)].filter(Boolean).join(" · "))}</div></div>
    <button class="btn small primary" data-good="instead" data-key="${esc(key)}" data-i="${i}" aria-label="Køb ${esc(calm(p.title))} i stedet">Tag den</button></div>`).join("");
}
const insteadHtml = (store, l) => { const key = insteadKey(store, l); return `<div class="instead" data-instead="${esc(key)}">${insteadRows(key)}</div>`; };

async function takeInstead({ key, i }) {
  const p = instead.get(key)[Number(i)];
  const line = state.comparison?.stores.find((q) => q.store === p.store)?.lines.find((l) => insteadKey(p.store, l) === key);
  if (!line) return toast("Listen er ændret. Prøv igen.", true);
  goods.pick = { id: line.grocery || null, line: line.item, store: p.store, query: lineName(line.item) };
  try {
    await swapTo(p);
  } catch (err) {
    instead.delete(key); // sold out too, or not for them: look again
    throw err;
  }
  toast(`${calm(p.title)} købes i stedet for ${lineName(line.item)}`);
}

/** After the tap on another product: only now, or also the next times? */
function askRemember(p) {
  const { query, store } = goods.pick;
  $("#swap-now").hidden = $("#goods-form").hidden = true;
  $("#goods-found").innerHTML = `<div class="line"><div>${productPic(store, p, goodsIcon(p.name, p.category, "", p.drink), "s")}<b>${esc(calm(p.title))}</b>
      <div class="p">${esc([p.brand, p.size].filter(Boolean).join(" · "))}</div></div><div class="price">${kr(p.price)}</div></div>
    ${p.gluten?.status === "uncertain" ? `<div class="note">Den skal godkendes på etiketten, før den kommer i kurven.</div>` : ""}
    <h3>Skal appen huske det?</h3>
    <div class="stack"><button class="btn primary" data-good="swap-yes" data-remember="1">♥ Ja, vælg den altid</button>
      <button class="btn" data-good="swap-yes">Nej, kun denne gang</button>
      <button class="btn ghost" data-good="swap-again">Tilbage</button></div>
    <p class="muted small">Husker I den, vælges den først til ${esc(query)} hos ${esc(storeName(store))}, også når andet er på tilbud. Er den udsolgt, tager appen en anden, der passer til jer, og siger til.</p>`;
  $(".sheet-box").scrollTop = 0;
}

/** `product` null: the app chooses again. */
async function swapTo(product, remember = false) {
  const { id, line, store, query } = goods.pick;
  if (!(await unlockStores())) return;
  if (goods.pricing) await busy("Henter priser…", () => goods.pricing.promise);
  const res = await busy(product ? "Tjekker varen i butikken…" : "Finder en vare…", () => api("/picks", { method: "POST", unlocked: true,
    body: { plan_id: state.plan?.id ?? null, line: id ? null : line, grocery: id || null, store, product: product && chosenGood(product), remember } }));
  takeFavourites(res.favourite_products);
  takeGoods(res.groceries);
  if (res.comparison) state.comparison = res.comparison;
  goods.offersFor = undefined;
  closeSheet();
  await loadOrder(); // a filled cart may be out of date now
  if (state.tab === "indkob") await renderShop();
  drawShelf(); // chosen from the search
  renderCta();
  toast(!product ? "Appen vælger selv igen" : remember ? `Husket ♥ Vælges først til ${query}` : "Skiftet, kun denne gang ✓");
}

async function loadGoodsGroups() {
  try {
    goods.groups = await api("/groceries/everyday"); // each time, as the allergies may have changed
  } catch (err) {
    if (err.status === 401) return;
    goods.groups ||= []; // they can still search
  }
  redrawPicker();
}

/** The list in the sheet again, at the same place. */
function redrawPicker() {
  if (!$("#goods-found") || goods.pick || goods.found) return;
  const box = $(".sheet-box");
  const at = box.scrollTop;
  const fromEnd = box.scrollHeight - at;
  redrawIn($("#goods-found"), beforeSearch());
  // "Køb igen" may have grown above what they look at.
  box.scrollTop = at > 300 ? box.scrollHeight - fromEnd : at;
}

/** One tap puts it on the list, and the next takes it off. − and + show when it is on. */
function goodTile(name) {
  const item = onList(name);
  return `<div class="good-tile ${item ? "on" : ""}">
    <button class="good-tap" data-good="tile" data-name="${esc(name)}" aria-pressed="${!!item}">
      ${goodsIcon(name)}<span>${esc(name)}</span></button>${item ? goodStepper(item) : ""}</div>`;
}

/** What to pick from before a search in the stores: what they have bought, then the long list. */
function beforeSearch() {
  const q = goods.query.toLowerCase();
  const fits = (name) => name.toLowerCase().includes(q);
  const regulars = (goods.list?.regulars || []).filter((r) => fits(r.name));
  const again = regulars.map((r) => {
    const item = onList(r.name);
    return `<div class="good">
      ${goodsIcon(r.name)}
      <button class="good-name" data-good="tile" data-name="${esc(r.name)}" aria-pressed="${!!item}"><b>${esc(capital(r.name))}</b>
        <small>${item ? "✓ på listen · " : ""}${r.weekly ? "købes hver uge · " : ""}${r.quantity} stk</small></button>
      ${item ? goodStepper(item) : `<span class="good-qty"><button data-good="forget" data-id="${esc(r.id)}" aria-label="Glem ${esc(r.name)}">✕</button>
        <button data-good="again" data-id="${esc(r.id)}" aria-label="Tilføj ${esc(r.name)}">+</button></span>`}</div>`;
  });
  const shown = again.slice(0, q ? 5 : 4);
  const folded = again.slice(shown.length);
  const ours = favourites().filter((f) => fits(f.good) || fits(f.name)).map((f) => `<div class="good">
      ${goodsIcon(f.good)}
      <button class="good-name" data-good="tile" data-name="${esc(capital(f.good))}" aria-pressed="${!!onList(f.good)}"><b>${esc(f.name)}</b>
        <small>${onList(f.good) ? "✓ på listen · " : ""}${esc(f.good)}</small></button>
      ${onList(f.good) ? goodStepper(onList(f.good)) : `<span class="good-qty"><button data-good="tile" data-name="${esc(capital(f.good))}" aria-label="Tilføj ${esc(f.name)}">+</button></span>`}</div>`);
  const groups = (goods.groups || []).map((g, i) => ({ ...g, i, goods: g.goods.filter(fits) })).filter((g) => g.goods.length);
  return `${q ? `<button class="btn by-name" data-good="search">🔍 Søg efter "${esc(goods.query)}" i butikkerne</button>` : ""}
    ${ours.length ? `<h3>Jeres favoritter</h3>${ours.join("")}` : ""}
    ${shown.length ? `<h3>Køb igen</h3>${shown.join("")}${folded.length ? `<details class="decl"><summary>Vis ${folded.length} mere</summary>${folded.join("")}</details>` : ""}` : ""}
    ${!q && groups.length ? `<div class="filters good-jump" role="group" aria-label="Gå til">${groups.map((g) => `<button data-good="jump" data-i="${g.i}">${esc(g.name)}</button>`).join("")}</div>` : ""}
    ${groups.map((g) => `<h3 id="good-group-${g.i}">${esc(g.name)}</h3><div class="good-tiles">${g.goods.map(goodTile).join("")}</div>`).join("")}
    ${!goods.groups ? `<div class="center"><div class="spinner"></div></div>` : ""}`;
}

let searchNo = 0;
async function searchGoods() {
  const q = $("#goods-q").value.trim();
  if (q.length < 2) return toast("Skriv mindst to bogstaver", true);
  goods.query = q;
  goods.found = null;
  const no = ++searchNo;
  if (!goods.pick) $("#goods-q").blur(); // the keyboard hides the answers
  $("#goods-found").innerHTML = `${byNameButton()}<div class="center"><div class="spinner"></div><p class="muted">Søger i butikkerne…</p></div>`;
  let found;
  try {
    const store = goods.pick ? `&store=${encodeURIComponent(goods.pick.store)}` : "";
    found = await api(`/groceries/search?q=${encodeURIComponent(q)}${store}`, { unlocked: true });
  } catch (err) {
    if (err.status === 401) return;
    found = { products: [], hidden: 0, failed: { "": err.message } };
  }
  if (no !== searchNo || !$("#goods-found")) return; // closed, or a newer search
  goods.found = found;
  $("#goods-found").innerHTML = foundHtml();
}

const byNameButton = () => (goods.pick ? "" : `<button class="btn primary by-name" data-good="name" data-name="${esc(goods.query)}">
  <span>＋ Tilføj "${esc(goods.query)}"<small>Appen finder en vare, der passer, i hver butik</small></span></button>`);

function foundHtml() {
  const { products, hidden, failed } = goods.found;
  const stores = [...new Set(products.map((p) => p.store))];
  if (!stores.includes(goods.store)) goods.store = stores.includes(selectedStore()) ? selectedStore() : stores[0] || "alle";
  const rows = products.map((p, i) => ({ p, i })).filter(({ p }) => p.store === goods.store);
  return `${byNameButton()}
    ${products.length && !goods.pick ? `<h3>Eller vælg en bestemt vare</h3>` : ""}
    ${stores.length > 1 ? `<div class="filters">${stores.map((s) => `<button data-good="store" data-store="${esc(s)}" class="${s === goods.store ? "on" : ""}">${esc(storeName(s))}</button>`).join("")}</div>` : ""}
    ${rows.map(({ p, i }) => `<div class="found-row"><button class="offer found" data-good="take" data-i="${i}">
      ${productPic(p.store, p, goodsIcon(p.name, p.category, "", p.drink))}
      <span class="what"><b>${esc(calm(p.title))}</b><small>${esc([p.brand, p.size].filter(Boolean).join(" · "))}</small>
        <span class="tags">${p.favourite ? favouriteChip : ""}${p.layers ? `<span class="chip">${p.layers}-lags</span>` : ""}${p.allergy ? `<span class="chip green">${esc(p.allergy)}</span>` : ""}
        ${p.gluten?.status === "uncertain" ? `<span class="chip yellow">${p.gluten.allergens?.length ? "tjek etiketten" : "tjek gluten"}</span>` : ""}${traceChip(p.gluten)}${declaredChip(p.gluten)}</span></span>
      <span class="price"><b>${kr(p.price)}</b>${p.offer_text ? `<small>${esc(p.offer_text)}</small>` : ""}</span></button>
      ${goods.pick ? "<span></span>" : `<button class="heart ${p.favourite ? "on" : ""}" data-good="heart" data-i="${i}" aria-pressed="${!!p.favourite}" aria-label="Favorit: ${esc(calm(p.title))}">${p.favourite ? "♥" : "♡"}</button>`}</div>`).join("")
      || `<p class="center muted">Ingen varer fundet.</p>`}
    ${hidden ? `<p class="muted small">${plural(hidden)} med ${ordinary() ? "jeres allergener" : `gluten${allergies().length ? " eller jeres allergener" : ""}`} er skjult.</p>` : ""}
    ${Object.entries(failed).map(([s, e]) => `<div class="note">${s ? `${esc(storeName(s))}: ` : ""}${esc(friendlyStoreError(e))}</div>`).join("")}`;
}

function goodSheet(id) {
  const g = goodsItems().find((x) => x.id === id);
  if (!g) return closeSheet();
  const known = (goods.list.regulars || []).find((r) => r.name.toLowerCase() === g.name.toLowerCase());
  const quotes = goodsHere() ? (state.comparison?.stores || []).filter((q) => q.ok) : [];
  const stores = state.profile.stores.map((s) => {
    const line = goodLine(quotes.find((q) => q.store === s), id);
    const p = ["ok", "tjek"].includes(line?.status) ? line.product : null;
    const text = p ? [p.brand, calm(p.name), p.size, kr(p.line_total)].filter(Boolean).join(" · ")
      : line?.note || (g.pins[s] ? calm(g.pins[s].name) : g.with_gluten ? "Ikke valgt her" : "Appen vælger, når priserne hentes");
    return `<div class="line"><div>${p ? productPic(s, p, goodsIcon(g.name), "s") : ""}<b>${esc(storeName(s))}</b><div class="p">${esc(text)}</div>
      ${line?.favourite_note ? `<div class="p">${esc(line.favourite_note)}</div>` : ""}
      ${choiceChip(line)}${p?.allergy ? `<span class="chip green">${esc(p.allergy)}</span>` : ""}
      ${line?.status === "tjek" && !isApproved(s, p) ? `<span class="chip yellow">tjek etiketten</span>` : ""}${declaredChip(line?.gluten)}${declarationHtml(p)}</div>
      ${g.with_gluten ? "" : `<button class="btn small" data-good="pick" data-id="${esc(id)}" data-store="${esc(s)}">Skift</button>`}</div>`;
  }).join("");
  openSheet(`<div id="good-sheet" data-id="${esc(id)}"><h2>${goodsIcon(g.name)}${esc(capital(g.name))}</h2>
    ${g.with_gluten ? `<div class="note">${withGlutenChip} I har selv valgt den. Den tæller ikke som godkendt.</div>` : ""}
    ${g.in_plan ? `<div class="note">Madplanen køber også ${esc(g.in_plan.name)} ${esc(lineAmount(g.in_plan.line))} til ${esc(g.in_plan.used_in.join(", "))}. Den her er ekstra.</div>` : ""}
    <h3>Vare i hver butik</h3>${stores}
    ${known ? `<label class="toggle" style="margin-top:10px"><span>Køb hver uge<small>Kommer selv på listen i hver ny madplan</small></span>
      <input type="checkbox" id="good-weekly" data-id="${esc(known.id)}" ${known.weekly ? "checked" : ""}></label>` : ""}
    <div class="spacer"></div><button class="btn danger" data-good="remove" data-id="${esc(id)}">Fjern fra listen</button></div>`);
}

/** Right after adding something that the plan buys too. */
function doubleSheet(g) {
  openSheet(`<h2>${esc(capital(g.name))} er allerede på listen</h2>
    <p class="muted">Madplanen køber ${esc(g.in_plan.name)} ${esc(lineAmount(g.in_plan.line))} til ${esc(g.in_plan.used_in.join(", "))}. Vil I have ${g.quantity} ekstra?</p>
    <div class="stack"><button class="btn primary" data-good="double-yes" data-id="${esc(g.id)}">Ja, køb ekstra</button>
      <button class="btn" data-good="double-no" data-id="${esc(g.id)}">Nej, det er nok</button></div>`);
}

/** In an offer's sheet: buy it. */
function offerBuyHtml(o) {
  if (!o.available || o.gluten?.status === "contains" && o.section !== "home") return "";
  return `<div class="spacer"></div><button class="btn primary" data-good="offer" data-store="${esc(o.store)}" data-id="${esc(o.id)}">
    ＋ Læg ${o.multi ? `${o.multi.count} stk.` : ""} i indkøbet</button>`;
}

// Actions ------------------------------------------------------------------------------------

async function addGood(name, quantity = 1, product = null, { query = null, withGluten = false, drink = null } = {}) {
  await changeGoods("/groceries", { method: "POST", body: { name, quantity, product, query, with_gluten: withGluten, drink, plan_id: state.plan?.id ?? null } });
  const added = goodsItems().find((g) => g.name.toLowerCase() === name.trim().replace(/\s+/g, " ").slice(0, 60).toLowerCase());
  if (goodsHere() && added?.in_plan && !added.double_ok) return doubleSheet(added);
  toast(`${capital(name)}${withGluten ? " (med gluten)" : ""} er på listen${goodsHere() ? "" : " til næste madplan"} ✓`);
  redrawPicker();
}

const patchGood = (id, change) => changeGoods(`/groceries/${encodeURIComponent(id)}`, { method: "PATCH", body: { plan_id: state.plan?.id ?? null, ...change } });
const removeGood = (id) => changeGoods(`/groceries/${encodeURIComponent(id)}${goodsQuery()}`, { method: "DELETE" });

/** Off the list at once. "Fortryd" puts back the same product and number. */
async function takeOff(item) {
  const path = `/groceries/${encodeURIComponent(item.id)}/restore${goodsQuery()}`;
  await removeGood(item.id);
  redrawPicker();
  toast(`${capital(item.name)} er fjernet`, false, { text: "Fortryd", run: () => changeGoods(path, { method: "POST" }).then(redrawPicker, () => {}) });
}

async function afterDouble() {
  if (!$("#order-sheet")) return closeSheet();
  if (goods.pricing) await busy("Henter priser…", () => goods.pricing.promise);
  orderSheet();
}

/** The exact product, with what the store writes on it: "glutenfri" may stand in the size. */
const chosenGood = ({ store, id, name, size, brand }) => ({ store, id, name, size: size?.slice(0, 200), brand: brand?.slice(0, 200) });

async function onGood(el) {
  const { good: action, id } = el.dataset;
  const item = goodsItems().find((g) => g.id === id);
  switch (action) {
    case "add": return addSheet();
    case "open": return goodSheet(id);
    case "more":
      if (!item) return; // taken off meanwhile
      if (item.quantity >= 20) return toast("Højst 20 stk.", true);
      await patchGood(id, { quantity: item.quantity + 1, was: item.quantity });
      return redrawPicker();
    case "less":
      if (!item) return;
      if (item.quantity === 1) return await takeOff(item);
      await patchGood(id, { quantity: item.quantity - 1, was: item.quantity });
      return redrawPicker();
    case "remove":
      if ($("#good-sheet")) closeSheet();
      return item && await takeOff(item);
    case "tile": {
      const { name } = el.dataset;
      const on = onList(name);
      if (on) return await takeOff(on);
      return await addGood(name, (goods.list?.regulars || []).find((r) => r.name.toLowerCase() === name.toLowerCase())?.quantity || 1);
    }
    case "drink": {
      const o = goods.drinks.answer.products.find((x) => x.store === el.dataset.store && x.id === id);
      const on = drinkOnList(o);
      if (on) return await takeOff(on);
      if (state.plan && selectedQuote()?.store === o.store) pickStore(o.store); // a new price must not move them
      return await addGood(o.good, 1, { ...chosenGood(o), category: o.category || o.aisle }, { query: o.query, withGluten: beerWithGluten(), drink: o.drink });
    }
    case "instead": return await takeInstead(el.dataset);
    case "drink-store": goods.drinks.store = el.dataset.store; return redrawGoods();
    case "drink-unlock":
      if (await unlockStores()) { goods.drinks.key = null; redrawGoods(); }
      return;
    case "beer-gluten": goods.drinks.gluten = !goods.drinks.gluten; return redrawGoods();
    case "drinks-more": goods.drinks.all = !goods.drinks.all; return redrawGoods();
    case "again": {
      const r = goods.list.regulars.find((x) => x.id === id);
      return await addGood(r.name, r.quantity);
    }
    case "later":
      await api(`/groceries/regulars/${encodeURIComponent(id)}`, { method: "PUT", body: { later: true } });
      await loadGoods();
      return toast("Appen spørger igen om en uge");
    case "heart": {
      const p = goods.found.products[Number(el.dataset.i)];
      if (p.favourite) await removeFavourite(p.favourite);
      else {
        const { store, id: pid, name, brand, size } = p;
        await addFavourite({ good: goods.query, product: { store, id: pid, name, brand, size } });
      }
      toast(p.favourite ? "Ikke længere favorit" : `Favorit ♥ Vælges først, når I køber ${favourites().at(-1).good}`);
      return await searchGoods();
    }
    case "unfavourite": await removeFavourite(id); return toast("Fjernet fra favoritterne");
    case "forget": {
      const r = goods.list.regulars.find((x) => x.id === id);
      const path = `/groceries/regulars/${encodeURIComponent(id)}`;
      const again = async () => { await loadGoods(); redrawPicker(); };
      await api(path, { method: "DELETE" });
      await again();
      return toast(`${capital(r.name)} er væk fra "Køb igen"`, false, { text: "Fortryd",
        run: () => api(`${path}/restore`, { method: "POST" }).then(again).catch((err) => err.status !== 401 && toast(err.message, true)) });
    }
    case "name": return await addGood(el.dataset.name);
    case "search": if (await unlockStores()) searchGoods(); return;
    case "jump": $(`#good-group-${el.dataset.i}`)?.scrollIntoView({ behavior: "smooth" }); return;
    case "offers-more": goods.allOffers = !goods.allOffers; return redrawGoods();
    case "store": goods.store = el.dataset.store; $("#goods-found").innerHTML = foundHtml(); return;
    case "pick":
      if (!(await unlockStores())) return;
      return addSheet({ id, store: el.dataset.store, query: item.query });
    case "take": {
      const p = goods.found.products[Number(el.dataset.i)];
      const product = chosenGood(p);
      if (!goods.pick) return await addGood(goods.query, 1, product, { drink: p.drink });
      goods.pick.product = p;
      return askRemember(p);
    }
    case "swap": {
      if (!(await unlockStores())) return;
      const { store, line } = el.dataset;
      return addSheet(id ? { id, store, query: item.query } : { line, store, query: lineName(line) });
    }
    case "swap-yes": return await swapTo(goods.pick.product, !!el.dataset.remember);
    case "swap-back": return await swapTo(null);
    case "swap-again":
      $("#swap-now").hidden = $("#goods-form").hidden = false;
      $("#goods-found").innerHTML = foundHtml();
      return;
    case "double-yes": await patchGood(id, { double_ok: true }); return await afterDouble();
    case "double-no": await removeGood(id); return await afterDouble();
    case "offer": {
      const o = knownOffers().find((x) => x.store === el.dataset.store && x.id === id);
      closeSheet();
      // The offer is from the store they look at, so a new price must not move them to another.
      if (state.plan && selectedQuote()?.store === o.store) pickStore(o.store);
      // Under the name they know it by, so "mælk" is one thing to remember.
      const name = o.favourite || o.regular ? o.good : o.title;
      return await addGood(name.slice(0, 60), o.multi?.count || 1, chosenGood(o), { drink: o.drink });
    }
  }
}

// Two quick taps must not add twice, but every tap on − and + counts, one after the other.
let goodRun = null;
document.addEventListener("click", async (e) => {
  const el = e.target.closest("[data-good]");
  if (!el || goodRun && !["more", "less"].includes(el.dataset.good)) return;
  const before = goodRun;
  const run = goodRun = (async () => {
    await before;
    try {
      await onGood(el);
    } catch (err) {
      if (err?.status === undefined) toast(String(err?.message || err), true);
    }
  })();
  await run;
  if (goodRun === run) goodRun = null;
});
document.addEventListener("toggle", (e) => { // does not bubble, so it is caught on the way down
  const name = e.target.dataset?.section;
  if (!name || goods.open[name] === e.target.open) return;
  goods.open[name] = e.target.open;
  localStorage.setItem("madplan.sektioner", JSON.stringify(goods.open));
  if (name === "drinks") redrawGoods(); // it is empty until it is opened
}, true);
document.addEventListener("change", (e) => {
  if (e.target.name !== "drink") return;
  Object.assign(goods.drinks, { group: e.target.value, gluten: false });
  loadDrinks();
});
document.addEventListener("submit", async (e) => {
  if (e.target.id !== "goods-form") return;
  e.preventDefault();
  if (await unlockStores()) searchGoods();
});
document.addEventListener("change", async (e) => {
  if (e.target.id !== "paper-rule") return;
  const on = e.target.checked;
  try {
    if (on) await addFavourite(PAPER_RULE);
    else await removeFavourite(paperRule().id);
    toast(on ? "Toiletpapir er altid 3-lags ✓" : "Alt toiletpapir må vælges");
  } catch (err) {
    e.target.checked = !on;
    if (err.status !== 401) toast(err.message, true);
  }
});
document.addEventListener("change", async (e) => {
  if (e.target.id !== "good-weekly") return;
  const weekly = e.target.checked;
  try {
    await api(`/groceries/regulars/${encodeURIComponent(e.target.dataset.id)}`, { method: "PUT", body: { weekly } });
    toast(weekly ? "Kommer med i hver ny madplan ✓" : "Købes ikke længere hver uge");
    await loadGoods();
  } catch (err) {
    e.target.checked = !weekly;
    if (err.status !== 401) toast(err.message, true);
  }
});
