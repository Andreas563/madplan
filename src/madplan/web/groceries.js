// Everyday goods beside the meal plan: milk, coffee, toilet paper ... Loaded before app.js, whose
// helpers (state, api, esc, openSheet ...) are used here only after both are loaded.
"use strict";

const SUGGESTED = ["Letmælk", "Kaffe", "Sukker", "Smør", "Æg", "Toiletpapir", "Køkkenrulle", "Opvasketabs", "Vaskemiddel", "Tandpasta"];
const goods = {
  list: null, // the server's answer: items, regulars, plan_id ...
  shown: undefined, // the plan it was asked for
  found: null, // the last search
  query: "",
  pick: null, // {id, store}: choosing another product for a good, not adding one
  store: "alle",
  pricing: null, // the price look that is running
};

const capital = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const plural = (n) => `${n} ${n === 1 ? "vare" : "varer"}`;
const goodsItems = () => goods.list?.items || [];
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
        const fresh = await api(`/groceries/prices?plan_id=${encodeURIComponent(id)}`, { method: "POST", unlocked: true });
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

function redrawGoods() {
  if (state.tab !== "indkob") return;
  const el = $("#goods");
  if (el) el.innerHTML = goodsHtml();
  const list = $("#goods-list");
  if (list) list.innerHTML = goodsTicks(state.plan);
}

// On the shopping page -----------------------------------------------------------------------

function goodChips(g, line) {
  const chips = [];
  if (g.in_plan) chips.push(`<span class="chip ${g.double_ok ? "" : "yellow"}">også i madplanen: ${esc(lineAmount(g.in_plan.line))}</span>`);
  if (line?.status === "tjek" && !isApproved(selectedQuote().store, line.product)) chips.push(`<span class="chip yellow">tjek etiketten</span>`);
  if (line?.withdrawn) chips.push(`<span class="chip red">godkendt vare passer ikke længere</span>`);
  if (line?.status === "ikke_glutenfri" && !line.withdrawn) chips.push(`<span class="chip red">${line.gluten?.allergens?.length ? `kun med ${esc(listed(line.gluten.allergens))}` : "ingen glutenfri fundet"}</span>`);
  if (line?.status === "mangler") chips.push(`<span class="chip red">ikke fundet</span>`);
  if (line?.product?.offer_text) chips.push(`<span class="chip green">tilbud</span>`);
  if (!line && g.gluten?.status === "contains") chips.push(`<span class="chip yellow">skal være glutenfri</span>`);
  return chips.length ? `<span class="tags">${chips.join("")}</span>` : "";
}

function goodRow(g) {
  const line = goodsHere() ? goodLine(selectedQuote(), g.id) : null;
  const p = ["ok", "tjek"].includes(line?.status) ? line.product : null;
  const made = p ? [p.brand, calm(p.name), p.size].filter(Boolean).join(" · ") : "";
  const price = p ? kr(p.line_total) : goodsHere() && goods.pricing ? "…" : "";
  return `<div class="good">
    <button class="good-name" data-good="open" data-id="${esc(g.id)}"><b>${esc(capital(g.name))}</b>
      ${made ? `<small>${esc(made)}</small>` : ""}${goodChips(g, line)}</button>
    <span class="good-side"><span class="good-qty">
      <button data-good="less" data-id="${esc(g.id)}" aria-label="${g.quantity > 1 ? "Én færre" : "Fjern"} ${esc(g.name)}">${g.quantity > 1 ? "−" : "🗑️"}</button>
      <b>${g.quantity}</b>
      <button data-good="more" data-id="${esc(g.id)}" aria-label="Én mere ${esc(g.name)}">+</button></span>
      ${price ? `<small>${price}</small>` : ""}</span>
  </div>`;
}

