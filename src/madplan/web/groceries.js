// Everyday goods beside the meal plan: milk, coffee, toilet paper ... Loaded before app.js, whose
// helpers (state, api, esc, openSheet ...) are used here only after both are loaded.
"use strict";

const goods = {
  list: null, // the server's answer: items, regulars, plan_id ...
  shown: undefined, // the plan it was asked for
  found: null, // the last search
  query: "",
  pick: null, // {id, store}: the line they are choosing another product for
  pricing: null, // the price look that is running
  open: { daily: true, cart: false }, // the sections that are folded out
};
try { Object.assign(goods.open, JSON.parse(localStorage.getItem("madplan.sektioner") || "{}")); } catch { /* not ours */ }

const PAPER_RULE = { good: "toiletpapir", needs: ["3-lags"], only: true };
const wished = () => state.profile?.favourite_products || [];
const favourites = () => wished().filter((f) => !f.only);
const paperRule = () => wished().find((f) => f.only && f.good === PAPER_RULE.good && f.needs.includes("3-lags"));
/** The mark on goods whose label must be read. Change the words here, and only here. With another
 * allergen than gluten, or in a household that eats gluten, it must not say gluten. */
const checkWords = (allergens) => (allergens?.length || ordinary() ? "Tjek etiketten" : "Gluten tjek");
/** `why`: shown at a tap. Without it the mark is plain text, for places that are a button already. */
function checkMark(allergens, why = "") {
  const words = `⚠️ ${checkWords(allergens)}`;
  return why
    ? `<button type="button" class="chip yellow" data-why="${esc(why)}" aria-label="${checkWords(allergens)}: se hvorfor">${words} ›</button>`
    : `<span class="chip yellow">${words}</span>`;
}
const lineCheck = (l) => checkMark(l.gluten?.allergens, glutenReason(l.gluten) || l.note || "Tjek etiketten, før varen bruges.");
document.addEventListener("click", (e) => {
  const mark = e.target.closest("[data-why]");
  if (!mark) return;
  e.preventDefault(); // it can stand in a label with a tick box
  toast(mark.dataset.why, false, { text: "OK", run() {} });
});
const withGlutenChip = `<span class="chip red">med gluten</span>`;
/** Bought in spite of the warning, this time only. */
const anywayChip = (l) => (!l?.anyway ? "" : `<span class="chip red">${l.gluten?.status !== "contains" ? "ikke tjekket"
  : `med ${esc(l.gluten.allergens?.length ? listed(l.gluten.allergens) : "gluten")}`}</span>`);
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
  goods.taken = (goods.taken || 0) + 1;
  goods.list = list;
  goods.shown = state.plan?.id;
}