function againChips(max) {
  const on = new Set(goodsItems().map((g) => g.name.toLowerCase()));
  return (goods.list?.regulars || []).filter((r) => !on.has(r.name.toLowerCase())).slice(0, max)
    .map((r) => `<button class="add-chip" data-good="again" data-id="${esc(r.id)}">+ ${esc(capital(r.name))}</button>`).join("");
}

function goodsHtml() {
  if (state.offline) return "";
  const items = goodsItems();
  const later = goods.list && !goodsHere();
  const when = later && goods.list.week_start ? `uge ${isoWeek(goods.list.week_start)}` : "jeres næste madplan";
  const chips = againChips(6);
  return `<h3>Daglivarer</h3>
    <div class="card goods">
      ${later ? `<p class="muted small">${state.plan ? "Denne uge er købt eller slut. " : ""}Varer her kommer med i ${esc(when)}.</p>` : ""}
      ${items.map(goodRow).join("") || `<p class="muted small">Mælk, kaffe, toiletpapir og andet, I mangler ved siden af madplanen.</p>`}
      ${chips ? `<div class="add-chips" aria-label="Køb igen">${chips}</div>` : ""}
      <button class="btn" data-good="add">＋ Tilføj vare</button>
    </div>`;
}

/** The goods on the list they tick off in the store. */
function goodsTicks(plan, stores = state.profile.stores) {
  if (!goodsHere() || !plan || !goodsItems().length) return "";
  const ticked = tickedItems(plan.id);
  return `<h3>Daglivarer</h3><div class="card">${goodsItems().map((g) => {
    const key = `daglig:${g.id}`;
    const warn = g.gluten?.status === "contains" ? "skal være glutenfri" : g.gluten?.status === "uncertain" ? "tjek etiketten" : "";
    const pins = Object.entries(g.pins).filter(([s]) => stores.includes(s)).map(([s, p]) => `${storeName(s)}: ${calm(p.name)}`).join(" · ");
    return `<label class="line buy"><span><input type="checkbox" data-buy="${esc(key)}" ${ticked.has(key) ? "checked" : ""}>
      ${esc(capital(g.name))}${warn ? ` <span class="chip yellow">${warn}</span>` : ""}${g.in_plan ? ` <span class="chip">også i madplanen</span>` : ""}
      ${pins ? `<small class="made">${esc(pins)}</small>` : ""}</span><span class="muted small">${g.quantity} stk</span></label>`;
  }).join("")}</div>`;
}

const goodsText = (done) => (goodsHere() ? goodsItems().filter((g) => !done.has(`daglig:${g.id}`)).map((g) => `${capital(g.name)} ${g.quantity} stk`) : []);

/** "Heraf daglivarer 120 kr", as the budget is for the whole shopping. */
function goodsShare(quote) {
  const sum = (quote?.lines || []).filter((l) => l.grocery && ["ok", "tjek"].includes(l.status))
    .reduce((n, l) => n + Number(l.product?.line_total || 0), 0);
  return sum ? `<div class="muted small">Heraf daglivarer ${kr(sum)}</div>` : "";
}

function doublesHtml() {
  const list = openDoubles();
  return list.length ? `<h3>Købes også til madplanen</h3>
    <div class="card" style="box-shadow:none;background:var(--bg)">${list.map((g) => `<div class="check">
      <div><b>${esc(capital(g.name))}</b> <span class="muted small">${g.quantity} stk. ekstra</span></div>
      <div class="muted small">Madplanen køber ${esc(g.in_plan.name)} ${esc(lineAmount(g.in_plan.line))}.</div>
      <div class="btns"><button class="btn small primary" data-good="double-yes" data-id="${esc(g.id)}">Køb ekstra</button>
        <button class="btn small danger" data-good="double-no" data-id="${esc(g.id)}">Fjern den ekstra</button></div></div>`).join("")}</div>` : "";
}

// Sheets -------------------------------------------------------------------------------------

function addSheet(pick = null) {
  Object.assign(goods, { pick, found: null, store: "alle", query: pick ? pick.query : "" });
  openSheet(`<h2>${pick ? `Vælg vare hos ${esc(storeName(pick.store))}` : "Tilføj vare"}</h2>
    <form id="goods-form" class="addrow"><input type="search" id="goods-q" maxlength="60" enterkeyhint="search" autocomplete="off"
      aria-label="Søg efter en vare" placeholder="Fx kaffe eller toiletpapir" value="${esc(goods.query)}">
      <button class="btn small primary" type="submit">Søg</button></form>
    <div id="goods-found" aria-live="polite">${pick ? "" : beforeSearch()}</div>`);
  if (pick) searchGoods(); else $("#goods-q").focus();
}

function beforeSearch() {
  const known = new Set((goods.list?.regulars || []).map((r) => r.name.toLowerCase()));
  const on = new Set(goodsItems().map((g) => g.name.toLowerCase()));
  const again = (goods.list?.regulars || []).map((r) => `<div class="good">
      <button class="good-name" data-good="again" data-id="${esc(r.id)}"><b>${esc(capital(r.name))}</b>
        <small>${on.has(r.name.toLowerCase()) ? "✓ på listen · " : ""}${r.weekly ? "købes hver uge · " : ""}${r.quantity} stk</small></button>
      <span class="good-qty"><button data-good="forget" data-id="${esc(r.id)}" aria-label="Glem ${esc(r.name)}">✕</button>
        <button data-good="again" data-id="${esc(r.id)}" aria-label="Tilføj ${esc(r.name)}">+</button></span></div>`).join("");
  const ideas = SUGGESTED.filter((s) => !known.has(s.toLowerCase()))
    .map((s) => `<button class="add-chip" data-good="name" data-name="${esc(s)}">+ ${esc(s)}</button>`).join("");
  return `${again ? `<h3>Køb igen</h3>${again}` : ""}${ideas ? `<h3>Forslag</h3><div class="add-chips">${ideas}</div>` : ""}`;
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
    ${rows.map(({ p, i }) => `<button class="offer found" data-good="take" data-i="${i}">
      <span class="what"><b>${esc(calm(p.title))}</b><small>${esc([p.brand, p.size].filter(Boolean).join(" · "))}</small>
        <span class="tags">${p.allergy ? `<span class="chip green">${esc(p.allergy)}</span>` : ""}
        ${p.gluten?.status === "uncertain" ? `<span class="chip yellow">${p.gluten.allergens?.length ? "tjek etiketten" : "tjek gluten"}</span>` : ""}${traceChip(p.gluten)}${declaredChip(p.gluten)}</span></span>
      <span class="price"><b>${kr(p.price)}</b>${p.offer_text ? `<small>${esc(p.offer_text)}</small>` : ""}</span></button>`).join("")
      || `<p class="center muted">Ingen varer fundet.</p>`}
    ${hidden ? `<p class="muted small">${plural(hidden)} med gluten${allergies().length ? " eller jeres allergener" : ""} er skjult.</p>` : ""}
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
      : line?.note || (g.pins[s] ? calm(g.pins[s].name) : "Appen vælger, når priserne hentes");
    return `<div class="line"><div><b>${esc(storeName(s))}</b><div class="p">${esc(text)}</div>
      ${p?.allergy ? `<span class="chip green">${esc(p.allergy)}</span>` : ""}
      ${line?.status === "tjek" && !isApproved(s, p) ? `<span class="chip yellow">tjek etiketten</span>` : ""}${declaredChip(line?.gluten)}${declarationHtml(p)}</div>
      <button class="btn small" data-good="pick" data-id="${esc(id)}" data-store="${esc(s)}">Skift</button></div>`;
  }).join("");
  openSheet(`<div id="good-sheet" data-id="${esc(id)}"><h2>${esc(capital(g.name))}</h2>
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

async function addGood(name, quantity = 1, product = null) {
  await changeGoods("/groceries", { method: "POST", body: { name, quantity, product, plan_id: state.plan?.id ?? null } });
  const added = goodsItems().find((g) => g.name.toLowerCase() === name.trim().replace(/\s+/g, " ").slice(0, 60).toLowerCase());
  if (goodsHere() && added?.in_plan && !added.double_ok) return doubleSheet(added);
  toast(`${capital(name)} er på listen${goodsHere() ? "" : " til næste madplan"} ✓`);
  if ($("#goods-found") && !goods.found) $("#goods-found").innerHTML = beforeSearch();
}

const patchGood = (id, change) => changeGoods(`/groceries/${encodeURIComponent(id)}`, { method: "PATCH", body: { plan_id: state.plan?.id ?? null, ...change } });
const removeGood = (id) => changeGoods(`/groceries/${encodeURIComponent(id)}${goodsQuery()}`, { method: "DELETE" });

async function afterDouble() {
  if (!$("#order-sheet")) return closeSheet();
  if (goods.pricing) await busy("Henter priser…", () => goods.pricing.promise);
  orderSheet();
}

async function onGood(el) {
  const { good: action, id } = el.dataset;
  const item = goodsItems().find((g) => g.id === id);
  switch (action) {
    case "add": return addSheet();
    case "open": return goodSheet(id);
    case "more": return item.quantity < 20 ? await patchGood(id, { quantity: item.quantity + 1 }) : toast("Højst 20 stk.", true);
    case "less":
      if (item.quantity > 1) return await patchGood(id, { quantity: item.quantity - 1 });
      await removeGood(id);
      return toast(`${capital(item.name)} er fjernet`);
    case "remove": await removeGood(id); return closeSheet();
    case "again": {
      const r = goods.list.regulars.find((x) => x.id === id);
      return await addGood(r.name, r.quantity);
    }
    case "forget": {
      const r = goods.list.regulars.find((x) => x.id === id);
      if (!confirm(`Glem ${r.name}? Den forsvinder fra "Køb igen".`)) return;
      await api(`/groceries/regulars/${encodeURIComponent(id)}`, { method: "DELETE" });
      await loadGoods();
      $("#goods-found").innerHTML = beforeSearch();
      return;
    }
    case "name": return await addGood(el.dataset.name);
    case "store": goods.store = el.dataset.store; $("#goods-found").innerHTML = foundHtml(); return;
    case "pick":
      if (!(await unlockStores())) return;
      return addSheet({ id, store: el.dataset.store, query: item.query });
    case "take": {
      const p = goods.found.products[Number(el.dataset.i)];
      const product = { store: p.store, id: p.id, name: p.name };
      if (!goods.pick) return await addGood(goods.query, 1, product);
      const { id: gid } = goods.pick;
      await patchGood(gid, { product });
      if (goods.pricing) await busy("Henter prisen…", () => goods.pricing.promise);
      return goodSheet(gid);
    }
    case "double-yes": await patchGood(id, { double_ok: true }); return await afterDouble();
    case "double-no": await removeGood(id); return await afterDouble();
    case "offer": {
      const o = [...state.offers, ...(state.homeOffers || [])].find((x) => x.store === el.dataset.store && x.id === id);
      closeSheet();
      return await addGood(o.title.slice(0, 60), o.multi?.count || 1, { store: o.store, id: o.id, name: o.name });
    }
  }
}

let goodBusy = false; // two quick taps must not add twice
document.addEventListener("click", async (e) => {
  const el = e.target.closest("[data-good]");
  if (!el || goodBusy) return;
  goodBusy = true;
  try {
    await onGood(el);
  } catch (err) {
    if (err?.status === undefined) toast(String(err?.message || err), true);
  } finally { goodBusy = false; }
});
document.addEventListener("submit", async (e) => {
  if (e.target.id !== "goods-form") return;
  e.preventDefault();
  if (await unlockStores()) searchGoods();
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