async function loadGoods() {
  if (state.offline || !state.me) return;
  const taken = goods.taken;
  try {
    const list = await api(`/groceries${goodsQuery()}`);
    if (goods.taken !== taken) return; // changed meanwhile: that answer is the newer one
    takeGoods(list);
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
  const same = at?.dataset.good && ["good", "id", "name", "store", "key"].filter((k) => at.dataset[k])
    .map((k) => `[data-${k}="${CSS.escape(at.dataset[k])}"]`).join("");
  const typed = at?.dataset.menuQ && [at.id, at.selectionStart, at.selectionEnd];
  el.innerHTML = html;
  if (same) el.querySelector(same)?.focus({ preventScroll: true });
  if (typed) {
    const field = document.getElementById(typed[0]);
    field?.focus({ preventScroll: true });
    field?.setSelectionRange(typed[1], typed[2]);
  }
}

function redrawGoods() {
  if (state.tab !== "indkob") return;
  const el = $("#goods");
  if (el) redrawIn(el, goodsHtml());
  const list = $("#goods-list");
  if (list) list.innerHTML = goodsTicks(state.plan);
  const cart = $("#plain-cart");
  if (cart && state.plan?.emptied) return void renderShop(); // the first good, or the last one gone
  if (cart && state.plan) { keepSearchField(() => { cart.innerHTML = plainCart(state.plan); }); showTicks(); }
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
  if (line?.anyway) chips.push(anywayChip(line));
  if (choiceChip(line)) chips.push(choiceChip(line));
  if (line?.favourite_note) chips.push(`<span class="chip yellow">ikke jeres valg</span>`);
  if (g.in_plan) chips.push(`<span class="chip ${g.double_ok ? "" : "yellow"}">også i madplanen: ${esc(lineAmount(g.in_plan.line))}</span>`);
  if (line?.status === "tjek" && !isApproved(selectedQuote().store, line.product)) chips.push(lineCheck(line));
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
  // Before the prices are there: the product they chose themselves in this store.
  const store = p ? selectedQuote().store : shopStore();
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

function goodsHtml() {
  if (state.offline) return "";
  const items = goodsItems();
  const later = goods.list && !goodsHere();
  const when = later && goods.list.week_start ? `uge ${isoWeek(goods.list.week_start)}` : "jeres næste madplan";
  return `${menusHtml()}
    <details class="card goods" data-section="daily" ${goods.open.daily ? "open" : ""}>
      <summary><span>Tilføjet af jer${items.length ? ` <span class="chip">${items.length} på listen</span>` : ""}</span></summary>
      ${later ? `<p class="muted small">${state.plan ? "Denne uge er købt eller slut. " : ""}Varer her kommer med i ${esc(when)}.</p>` : ""}
      ${items.map(goodRow).join("") || `<p class="muted small">Intet endnu.</p>`}
    </details>`;
}

// Favourites --------------------------------------------------------------------------------------

/** Lines in the shopping where what they chose could not be used, and what is bought instead. */
function favouritesMissing(quote) {
  const lines = (quote?.lines || []).filter((l) => l.favourite_note);
  return lines.length ? `<h3>Ikke jeres valg</h3>
    <div class="card">${lines.map((l) => `<div class="line"><div>${goodsIcon(lineName(l.item), "", "s")}${esc(capital(lineName(l.item)))}
      <div class="p">${esc(l.favourite_note)} ${["ok", "tjek"].includes(l.status) && l.product
        ? `I stedet: ${esc([l.product.brand, calm(l.product.name)].filter(Boolean).join(" "))}, ${kr(l.product.line_total)}.` : "Der er ikke valgt en anden."}</div></div><div class="line-side">${doubtButton(quote.store, l)}${swapButton(quote.store, l)}</div></div>`).join("")}</div>` : "";
}

/** The product they chose was stopped: why, and what they want to do. */
const doubtButton = (store, l) => (!l?.refused || state.offline || state.plan?.purchase ? ""
  : `<button class="btn small" data-good="doubt" data-store="${esc(store)}" data-line="${esc(l.item)}" ${l.grocery ? `data-id="${esc(l.grocery)}"` : ""}>Se hvorfor</button>`);

function doubtSheet(p) {
  goods.doubt = p;
  const onlyGluten = !p.allergens?.length;
  openSheet(`<div id="doubt-sheet"><h2>Passer den til jer?</h2>
    <b>${esc(calm(p.name))}</b><p class="muted small">${esc([storeName(goods.pick.store), p.brand, p.size].filter(Boolean).join(" · "))}</p>
    <div class="note red">⚠️ ${esc(p.reason)}</div>
    <h3>Varedeklaration</h3><p class="small">${p.declaration ? esc(p.declaration) : "Butikken viser ingen. Se på pakken."}</p>
    <div id="doubt-buttons" class="stack">${onlyGluten ? `<button class="btn" data-good="doubt-free">Marker som glutenfri</button>` : ""}
      <button class="btn" data-good="doubt-anyway">Tilføj alligevel</button>
      <button class="btn primary" data-good="doubt-other">Vælg en anden</button></div>
    <p class="muted small">"Tilføj alligevel" gælder kun denne gang.${onlyGluten ? " En markering huskes, til ingredienserne ændres. Den kan fjernes under Indstillinger." : ""}</p></div>`);
}

/** All of these are judged to have gluten, and a mark is remembered: always ask once more. */
function doubtAgain() {
  const p = goods.doubt;
  const ask = p.names ? `<b>Varedeklarationen nævner ${esc(p.names)}.</b> Er I helt sikre på, at varen er glutenfri?`
    : p.declaration ? "Er I helt sikre på, at varen er glutenfri?"
    : "<b>Butikken viser ingen varedeklaration.</b> Har I læst på pakken, at varen er glutenfri?";
  $("#doubt-buttons").innerHTML = `<div class="note red">${ask}</div>
    <button class="btn danger" data-good="doubt-sure">Ja, den er glutenfri</button>
    <button class="btn primary" data-good="doubt-back">Tilbage</button>`;
}

async function markFree() {
  const p = goods.doubt;
  await busy("Gemmer…", async () => {
    takeChecked(await api("/profile/approved-products", { method: "POST", body: { store: goods.pick.store, product_id: p.id, name: p.name,
      brand: p.brand, known_gluten: p.names || null, despite: !!p.names, declaration: p.declaration || null } }));
  });
  if (await swapTo({ ...p, store: goods.pick.store })) toast("Markeret som glutenfri. Appen husker varen.");
}

/** Under Indstillinger. */
/** ``short``: in the guide, where a new household has none, and the step says what they are. */
function favouritesHtml(short = false) {
  const list = favourites();
  const other = wished().filter((f) => f.only && f !== paperRule());
  const row = (f) => `<div class="line"><div>${goodsIcon(f.good, "", "s")}${esc(f.name)}
    ${f.heart ? "" : `<div class="p">Når I køber ${esc(f.good)}${f.only ? ", aldrig andet" : ""}</div>`}
    ${Object.entries(f.pins).map(([s, p]) => `<div class="p">${esc(storeName(s))}: ${esc(calm(p.name))}</div>`).join("")}</div>
    <button class="btn small" data-good="unfavourite" data-id="${esc(f.id)}" aria-label="Fjern ${esc(f.name)}">Fjern</button></div>`;
  return `<div class="card"><label class="toggle"><span>Vis "Sødt og salt"<small>Slik, chips, is og kager. Slået fra foreslår appen dem ikke, men I kan stadig søge</small></span>
      <input type="checkbox" id="show-treats" ${state.profile.hide_treats ? "" : "checked"}></label>
      <label class="toggle"><span>Vælg øko<small>Når butikken har det, undtagen når den almindelige er på tilbud. Slået fra vælges altid den billigste</small></span>
      <input type="checkbox" id="want-organic" ${state.profile.organic ? "checked" : ""}></label></div>
    ${short ? "" : "<h3>Faste favoritter</h3>"}
    <div class="card">
      ${[...list, ...other].map(row).join("") || (short ? "" : `<p class="muted small">Ingen endnu.</p>`)}
      ${short ? "" : `<p class="muted small">Appen vælger favoritten først, også når andet er på tilbud. Er den udsolgt, tager den en anden og siger til. Tryk på Skift eller ♡ ved en vare under Indkøb. Gluten og allergier tjekkes stadig.</p>`}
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
  state.comparisonLoaded = false; // the server knows whether the prices still hold
  await loadGoods();
  await loadComparison();
  priceGoods(); // not awaited
  if (state.tab === "indkob") renderShop();
  if (state.tab === "os" || guide.kind) renderSettings();
  if (!guide.kind) renderCta();
}

const addFavourite = (body) => changeFavourites("", { method: "POST", body });
const removeFavourite = (id) => changeFavourites(`/${encodeURIComponent(id)}`, { method: "DELETE" });

const onList = (name) => goodsItems().find((g) => g.name.toLowerCase() === name.toLowerCase());

/** The goods on the list they tick off in the store. */
function goodsTicks(plan, store = shopStore()) {
  if (!goodsHere() || !plan || !goodsItems().length) return "";
  return `<h3>Daglivarer</h3><div class="card">${goodsLines(tickedItems(plan.id), store)}</div>`;
}
function goodsLine(g, ticked, store) {
    const key = `daglig:${g.id}`;
    const warn = g.with_gluten ? "" : g.gluten?.status === "contains" ? "skal være glutenfri" : "";
    const check = !g.with_gluten && g.gluten?.status === "uncertain" ? ` ${checkMark(g.gluten.allergens, glutenReason(g.gluten))}` : "";
    return `<label class="line buy" ${lineWords(g.name)}><span><input type="checkbox" data-buy="${esc(key)}" data-n="${g.quantity}" ${ticked.has(key) ? "checked" : ""}>
      ${goodsIcon(g.name, "", "s")}${esc(capital(g.name))}${g.with_gluten ? ` ${withGlutenChip}` : ""}${warn ? ` <span class="chip yellow">${warn}</span>` : ""}${check}${g.in_plan ? ` <span class="chip">også i madplanen</span>` : ""}
      ${g.pins[store] ? `<small class="made">${esc(calm(g.pins[store].name))}</small>` : ""}</span><span class="muted small">${g.quantity > 1 ? `${g.quantity} stk` : ""}</span></label>`;
}
const goodsLines = (ticked, store) => goodsItems().map((g) => goodsLine(g, ticked, store)).join("");

const goodsText = (done) => (goodsHere() ? goodsItems().filter((g) => !done.has(`daglig:${g.id}`)).map((g) => `${capital(g.name)}${g.quantity > 1 ? ` ${g.quantity} stk` : ""}`) : []);

function doublesHtml() {
  const list = openDoubles();
  return list.length ? `<h3>Købes også til madplanen</h3>
    <div class="card" style="box-shadow:none;background:var(--bg)">${list.map((g) => `<div class="check">
      <div>${goodsIcon(g.name, "", "s")}<b>${esc(capital(g.name))}</b> <span class="muted small">${g.quantity > 1 ? `${g.quantity} stk. ` : ""}ekstra</span></div>
      <div class="muted small">Madplanen køber ${esc(g.in_plan.name)} ${esc(lineAmount(g.in_plan.line))}.</div>
      <div class="btns"><button class="btn small primary" data-good="double-yes" data-id="${esc(g.id)}">Køb ekstra</button>
        <button class="btn small danger" data-good="double-no" data-id="${esc(g.id)}">Fjern den ekstra</button></div></div>`).join("")}</div>` : "";
}

// Øko ----------------------------------------------------------------------------------------

/** The cart with and without øko: {key: the cart it is for, answer}. */
const organic = { key: "", answer: null, asking: "" };
const organicKey = (q) => [state.plan?.id, q.store, q.total, ...q.lines.map((l) => l.product?.id || "")].join("|");

async function loadOrganic(quote) {
  if (!quote || state.offline || state.plan?.purchase || !quote.lines.length) return;
  const key = organicKey(quote);
  if (organic.key === key || organic.asking === key) return;
  organic.asking = key;
  try {
    const answer = await api(`/plans/${state.plan.id}/organic?store=${encodeURIComponent(quote.store)}`);
    if (organic.asking !== key) return; // changed meanwhile
    Object.assign(organic, { key, answer });
  } catch { return; } finally { if (organic.asking === key) organic.asking = ""; }
  if ($("#organic")) $("#organic").innerHTML = organicHtml(selectedQuote());
  document.querySelectorAll("[data-organic]").forEach((el) => {
    el.innerHTML = organicButton(selectedQuote()?.lines.find((l) => l.item === el.dataset.organic));
  });
}

const organicNow = (quote) => (quote && organic.key === organicKey(quote) ? organic.answer : null);

/** One folded line with what øko costs extra. Unfolded: the goods that change, and the switch. */
function organicHtml(quote) {
  const o = organicNow(quote);
  if (!o || !o.lines.some((l) => l.other || l.organic)) return "";
  const left = (yes) => o.lines.some((l) => l.organic !== yes && l.other);
  const button = (yes, text) => `<button data-good="organic" data-on="${yes ? 1 : ""}" class="${left(yes) ? "" : "on"}" aria-pressed="${!left(yes)}">${text}</button>`;
  const more = (n) => `${n < 0 ? "−" : "+"}${kr(Math.abs(n))}`;
  const rows = o.lines.filter((l) => l.other).map((l) => {
    const now = quote.lines.find((x) => x.item === l.item)?.product;
    if (!now) return "";
    const [plain, eco] = l.organic ? [l.other, now] : [now, l.other];
    return `<div class="line"><div><span class="muted small">${esc(calm(plain.name))}</span><br>→ ${esc(calm(eco.name))}</div>
      <b class="price">${more(Number(eco.line_total) - Number(plain.line_total))}</b></div>`;
  }).join("");
  return `<details class="card organic-box" data-section="organic" ${goods.open.organic ? "open" : ""}>
    <summary><span class="oeko" aria-hidden="true">Ø</span><span class="organic-name">Økologi</span><b>ca. ${more(Number(o.with_organic) - Number(o.without))}</b></summary>
    <div class="organic" role="group" aria-label="Med eller uden øko">${button(false, "Uden øko")}${button(true, "Med øko")}</div>
    ${rows}</details>`;
}

/** They want øko, but the ordinary one is on offer. */
function organicButton(l) {
  const other = l && state.profile?.organic && organicNow(selectedQuote())?.lines.find((x) => x.item === l.item && !x.organic)?.other;
  return other ? `<button class="btn small" data-good="organic-one" data-line="${esc(l.item)}">Øko ${kr(other.line_total)}</button>` : "";
}

async function switchOrganic(on) {
  const quote = selectedQuote();
  const o = organicNow(quote);
  if (!o) return;
  if (o.lines.some((l) => l.organic !== on && l.other)) {
    const res = await busy(on ? "Skifter til øko…" : "Skifter tilbage…", () => api(`/plans/${state.plan.id}/organic`, { method: "POST", body: { store: quote.store, organic: on } }));
    takeGoods(res.groceries);
    state.comparison = res.comparison;
    await loadOrder(); // a filled cart may be out of date now
    await renderShop();
    renderCta();
    toast(on ? "Skiftet til øko" : "Skiftet til almindelige varer");
  }
  if (on && o.missing.length) organicMissing(quote.store, o.missing);
}

function organicMissing(store, lines) {
  openSheet(`<div id="organic-missing"><h2>Ingen øko fundet</h2>
    <p class="muted small">Søg selv hos ${esc(storeName(store))}, eller behold varen.</p>
    ${lines.map((l) => `<div class="line"><div>${goodsIcon(lineName(l.item), "", "s")}${esc(calm(l.name))}</div>
      <button class="btn small" data-good="organic-find" data-store="${esc(store)}" data-line="${esc(l.item)}" ${l.grocery ? `data-id="${esc(l.grocery)}"` : ""} aria-label="Søg efter øko ${esc(calm(l.name))}">Søg</button></div>`).join("")}</div>`);
}

// Sheets -------------------------------------------------------------------------------------

/** Another product for a line. Adding a new one is the search in products.js. */
function swapSheet(pick) {
  Object.assign(goods, { pick, found: null, query: pick.query });
  openSheet(`<h2>Skift ${esc(pick.query)} hos ${esc(storeName(pick.store))}</h2>
    <div id="swap-now">${swapNow(pick)}</div>
    <form id="goods-form" class="addrow"><input type="search" id="goods-q" maxlength="60" enterkeyhint="search" autocomplete="off"
      aria-label="Søg efter en vare" placeholder="Fx kaffe eller toiletpapir" value="${esc(goods.query)}">
      <button class="btn small primary" type="submit">Søg</button></form>
    <div id="goods-found" aria-live="polite"></div>`);
  searchGoods();
}

/** The line in the saved prices that they want another product for. */
const pickLine = ({ id, line, store }) => (goodsHere() || line ? (state.comparison?.stores.find((q) => q.store === store)?.lines
  || (dishGoods.store === store ? dishGoods.lines : [])).find((l) => (id ? l.grocery === id : l.item === line)) : null);

/** What is bought now, and a way back when they chose it themselves. */
function swapNow(pick) {
  const line = pickLine(pick);
  const p = ["ok", "tjek"].includes(line?.status) ? line.product : null;
  const item = pick.id && goodsItems().find((g) => g.id === pick.id);
  const own = line?.picked || !!item?.pins[pick.store];
  if (!p && !own) return "";
  return `<div class="line"><div>${p ? `${productPic(pick.store, p, goodsIcon(p.name, p.category || ""), "s")}<b>${esc(calm(p.name))}</b> ${own ? pickedChip : choiceChip(line)}
      <div class="p">${esc(["Valgt nu", p.brand, p.size, kr(p.line_total)].filter(Boolean).join(" · "))}</div>${declarationHtml(p, pick.store)}` : `<b>${esc(calm(item.pins[pick.store].name))}</b> ${pickedChip}`}</div>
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
      ${p.gluten?.status === "uncertain" ? checkMark(p.gluten.allergens, glutenReason(p.gluten)) : ""}
      <div class="p">${esc([p.brand, shownSize(p.size), kr(p.price)].filter(Boolean).join(" · "))}</div>${declarationHtml(p)}</div>
    <button class="btn small primary" data-good="instead" data-key="${esc(key)}" data-i="${i}" aria-label="Køb ${esc(calm(p.title))} i stedet">Tag den</button></div>`).join("");
}
const insteadHtml = (store, l) => { const key = insteadKey(store, l); return `<div class="instead" data-instead="${esc(key)}">${insteadRows(key)}</div>`; };

async function takeInstead({ key, i }) {
  const p = instead.get(key)[Number(i)];
  const line = state.comparison?.stores.find((q) => q.store === p.store)?.lines.find((l) => insteadKey(p.store, l) === key);
  if (!line) return toast("Listen er ændret. Prøv igen.", true);
  goods.pick = { id: line.grocery || null, line: line.item, store: p.store, query: lineName(line.item) };
  try {
    if (!(await swapTo(p))) return;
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
    ${declarationHtml(p)}
    ${p.gluten?.status === "uncertain" ? `<div class="note">Den skal godkendes på etiketten, før den kommer i kurven.</div>` : ""}
    <h3>Skal appen huske det?</h3>
    <div class="stack"><button class="btn primary" data-good="swap-yes" data-remember="1">♥ Ja, vælg den altid</button>
      <button class="btn" data-good="swap-yes">Nej, kun denne gang</button>
      <button class="btn ghost" data-good="swap-again">Tilbage</button></div>
    <p class="muted small">Husker I den, vælges den først til ${esc(query)} hos ${esc(storeName(store))}, også når andet er på tilbud. Er den udsolgt, tager appen en anden, der passer til jer, og siger til.</p>`;
  $(".sheet-box").scrollTop = 0;
}

/** `product` null: the app chooses again. `anyway`: in spite of the warning, this time only. */
async function swapTo(product, remember = false, anyway = false) {
  const { id, line, store, query, back } = goods.pick;
  if (!(await unlockStores())) return;
  if (goods.pricing) await busy("Henter priser…", () => goods.pricing.promise);
  let res;
  try {
    res = await busy(product ? "Tjekker varen i butikken…" : "Finder en vare…", () => api("/picks", { method: "POST", unlocked: true,
    body: { plan_id: state.plan?.id ?? null, line: id ? null : line, grocery: id || null, store, product: product && chosenGood(product), remember, anyway } }));
  } catch (err) {
    if (!err.refused) throw err;
    doubtSheet(err.refused);
    return false;
  }
  takeFavourites(res.favourite_products);
  takeGoods(res.groceries);
  if (res.comparison) state.comparison = res.comparison;
  closeSheet();
  await loadOrder(); // a filled cart may be out of date now
  if (state.tab === "indkob") await renderShop();
  drawShelf(); // chosen from the search
  renderCta();
  if (back) await back();
  toast(!product ? "Appen vælger selv igen" : anyway ? "Tilføjet, kun denne gang" : remember ? `Husket ♥ Vælges først til ${query}` : "Skiftet, kun denne gang ✓");
  return true;
}

let searchNo = 0;
async function searchGoods() {
  const q = $("#goods-q").value.trim();
  if (q.length < 2) return toast("Skriv mindst to bogstaver", true);
  goods.query = q;
  goods.found = null;
  const no = ++searchNo;
  const store = goods.pick.store;
  $("#goods-found").innerHTML = `<div class="center"><div class="spinner"></div><p class="muted">Søger hos ${esc(storeName(store))}…</p></div>`;
  let found;
  try {
    found = await api(`/groceries/search?q=${encodeURIComponent(q)}&store=${encodeURIComponent(store)}`, { unlocked: true });
  } catch (err) {
    if (err.status === 401) return;
    found = { products: [], hidden: 0, failed: { "": err.message } };
  }
  if (no !== searchNo || !$("#goods-found")) return; // closed, or a newer search
  goods.found = found;
  $("#goods-found").innerHTML = foundHtml();
}

function foundHtml() {
  const { products, hidden, failed } = goods.found;
  return `${products.map((p, i) => `<div class="found-row"><button class="offer found" data-good="take" data-i="${i}">
      ${productPic(p.store, p, goodsIcon(p.name, p.category, "", p.drink))}
      <span class="what"><b>${esc(calm(p.title))}</b><small>${esc([p.brand, p.size].filter(Boolean).join(" · "))}</small>
        <span class="tags">${p.favourite ? favouriteChip : ""}${p.layers ? `<span class="chip">${p.layers}-lags</span>` : ""}${p.allergy ? `<span class="chip green">${esc(p.allergy)}</span>` : ""}
        ${p.gluten?.status === "uncertain" ? checkMark(p.gluten.allergens) : ""}${traceChip(p.gluten)}</span></span>
      <span class="price"><b>${kr(p.price)}</b>${p.offer_text ? `<small>${esc(p.offer_text)}</small>` : ""}</span></button>
      <span></span></div>`).join("")
      || `<p class="center muted">Ingen varer fundet.</p>`}
    ${hidden ? `<p class="muted small">${plural(hidden)} med ${ordinary() ? "jeres allergener" : `gluten${allergies().length ? " eller jeres allergener" : ""}`} er skjult.</p>` : ""}
    ${Object.entries(failed).map(([s, e]) => `<div class="note">${s ? `${esc(storeName(s))}: ` : ""}${esc(friendlyStoreError(e))}</div>`).join("")}`;
}

function goodSheet(id) {
  const g = goodsItems().find((x) => x.id === id);
  if (!g) return closeSheet();
  const known = (goods.list.regulars || []).find((r) => r.name.toLowerCase() === g.name.toLowerCase());
  const quotes = goodsHere() ? (state.comparison?.stores || []).filter((q) => q.ok) : [];
  const s = shopStore();
  const inStore = () => {
    const line = goodLine(quotes.find((q) => q.store === s), id);
    const p = ["ok", "tjek"].includes(line?.status) ? line.product : null;
    const text = p ? [p.brand, calm(p.name), p.size, kr(p.line_total)].filter(Boolean).join(" · ")
      : line?.note || (g.pins[s] ? calm(g.pins[s].name) : g.with_gluten ? "Ikke valgt her" : "Appen vælger, når priserne hentes");
    return `<div class="line"><div>${p ? productPic(s, p, goodsIcon(g.name), "s") : ""}<b>${esc(storeName(s))}</b><div class="p">${esc(text)}</div>
      ${line?.favourite_note ? `<div class="p">${esc(line.favourite_note)}</div>` : ""}
      ${doubtButton(s, line)}${anywayChip(line)}${choiceChip(line)}${p?.allergy ? `<span class="chip green">${esc(p.allergy)}</span>` : ""}
      ${line?.status === "tjek" && !isApproved(s, p) ? lineCheck(line) : ""}${declarationHtml(p, s)}</div>
      ${g.with_gluten ? "" : `<button class="btn small" data-good="pick" data-id="${esc(id)}" data-store="${esc(s)}">Skift</button>`}</div>`;
  };
  openSheet(`<div id="good-sheet" data-id="${esc(id)}"><h2>${goodsIcon(g.name)}${esc(capital(g.name))}</h2>
    ${g.with_gluten ? `<div class="note">${withGlutenChip} I har selv valgt den. Den tæller ikke som godkendt.</div>` : ""}
    ${g.in_plan ? `<div class="note">Madplanen køber også ${esc(g.in_plan.name)} ${esc(lineAmount(g.in_plan.line))} til ${esc(g.in_plan.used_in.join(", "))}. Den her er ekstra.</div>` : ""}
    ${inStore()}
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
  const here = o.store === shopStore();
  return `<div class="spacer"></div>${here ? "" : `<div class="note">I handler hos ${esc(storeName(shopStore()))}. Vælger I tilbuddet, flytter hele indkøbet til ${esc(storeName(o.store))}.</div>`}
    <button class="btn primary" data-good="offer" data-store="${esc(o.store)}" data-id="${esc(o.id)}">
    ${here ? `＋ Læg ${o.multi ? `${o.multi.count} stk.` : ""} i indkøbet` : `Flyt indkøbet, og tilføj ${o.multi ? `${o.multi.count} stk.` : "varen"}`}</button>`;
}

// Actions ------------------------------------------------------------------------------------

async function addGood(name, quantity = 1, product = null, { query = null, withGluten = false, drink = null, apart = false } = {}) {
  await changeGoods("/groceries", { method: "POST", body: { name, quantity, product, query, with_gluten: withGluten, drink, apart, plan_id: state.plan?.id ?? null } });
  const added = goodsItems().find((g) => g.name.toLowerCase() === name.trim().replace(/\s+/g, " ").slice(0, 60).toLowerCase());
  if (goodsHere() && added?.in_plan && !added.double_ok) return doubleSheet(added);
  toast(`${capital(name)}${withGluten ? " (med gluten)" : ""} er på listen${goodsHere() ? "" : " til næste madplan"} ✓`);
}

const patchGood = (id, change) => changeGoods(`/groceries/${encodeURIComponent(id)}`, { method: "PATCH", body: { plan_id: state.plan?.id ?? null, ...change } });
const removeGood = (id) => changeGoods(`/groceries/${encodeURIComponent(id)}${goodsQuery()}`, { method: "DELETE" });

/** Off the list at once. "Fortryd" puts back the same product and number. */
async function takeOff(item) {
  const path = `/groceries/${encodeURIComponent(item.id)}/restore${goodsQuery()}`;
  await removeGood(item.id);
  toast(`${capital(item.name)} er fjernet`, false, { text: "Fortryd", run: () => changeGoods(path, { method: "POST" }).catch(() => {}) });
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
    case "menu-store": case "menu-field": case "menu-kind": case "menu-more": case "menu-heart": case "menu-info": case "menu-tap": case "menu-search": case "menu-all": case "menu-name": case "staple":
    case "ready-field": case "ready-more": case "ready-pick":
      return await onMenu(action, el.dataset);
    case "open": return goodSheet(id);
    case "more":
      if (!item) return; // taken off meanwhile
      if (item.quantity >= 20) return toast("Højst 20 stk.", true);
      await patchGood(id, { quantity: item.quantity + 1, was: item.quantity });
      return;
    case "less":
      if (!item) return;
      if (item.quantity === 1) return await takeOff(item);
      await patchGood(id, { quantity: item.quantity - 1, was: item.quantity });
      return;
    case "remove":
      if ($("#good-sheet")) closeSheet();
      return item && await takeOff(item);
    case "instead": return await takeInstead(el.dataset);
    case "unfavourite": await removeFavourite(id); return toast("Fjernet fra favoritterne");
    case "pick":
      if (!(await unlockStores())) return;
      return swapSheet({ id, store: el.dataset.store, query: item.query });
    case "take": {
      const p = goods.found.products[Number(el.dataset.i)];
      goods.pick.product = p;
      return askRemember(p);
    }
    case "swap": {
      if (!(await unlockStores())) return;
      const { store, line } = el.dataset;
      const back = el.closest("#recipe-body") ? dishOpen : null; // from an open dish: back to it
      return swapSheet(id ? { id, store, query: item.query, back } : { line, store, query: lineName(line), back });
    }
    case "doubt": {
      if (!(await unlockStores())) return;
      const { store, line } = el.dataset;
      goods.pick = id ? { id, store, query: item.query } : { line, store, query: lineName(line) };
      return doubtSheet(pickLine(goods.pick).refused);
    }
    case "doubt-free": return doubtAgain();
    case "doubt-sure": return await markFree();
    case "doubt-back": return doubtSheet(goods.doubt);
    case "doubt-anyway": return await swapTo({ ...goods.doubt, store: goods.pick.store }, false, true);
    case "doubt-other": return swapSheet(goods.pick);
    case "organic": return await switchOrganic(!!el.dataset.on);
    case "organic-one": {
      const { store, lines } = selectedQuote();
      const line = lines.find((l) => l.item === el.dataset.line);
      const p = organicNow(selectedQuote()).lines.find((l) => l.item === line.item).other;
      goods.pick = { id: line.grocery || null, line: line.item, store, query: lineName(line.item) };
      return await swapTo({ ...p, store });
    }
    case "organic-find": {
      if (!(await unlockStores())) return;
      const { store, line } = el.dataset;
      return swapSheet({ ...(id ? { id } : { line }), store, query: `øko ${id ? item.query : lineName(line)}` });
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
      moveShopping(o.store); // a shopping is from one store, and the button says when it moves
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
  if (!el || goodRun && !["more", "less", "menu-tap", "staple"].includes(el.dataset.good)) return;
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
  if (menuOf(name)) redrawGoods(); // it is empty until it is opened
}, true);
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
