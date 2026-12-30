// The shopping tab, and emptying a cart.
"use strict";

// Indkøb ------------------------------------------------------------------------------------

// Whether the cart is filled lives on the server, so both phones see the same.
const savedCheckout = () => (state.order && state.plan && state.order.plan_id === state.plan.id ? state.order : null);

async function loadOrder() {
  await loadGoods(); // they belong to the same week
  if (!state.plan || state.offline) return;
  try {
    state.order = await api(`/plans/${state.plan.id}/checkout`);
  } catch (err) {
    if (err.status === 401) throw err;
    if (err.status === 404) state.order = null;
  }
}

async function loadComparison() {
  if (state.comparisonLoaded || !state.plan) return state.comparison;
  try {
    const saved = await api(`/plans/${state.plan.id}/compare`);
    // Prices from before a store was added: find them again.
    const known = new Set(saved.stores.map((q) => q.store));
    state.comparison = state.profile.stores.every((s) => known.has(s)) ? saved : null;
  } catch (err) {
    if (err.status === 401) throw err;
    state.comparison = null;
  }
  state.comparisonLoaded = true;
  if (!goodsPriced()) priceGoods();
  return state.comparison;
}

// The store the household picked for this plan (an older choice may be on this phone only), else the one with the
// filled cart. Null: nobody has chosen, so the preferred one is used.
function chosenStore() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem("madplan.store") || "null"); } catch { /* not ours */ }
  const pick = saved && saved.plan === state.plan?.id ? saved.store : null;
  return [state.plan?.store, pick, savedCheckout()?.store].find((s) => s && state.profile?.stores.includes(s)) || null;
}
function pickStore(store) {
  const { plan } = state;
  if (!plan) return;
  localStorage.setItem("madplan.store", JSON.stringify({ plan: plan.id, store }));
  if (plan.store === store) return;
  plan.store = store;
  api(`/plans/${plan.id}/store`, { method: "PUT", body: { store } }).catch(() => {}); // it still counts on this phone
}

function selectedQuote() {
  const c = state.comparison;
  if (!c) return null;
  const mine = c.stores.filter((q) => q.ok && (state.profile?.stores || []).includes(q.store));
  const find = (store) => mine.find((q) => q.store === store);
  return find(chosenStore()) || find(state.profile?.home_store) || find(c.recommended) || mine[0] || null;
}

/** The store every button and link is about. Null before prices are found and nobody chose. */
const selectedStore = () => selectedQuote()?.store || chosenStore();

// Whether the app can fill the cart there. Without a login (REMA 1000 blocks it) it is a list.
const canFill = (store) => (isGuest() ? state.sealedStores.includes(store) : state.storeLogins?.[store]?.logged_in !== false);

// You approve one exact product, never the line: another brand on it must be checked itself.
// Nor does it count when the store's ingredient list names gluten that you did not know of (the
// server's rule is ``approval_holds``).
const isApproved = (store, p) => !!p && !!state.profile?.approved_products.some((a) => a.store === store && a.product_id === p.id
  && (ordinary() || a.gluten_checked !== false)
  && (p.allergens || []).every((x) => (a.checked_for || []).includes(x))
  && (!a.list_seen || !p.list_mark || a.list_seen === p.list_mark)
  && (!p.names || (a.known_gluten === p.names && (p.check === "uncertain" || a.despite))));
const inCart = (q) => q.lines.filter((l) => l.status === "ok" || (l.status === "tjek" && isApproved(q.store, l.product)));
const pendingChecks = (q) => q.lines.filter((l) => l.status === "tjek" && !isApproved(q.store, l.product));

/** The big button above the tabs. Madplan: confirm the plan and go on to Indkøb. Indkøb: fill the
    cart, or go to payment when it is filled. */
function renderCta() {
  const el = $("#cta");
  const showIt = state.plan && !state.offline && ["uge", "indkob"].includes(state.tab) && !weekOver(state.plan)
    && !state.plan.purchase; // bought: nothing more to order
  el.hidden = !showIt;
  el.classList.toggle("end", state.tab === "uge"); // on a phone it lies after the dishes, not over them
  if (!showIt) return;
  const done = savedCheckout();
  if (state.tab === "indkob" && state.plan.emptied && goodsHere() && !goodsItems().length) {
    el.hidden = true; // nothing to buy. The cart itself has the way back
    return;
  }
  if (state.tab === "uge") {
    const filled = done && !done.outdated && seenCart()?.status === "filled";
    el.innerHTML = `<button class="btn primary" data-action="confirm-plan">
      ✓ Bekræft madplan<small>${filled ? `Kurven er fyldt hos ${esc(storeName(done.store))}`
        : hasStoreLogin() ? "Vælg derefter butik under Indkøb" : "Se derefter indkøbslisten"}</small></button>`;
    return;
  }
  if (!hasStoreLogin()) {
    el.hidden = true;
    return;
  }
  const store = selectedStore();
  const c = seenCart();
  const waiting = findingPrices() || !!goods.pricing;
  // Only other goods in the cart: then it is as if we have not filled it.
  const filled = done && done.store === store && !(c?.status === "empty" && c.count);
  const toPay = filled && !done.outdated && !goodsOutdated() && c?.status !== "empty";
  if (waiting && !toPay && !(store && !canFill(store))) { // only this button waits, not the page
    el.innerHTML = `<button class="btn primary" disabled aria-busy="true">
      <span class="wait"><i class="spinner"></i>Læg i kurv</span><small>Tjekker priser og lager. Brug bare siden imens</small></button>`;
    return;
  }
  if (filled) {
    if (done.outdated) {
      el.innerHTML = `<button class="btn primary" data-action="refill">
        🛒 Fyld kurven igen<small>Noget er ændret, siden kurven blev fyldt</small></button>`;
      return;
    }
    if (goodsOutdated() && c?.status !== "empty") {
      el.innerHTML = `<button class="btn primary" data-action="refill">
        🛒 Opdater kurven<small>Daglivarerne er ændret, siden kurven blev fyldt</small></button>`;
      return;
    }
    if (c?.status === "empty") {
      el.innerHTML = `<button class="btn primary" data-action="refill">
        🛒 Fyld kurven igen<small>Kurven hos ${esc(storeName(done.store))} er tom</small></button>`;
      return;
    }
    const total = c?.total ?? done.cart_total;
    const text = !c ? "Tjekker kurven" : c.short?.length ? `${plural(c.short.length)} er udsolgt` : c.status === "unknown" ? "Kurven kunne ikke tjekkes"
      : (c.status === "partial" ? `${c.missing.length} af ${c.expected} varer mangler` : "Kurven er fyldt") + (total ? " · " + kr(total) : "");
    el.innerHTML = `<a class="btn primary" data-action="pay" href="${esc(storeUrl(done.store, done.url))}" target="_blank" rel="noopener noreferrer">
      Gå til betaling hos ${esc(storeName(done.store))}<small>${esc(text)}. Vælg levering og betal.</small></a>`;
    return;
  }
  const q = selectedQuote();
  if (store && !canFill(store)) {
    el.innerHTML = `<button class="btn primary" data-action="store-list" data-store="${esc(store)}">
      🛒 Indkøbsliste til ${esc(storeName(store))}<small>${q ? `ca. ${esc(kr(q.total))} · ` : ""}I lægger selv varerne i kurven</small></button>`;
    return;
  }
  if (!q) { // choose the store with the prices in sight. Nothing goes in a cart yet
    el.innerHTML = `<button class="btn primary" data-action="compare">
      Find priser<small>Så kan I vælge butik</small></button>`;
    return;
  }
  el.innerHTML = `<button class="btn primary" data-action="order">
    🛒 Læg i kurv hos ${esc(storeName(store))}<small>ca. ${esc(kr(q.total))} inkl. levering · åbner derefter butikken</small></button>`;
}

/** Madplan → Indkøb, with prices so a store can be chosen. Puts nothing in a cart. */
async function confirmPlan() {
  show("indkob");
  if (!hasStoreLogin() || state.offline) return;
  const { id } = state.plan;
  await loadComparison();
  if (!state.comparison && state.plan?.id === id && state.tab === "indkob") await compare();
}

/** The last look before payment. A new window can only open right at a tap, so when the cart had
    to be checked first, the link comes in a sheet. */
async function payCheck() {
  const done = savedCheckout();
  if (!(await unlockStores())) return;
  await busy(`Ser i kurven hos ${storeName(done.store)}…`, checkCart);
  const c = seenCart();
  if (state.plan?.purchase || !c) return;
  if (savedCheckout()?.outdated) return toast("Noget er ændret, siden kurven blev fyldt. Fyld den igen.");
  const link = accountHtml(done.store) + storeLink(done.store, done.url, `Gå til betaling hos ${esc(storeName(done.store))}`);
  const refill = `<button class="btn" data-action="refill">Fyld kurven igen</button>`;
  const name = esc(storeName(done.store));
  if (c.status === "empty") {
    openSheet(`<h2>Kurven er tom</h2><p class="muted">Varerne fra appen ligger ikke mere i kurven hos ${name}.</p>
      <div class="stack"><button class="btn primary" data-action="refill">🛒 Fyld kurven igen</button></div>`);
  } else if (c.status === "partial") {
    openSheet(`<h2>${c.missing.length} af ${c.expected} varer mangler</h2><p class="muted">Ikke i kurven hos ${name}: ${esc(c.missing.join(", "))}.</p>
      <div class="stack">${refill}${link}</div>`);
  } else if (c.status === "unknown") {
    openSheet(`<h2>Kurven kunne ikke tjekkes</h2><p class="muted">${name} svarer ikke lige nu. Se efter, at varerne er i kurven, før I betaler.</p>
      <div class="stack">${link}</div>`);
  } else if (c.short?.length) {
    openSheet(`<h2>${plural(c.short.length)} er udsolgt</h2><p class="muted">Kommer ikke med fra ${name}: ${esc(shortText(c.short))}.</p>
      <div class="stack">${link}<button class="btn" data-tab-link="indkob">Vælg en anden vare</button></div>`);
  } else {
    openSheet(`<h2>Kurven er klar</h2><p class="muted">Alle ${c.expected} varer ligger i kurven${c.total ? ` · <b>${esc(kr(c.total))}</b>` : ""}.</p>
      <div class="stack">${link}</div>`);
  }
}

async function order(again = false) {
  if (!state.plan) return newPlanSheet();
  if (findingPrices()) return toast("Appen tjekker stadig priser og lager. Vent, til knappen er klar.");
  if (!(await unlockStores())) return;
  if (!again) {
    await loadOrder(); // the other phone may have filled it already
    if (savedCheckout() && !savedCheckout().outdated && savedCheckout().store === selectedStore()) {
      await busy("Ser i kurven…", checkCart);
      if (state.plan.purchase) return;
      if (savedCheckout()?.outdated) return order(true); // days that passed are out of the plan
      const seen = seenCart();
      if (seen?.status === "empty" && seen.count) return order(true); // only their own goods there now
      if (seen?.status === "empty") { // filled by the other phone and gone again: paid?
        return confirm("Kurven har været fyldt, men er tom nu. Har I ikke betalt, så fyld den igen?") ? order(true) : renderCta();
      }
      renderCta();
      if (state.tab === "indkob") renderShop();
      return toast("Kurven er allerede fyldt. Tryk på Gå til betaling.");
    }
  }
  if (!state.comparisonLoaded) await busy("Henter priser…", loadComparison);
  if (!state.comparison) {
    closeSheet();
    if (state.tab !== "indkob") show("indkob");
    toast("Finder priser og lager først. Tryk igen, når knappen er klar.");
    return void compare(); // not awaited: they press again with the prices in sight
  }
  const q = selectedQuote();
  if (!q) return toast("Ingen butik kunne prise listen lige nu. Prøv igen senere.", true);
  if (!canFill(q.store)) { renderCta(); return storeListSheet(q.store); }
  if (!goodsPriced() || goods.pricing) await busy("Finder daglivarerne i butikkerne…", priceGoods);
  // Asked right before, as they may have put something in it a moment ago.
  const { store } = selectedQuote();
  let cart;
  try {
    cart = await busy(`Ser i kurven hos ${storeName(store)}…`, () => api(`/carts/${store}?plan_id=${encodeURIComponent(state.plan.id)}`, { unlocked: true }));
  } catch (err) { // never taken for an empty cart
    if (err.status === 401) return;
    return openSheet(`<h2>Kurven kunne ikke læses</h2><p class="muted">Der kan ligge varer hos ${esc(storeName(store))} i forvejen. Appen lægger ikke noget i, før den kan se kurven.</p>
      <button class="btn primary" data-action="order">Prøv igen</button>`);
  }
  const planned = new Set(inCart(selectedQuote()).map((l) => l.product.id));
  ownGoods = { store, order: cart.changing_order, lines: cart.foreign.map((l) => ({ ...l, twice: planned.has(l.product_id) })), remove: new Set() };
  if (cart.foreign.length || pendingChecks(selectedQuote()).length || openDoubles().length) return orderSheet();
  await fillCart();
}

// What was in the store's cart already when "Læg i kurv" was pressed, and is not from this plan:
// {store, lines, remove: the ids they want out}. Nothing of it is removed unless they say so.
let ownGoods = null;

const hasOwnGoods = (store) => ownGoods?.store === store && ownGoods.lines.length > 0;
function ownGoodsHtml(store) {
  if (!hasOwnGoods(store)) return "";
  const { lines, remove, order } = ownGoods;
  const unchecked = ordinary() ? (allergies().length ? " Ikke tjekket for allergier." : "") : ` Ikke tjekket for gluten${allergies().some((a) => a !== "gluten") ? " eller allergier" : ""}.`;
  return `<div id="own-goods"><div class="note red" role="alert"><b>${plural(lines.length)} hos ${esc(storeName(store))} hører ikke til appens kurv.</b>${lines.some((l) => !l.other_week) ? unchecked : ""}</div>
    ${order ? `<div class="note">I er ved at ændre en bestilt ordre. Varerne her kan være ordrens egne.</div>` : ""}
    <div class="card" style="box-shadow:none;background:var(--bg)">
      ${lines.length > 1 ? `<div class="line"><b>Hvad skal væk?</b><button class="btn small ${remove.size === lines.length ? "" : "danger"}" data-action="own-all">${remove.size === lines.length ? "Behold alle" : "Fjern alle"}</button></div>` : ""}
      ${lines.map((l) => {
        const out = remove.has(l.product_id);
        return `<div class="line ${out ? "going" : ""}"><div>${goodsIcon(l.name, "", "s")}<span class="name">${esc(calm(l.name))}</span>${l.quantity > 1 ? ` <b>× ${l.quantity}</b>` : ""}
          ${l.twice ? `<span class="chip yellow">købes dobbelt</span>` : ""}${l.other_week ? `<span class="chip">anden madplan</span>` : ""}</div>
          <button class="btn small ${out ? "" : "danger"}" data-action="own-one" data-id="${esc(l.product_id)}" aria-pressed="${out}" aria-label="${out ? "Behold" : "Fjern"} ${esc(calm(l.name))}">${out ? "Behold" : "Fjern"}</button></div>`;
      }).join("")}</div></div>`;
}

/** One of them, or all: out of the cart, or let it stay. Done when they press the big button. */
function markOwn(id = null) {
  const { lines, remove } = ownGoods;
  if (id) remove.has(id) ? remove.delete(id) : remove.add(id);
  else if (remove.size === lines.length) remove.clear();
  else lines.forEach((l) => remove.add(l.product_id));
  const top = $(".sheet-box").scrollTop;
  orderSheet();
  $(".sheet-box").scrollTop = top;
  $(id ? `[data-action="own-one"][data-id="${CSS.escape(id)}"]` : `[data-action="own-all"]`)?.focus({ preventScroll: true });
}

function orderSheet() {
  const q = selectedQuote();
  const pending = pendingChecks(q);
  openSheet(`<div id="order-sheet">
    <h2>Næsten klar</h2>
    ${ownGoodsHtml(q.store)}
    ${pending.length ? `<p class="muted" style="margin-top:0">${pending.length === 1 ? "Én vare" : pending.length + " varer"} kan indeholde ${esc(listed([...(ordinary() ? [] : ["gluten"]), ...allergies().filter((a) => a !== "gluten")]).replace(/ og ([^ ]+)$/, " eller $1"))}.
      Læs etiketten. ${ordinary() ? "" : `${allergies().includes("gluten") ? "Spor af gluten er ikke i orden. " : ""}Mel, gryn og havre skal være mærket glutenfri. `}${allergensOnly(allergies()).some((a) => a !== "gluten") ? "Vurder selv, om I tåler spor af de andre. " : ""}Godkender I den, husker appen det.</p>
      <div class="card" style="box-shadow:none;background:var(--bg)">${pending.map((l) => checkLine(q.store, l)).join("")}</div>`
      : `<div class="note green">Alle madplanens varer er godkendt.</div>`}
    ${withdrawnHtml(q)}
    ${doublesHtml()}
    <div class="stack"><button class="btn primary" data-action="fill">${!hasOwnGoods(q.store) ? `Læg i kurv hos ${esc(storeName(q.store))}`
      : ownGoods.remove.size ? `Fjern ${plural(ownGoods.remove.size)}, og læg i kurv` : "Behold dem, og læg oveni"}</button></div>
    ${pending.length ? `<p class="muted small center" style="padding:6px 0 0">Varer I ikke godkender, kommer ikke med.</p>` : ""}
  </div>`);
}

/** The account at the store that the cart is filled on, with most of the address hidden. */
function storeAccount(store) {
  const [who, domain] = (state.storeLogins?.[store]?.email || "").split("@");
  return who && domain ? `${who[0]}•••@${domain}` : "";
}
/** The app and the phone's browser log in to the store on their own. On another account, or on none,
    the cart looks empty there although it is full. */
function accountHtml(store) {
  const name = esc(storeName(store));
  const account = storeAccount(store);
  const where = account ? `kontoen <b>${esc(account)}</b>` : `den ${name}-konto, I bruger i appen`;
  return store === "nemlig"
    ? `<div class="note" data-account><b>Log ind på ${name} først.</b> Kurven ligger på ${where}. Uden login ser den tom ud.
      <label class="no-remind"><input type="checkbox" data-no-remind ${reminderOff() ? "checked" : ""}> Ikke vis igen</label></div>`
    : `<div class="note" data-account><b>Ser kurven tom ud?</b> Varerne ligger på ${where}. Log ind på den hos ${name}.</div>`;
}
// "Ikke vis igen" is this phone's own, as its login is. For another account it asks again.
const NO_REMIND_KEY = "madplan.nemlig.ingen-paamindelse";
function reminderOff() {
  const off = localStorage.getItem(NO_REMIND_KEY);
  const account = storeAccount("nemlig");
  return off !== null && (!account || off === account);
}
document.addEventListener("change", (e) => {
  if (!e.target.matches("[data-no-remind]")) return;
  if (e.target.checked) localStorage.setItem(NO_REMIND_KEY, storeAccount("nemlig"));
  else localStorage.removeItem(NO_REMIND_KEY);
});
/** nemlig's cart looks empty in a browser that is not logged in, and the app cannot see whether it
    is. So a link there shows the reminder first, unless it is on screen already. */
function remindLogin(e) {
  const link = e.target.closest('[data-leave="nemlig"], [data-cart-link="nemlig"]');
  if (!link || !hasStoreLogin() || reminderOff() || link.closest("#sheet-body")?.querySelector("[data-account]")) return false;
  e.preventDefault();
  const kind = link.dataset.leave ? "data-leave" : "data-cart-link";
  openSheet(`<h2>Husk login</h2>${accountHtml("nemlig")}
    <div class="stack"><a class="btn primary" ${kind}="nemlig" ${link.dataset.pay ? `data-pay="1"` : ""} href="${esc(link.href)}" target="_blank" rel="noopener noreferrer">Fortsæt til ${esc(storeName("nemlig"))}</a></div>`);
  return true;
}
const ACCOUNT_KEY = "madplan.konto.";
/** Has this phone been told which account it is? Then the store opens by itself from now on. */
function knowsAccount(store) {
  const now = storeAccount(store) || "1";
  const known = localStorage.getItem(ACCOUNT_KEY + store) === now;
  localStorage.setItem(ACCOUNT_KEY + store, now);
  return known;
}

/** Nothing came in, or we cannot tell. It stays until they have read it, and never sends them on to
    an empty cart. Trying again looks in the cart first, and warns before anything is bought twice. */
function notFilledSheet(store, title, why) {
  const name = esc(storeName(store));
  openSheet(`<div role="alert"><h2>${esc(title)}</h2><div class="note red">${esc(why)}</div></div>
    <p class="muted">Prøver I igen, ser appen først i kurven og advarer, hvis noget ville blive købt dobbelt.</p>
    <div class="stack"><button class="btn primary" data-action="fill-again">Prøv igen</button>
      <a class="btn" data-cart-link="${esc(store)}" href="${CART_URLS[store]}" target="_blank" rel="noopener noreferrer">Se kurven hos ${name}</a></div>`);
}

async function fillCart() {
  if (findingPrices()) return toast("Appen tjekker stadig priser og lager. Vent, til knappen er klar.");
  if (!(await unlockStores())) return;
  closeSheet();
  const { store } = selectedQuote();
  const remove = Object.fromEntries((ownGoods?.store === store ? ownGoods.lines : []).filter((l) => ownGoods.remove.has(l.product_id)).map((l) => [l.product_id, l.quantity]));
  ownGoods = null; // the answer is for this time only
  const res = await busy(`Lægger varer i kurven hos ${storeName(store)}…`, () =>
    api(`/plans/${state.plan.id}/checkout`, {
      method: "POST", unlocked: true, body: { store, confirm: true, remove },
    }).catch(async (err) => {
      if (err.status === 409) { // the list changed on the other phone, or a day passed
        await planChanged(await api(`/plans/${state.plan.id}`));
        render();
      }
      if ([401, 409, 423].includes(err.status)) throw err;
      return { error: err.message || String(err) };
    }));
  if (res.error) return notFilledSheet(store, `Kurven hos ${storeName(store)} blev ikke klar`, res.error);
  const n = Object.values(res.added || {}).filter(Boolean).length;
  pickStore(store);
  state.carts = {};
  await loadOrder();
  if (res.withdrawn?.length) { // found just now, so the saved prices are new too
    state.comparisonLoaded = false;
    await loadComparison();
  }
  // nemlig takes what is sold out too, and only its cart says so.
  if (n) await busy("Ser i kurven…", checkCart);
  const short = seenCart()?.short || [];
  // Something is not as they expect: they see it first, and go on themselves.
  const stop = [res.withdrawn, res.skipped, res.failed, res.kept, short].some((x) => x?.length);
  renderCta();
  if (state.tab === "indkob") renderShop();
  if (!n) return notFilledSheet(store, `Der kom ingen varer i kurven hos ${storeName(store)}`, `Butikken tog ikke imod nogen af varerne.${res.kept?.length ? ` Ligger der stadig fra sidst: ${res.kept.map(calm).join(", ")}.` : ""}`);
  const name = esc(storeName(res.store));
  // nemlig: until they tick "Ikke vis igen" under the reminder. Elsewhere only the first time.
  const wait = stop || (res.store === "nemlig" ? !reminderOff() : !knowsAccount(res.store));
  openSheet(`
    <div class="done-hero"><div class="emo">${stop ? "🛒" : "✅"}</div><h2 style="padding:0">${stop ? "Se dette, før I går videre" : "Kurven er klar"}</h2>
    <p class="muted">${n} varer hos <b>${esc(storeName(res.store))}</b>${res.cart_total ? ` · <b>${kr(res.cart_total)}</b>` : ""}</p></div>
    ${res.withdrawn?.length ? `<div class="note red">⚠️ I har godkendt ${esc(res.withdrawn.map(calm).join(", "))}, men butikkens varedeklaration nævner nu noget, I undgår. Appen har ikke lagt det i kurven. Se det under Indkøb.</div>` : ""}
    ${short.length ? `<div class="note red"><b>Udsolgt hos ${name}:</b> ${esc(shortText(short))}. Vælg en anden under Indkøb.</div>` : ""}
    ${res.kept?.length ? `<div class="note red">⚠️ Ligger der stadig fra sidst og kunne ikke fjernes: <b>${esc(res.kept.map(calm).join(", "))}</b>. Fjern det selv hos ${name}, før I betaler.</div>` : ""}
    ${res.failed?.length ? `<div class="note red"><b>Butikken tog ikke imod:</b> ${esc(res.failed.map(calm).join(", "))}. Læg det selv i, eller vælg en anden vare.</div>` : ""}
    ${res.skipped?.length ? `<div class="note"><b>Ikke lagt i kurven:</b> ${esc(res.skipped.map(lineName).join(", "))}. Årsagen står under Indkøb.</div>` : ""}
    ${accountHtml(res.store)}
    ${wait ? "" : `<p class="muted center">Åbner ${name}…</p>`}
    <div class="stack">${storeLink(res.store, res.url, `${wait ? "Fortsæt til" : "Åbn"} ${name}`)}</div>
    <p class="muted small center" style="padding:8px 0 0">Vælg leveringstid og betal dér.</p>`);
  if (wait) return;
  // In the same window: a new one is blocked when it does not open right at the tap.
  await rememberSent(res.store, true);
  location.assign(storeUrl(res.store, res.url));
}

// Empty a cart -------------------------------------------------------------------------------

/** Under each store: only where the app is logged in and can reach the cart. */
const canEmpty = (store) => hasStoreLogin() && !state.offline && canFill(store);
/** What lies in the store's cart. ``button``: only where there is no cart in the app to empty it from. */
function storeCart(store, button = false) {
  const c = cartHolds(store);
  if (!canEmpty(store) || c?.count === 0 || (!c && !button)) return "";
  return `<div class="store-cart">${c ? `<span class="muted small">${inCartText(c)} ligger i kurven</span>` : ""}
    ${button ? `<button class="btn ghost small" data-action="empty-show" data-store="${esc(store)}">🗑️ Tøm kurven</button>` : ""}</div>`;
}

/** The store they chose as theirs, in the guide or under Indstillinger. It is always listed first. */
const preferredStore = () => (guideUnfinished() ? null : state.profile?.home_store || null);
const preferredFirst = (list, store = (x) => x) => [...list].sort((a, b) => (store(b) === preferredStore()) - (store(a) === preferredStore()));

/** The stores before there are prices, so a cart can still be emptied. */
function plainStores(button = false) {
  const cards = preferredFirst(state.profile?.stores || []).filter((s) => canEmpty(s) && (button || cartHolds(s)?.count)).map((s) => `<div class="card store plain">
    <b>${esc(storeName(s))}</b>${storeCart(s, button)}</div>`);
  return cards.length ? `<h3>Butik</h3>${cards.join("")}` : "";
}

const storeCartLines = (cart) => `<div class="card" style="box-shadow:none;background:var(--bg)">${cart.lines.map((l) => `<div class="line"><div>${goodsIcon(l.name, "", "s")}${esc(l.name)}${l.quantity > 1 ? ` <b>× ${l.quantity}</b>` : ""}</div>
      <div class="price">${l.line_total ? kr(l.line_total) : ""}</div></div>`).join("")}</div>`;
const goesText = (cart) => `<b>${plural(packs(cart.lines))}${cart.total ? ` · ${esc(kr(cart.total))}` : ""}</b>`;

const emptyAllButton = () => (state.offline || !state.plan || state.plan.purchase || weekOver(state.plan) ? ""
  : `<button class="btn ghost small empty-all" data-action="empty-all">🗑️ Tøm kurven</button>`);

/** After "Tøm kurven": the dishes are still there, and one tap buys for them again. */
const emptiedCard = () => (state.plan?.emptied && !state.plan.purchase ? `<div class="card" id="emptied"><b>Madplanens kurv er tømt</b>
  <p class="muted small" style="margin:4px 0 10px">Retterne står stadig på madplanen.</p>
  <button class="btn small primary" data-action="cart-back">Læg madplanens varer i igen</button></div>` : "");

/** "Tøm kurven". Is there something in the store's cart, they choose which cart goes. Else it can
    only be the app's, and that goes at once (it can be undone). */
async function emptyAllSheet() {
  if (!(await unlockStores())) return;
  const wanted = [...new Set([savedCheckout()?.store, selectedStore()])].filter(Boolean);
  const unseen = hasStoreLogin() ? wanted.filter((s) => !canEmpty(s)) : [];
  const carts = [];
  for (const s of wanted.filter(canEmpty)) {
    try {
      carts.push(await busy(`Ser i kurven hos ${storeName(s)}…`, () => api(`/carts/${s}`, { unlocked: true })));
    } catch { unseen.push(s); } // not seen: the store's cart is left alone
  }
  const full = carts.filter((c) => c.lines.length);
  if (!full.length) return emptyAll("app", "", unseen);
  const stores = esc(full.map((c) => c.store).join(","));
  const pick = (what, text, cls = "") => `<button class="btn ${cls}" data-action="empty-all-yes" data-what="${what}" data-stores="${stores}">${text}</button>`;
  openSheet(`<h2>Hvilken kurv skal tømmes?</h2>
    ${full.map((c) => `<div class="note">${goesText(c)} ligger hos ${esc(storeName(c.store))}, også dem I selv har lagt i.</div>
      <details class="decl"><summary>Se varerne</summary>${storeCartLines(c)}</details>`).join("")}
    ${unseen.map((s) => `<div class="note">Appen kan ikke nå kurven hos ${esc(storeName(s))}. Tøm den selv dér.</div>`).join("")}
    <div class="stack">${pick("app", "Madplanens kurv")}
      ${pick("store", "Butikkens kurv", "danger")}
      ${pick("both", "Begge", "danger")}
      <button class="btn ghost" data-action="close-sheet">Annuller</button></div>
    <p class="muted small">Butikkens kurv: det kan ikke fortrydes. Madplanens kurv tømmes for hele husstanden, og retterne bliver.</p>`);
}

/** ``what``: "app", "store" or "both". The stores first: if one of them fails, the app's cart stays
    as it is and never looks empty. */
async function emptyAll(what, stores, unseen = []) {
  if (!(await unlockStores())) return;
  const { id } = state.plan;
  closeSheet();
  let gone;
  try {
    await busy("Tømmer…", async () => {
      for (const store of what === "app" ? [] : stores.split(",").filter(Boolean)) {
        await api(`/carts/${store}/empty`, { method: "POST", unlocked: true, body: { confirm: true } });
        if (state.plan?.sent?.store === store) state.plan.sent = null; // as on the server
        state.carts[store] = { count: 0, own: [], at: Date.now() };
      }
      if (what !== "store") gone = await api(`/plans/${id}/cart/empty`, { method: "POST" });
    });
  } catch { // busy showed the error
    await loadOrder();
    return render();
  }
  if (gone && state.plan?.id === id) await planChanged(gone.plan);
  else await loadOrder();
  render();
  if (!gone) return toast("Butikkens kurv er tømt");
  const undo = { text: what === "both" ? "Fortryd i appen" : "Fortryd", run: () => cartBack(gone.goods, id) };
  if (unseen.length) return toast(`Kurven hos ${unseen.map(storeName).join(" og ")} kunne ikke tjekkes. Kun madplanens kurv er tømt.`, false, undo);
  toast(what === "both" ? "Begge kurve er tømt" : "Madplanens kurv er tømt", false, undo);
}

async function cartBack(goodsIds = [], id = state.plan.id) {
  const plan = await busy("Lægger varerne tilbage…", () => api(`/plans/${id}/cart/restore`, { method: "POST", body: { goods: goodsIds } }));
  if (state.plan?.id !== id) return replacePlan(plan);
  await planChanged(plan);
  render();
  if (hasStoreLogin()) compare(); // not awaited: the page can be used meanwhile
}

async function emptyShowSheet(store) {
  if (!(await unlockStores())) return;
  const name = esc(storeName(store));
  const cart = await busy(`Ser i kurven hos ${storeName(store)}…`, () => api(`/carts/${store}`, { unlocked: true }));
  const n = cart.lines.length;
  openSheet(n || savedCheckout()?.store === store ? `
    <h2>${n ? `Tøm kurven hos ${name}?` : `Kurven hos ${name} er tom`}</h2>
    ${n ? `<div class="note red">${goesText(cart)} bliver fjernet, også dem I selv har lagt i.
      Det kan ikke fortrydes.</div>
    ${storeCartLines(cart)}`
      : `<p class="muted">Der er intet at fjerne. Nulstil, så appen glemmer, at den har fyldt kurven.</p>`}
    <div class="stack"><button class="btn danger" data-action="empty-yes" data-store="${esc(store)}" ${n ? "" : `data-reset="1"`}>${n ? `Ja, tøm kurven hos ${name}` : "Nulstil"}</button>
      <button class="btn" data-action="close-sheet">Behold kurven</button></div>`
    : `<h2>Kurven er tom</h2><p class="muted">Der ligger ingen varer hos ${name}.</p>
      <button class="btn" data-action="close-sheet">Luk</button>`);
}

async function emptyCart(store, onlyIfEmpty = false) {
  if (!(await unlockStores())) return;
  closeSheet();
  try {
    await busy(`Tømmer kurven hos ${storeName(store)}…`, () => api(`/carts/${store}/empty`, { method: "POST", unlocked: true, body: { confirm: true, only_if_empty: onlyIfEmpty } }));
  } catch { return; } // busy showed the error
  if (state.plan?.sent?.store === store) state.plan.sent = null; // as on the server
  state.carts[store] = { count: 0, own: [], at: Date.now() };
  await loadOrder();
  toast(`Kurven hos ${storeName(store)} er tom ✓`);
  render();
}

/** Without a store login: the list to shop from, in the store's own app or page. */
async function renderShoppingList(plan) {
  if (state.list?.plan_id !== plan.id || state.listFor !== plan) {
    $("#main").innerHTML = `<div class="center"><div class="spinner"></div></div>`;
    try {
      state.list = await fetchList(plan);
      state.listFor = plan;
    } catch (err) {
      if (err.status !== 401) $("#main").innerHTML = `<div class="note">${esc(err.message)}</div>`;
      return;
    }
    if (state.tab !== "indkob") return;
  }
  $("#main").innerHTML = `
    ${purchaseNote(plan)}
    <div class="note">Åbn butikken, og læg varerne i kurven dér. ${sealed() ? "Skal appen gøre det, så log ind på butikken under <b>Indstillinger → Butikker</b>." : "Appen har ikke jeres butikslogin."}</div>
    <div id="goods">${goodsHtml()}</div>
    ${emptiedCard() || emptyAllButton()}
    ${listHtml(plan, shopStore())}`;
  syncTicks();
}

/** The plan's own lines, to tick off. */
const listLine = (i, ticked, lineFor = () => null, unsure = (x) => x.gluten?.status === "uncertain", link = () => "") => `<label class="line buy" ${lineWords(i.name)}><span>${tickBox(i.line, i.name, ticked)}
      ${goodsIcon(i.name, "", "s")}${esc(i.name)}${unsure(i) ? ` ${lineFor(i) ? lineCheck(lineFor(i)) : checkMark(i.gluten?.allergens, glutenReason(i.gluten))}` : ""}${!lineFor(i) && i.allergens?.length ? ` <span class="chip yellow">tjek for ${esc(listed(i.allergens))}</span>` : ""}${productLine(lineFor(i))}${link(lineFor(i))}</span>
      <span class="muted small">${esc(shownAmount(i.line))}</span></label>`;
const listLines = (...how) => state.list.items.map((i) => listLine(i, ...how)).join("");

function listHtml(plan, store) {
  const ticked = tickedItems(plan.id);
  // With its prices fetched, the list can say which product we would buy there.
  const quote = state.plan?.id === plan.id ? state.comparison?.stores.find((q) => q.store === store && q.ok) : null;
  const lineFor = (i) => quote?.lines.find((l) => l.item === i.line);
  const unsure = (i) => {
    const l = lineFor(i);
    return l?.product ? l.status === "tjek" && !isApproved(quote.store, l.product) : i.gluten?.status === "uncertain";
  };
  return `
    ${store === "nemlig" && hasStoreLogin() ? accountHtml(store) : ""}
    <div class="stack" style="margin-bottom:12px"><a class="btn" data-leave="${esc(store)}" href="${STORE_URLS[store]}" target="_blank" rel="noopener noreferrer">Åbn ${esc(storeName(store))}</a>
      <button class="btn" data-action="copy-list">Kopiér listen</button></div>
    ${pantryNote()}
    <h3>Til madplanen</h3>
    <p class="muted small" data-ticks role="status"></p>
    <div class="card">${listLines(ticked, lineFor, unsure, (l) => remaLink(quote, l)) || `<p class="muted">Intet at købe.</p>`}</div>
    <div id="goods-list">${goodsTicks(plan, store)}</div>
    <p class="muted small">${ordinary() ? "" : "Tjek altid, at brød, mel, bagværk og havre er mærket glutenfri."}${allergies().length ? ` Læs alle etiketter for ${esc(listed(allergies()))}.` : ""}</p>`;
}

/** Straight to the product at REMA 1000, whose cart the app cannot fill. */
function remaLink(quote, l) {
  const p = l?.product;
  if (quote?.store !== "rema1000" || !p || !["ok", "tjek"].includes(l.status) || !/^\d+$/.test(p.id)) return "";
  return `<a class="made open" data-leave="rema1000" href="${STORE_URLS.rema1000}/varer/${p.id}" target="_blank" rel="noopener noreferrer">Åbn varen${p.quantity > 1 ? ` (${Number(p.quantity)} stk.)` : ""} ↗</a>`;
}

/** The list for a store whose cart the app cannot fill. */
async function storeListSheet(store) {
  const plan = state.plan;
  await busy("Henter indkøbslisten…", () => ensureList(plan));
  openSheet(`
    <h2>Indkøbsliste til ${esc(storeName(store))}</h2>
    <p class="muted" style="margin-top:0">${store === "rema1000" ? "REMA 1000 spærrer for login fra andre apps, så appen kan ikke fylde kurven." : `Appen er ikke logget ind på ${esc(storeName(store))}. Log ind under <b>Indstillinger → Butikker</b>, hvis appen skal fylde kurven.`}
      ${store === "rema1000" && state.comparison?.stores.some((q) => q.store === store && q.ok) ? "Tryk på <b>Åbn varen</b> ved hver vare, og læg den i kurven dér." : "Åbn butikken, og læg varerne i kurven dér."} Appen kan ikke se, om der ligger varer i kurven i forvejen.</p>
    ${listHtml(plan, store)}`);
  syncTicks();
}

document.addEventListener("focusin", (e) => { if (e.target.id === "invite-url") e.target.select(); });

const lineKey = (l) => l.grocery || l.item;
const byPrice = (lines) => [...lines].sort((a, b) => Number(b.product?.line_total || 0) - Number(a.product?.line_total || 0));
let cartOrder = null; // {of: plan and store, keys}: where each line stands while the cart is open

/** The dearest first. New prices do not move the lines under their hands: they are sorted again the
    next time the cart is opened. */
function dearestFirst(lines, of) {
  const sorted = byPrice(lines);
  if (!goods.open.cart || cartOrder?.of !== of) cartOrder = { of, keys: sorted.map(lineKey) };
  cartOrder.keys.push(...sorted.map(lineKey).filter((k) => !cartOrder.keys.includes(k)));
  return sorted.sort((a, b) => cartOrder.keys.indexOf(lineKey(a)) - cartOrder.keys.indexOf(lineKey(b)));
}

/** One tick for each line, shared by the household. */
const tickBox = (key, name, ticked, count = 1) => `<input type="checkbox" data-buy="${esc(key)}" data-n="${count}" aria-label="${esc(name)} er taget" ${ticked.has(key) ? "checked" : ""}>`;

/** The cart before any prices are found: what will be bought. */
function plainCart(plan) {
  if (state.offline) return "";
  if (state.list?.plan_id !== plan.id || state.listFor !== plan) {
    ensureList(plan).then(() => state.tab === "indkob" && state.plan === plan && redrawPrices()).catch(() => {});
    return `<h3>Kurven</h3>`;
  }
  const ticked = tickedItems(plan.id);
  if (plan.emptied && !(goodsHere() && goodsItems().length)) return `<h3>Kurven</h3>${emptiedCard()}`;
  const added = goodsHere() ? goodsItems().map((g) => ({ good: true, count: g.quantity, price: 0, html: goodsLine(g, ticked, shopStore()) })) : [];
  const count = state.list.items.length + packs(added.map((g) => ({ quantity: g.count })));
  return `<h3>Kurven</h3>${emptiedCard()}
    ${withSearch(`<details class="card" data-section="cart" ${goods.open.cart ? "open" : ""}><summary><span>${plural(count)} <span class="chip" data-ticks></span></span></summary>
      ${cartSearchField() || emptyAllButton()}
      ${dishFolds([...state.list.items.map((i) => ({ item: i.line, count: 1, price: 0, html: listLine(i, ticked) })), ...added])}</details>`, "i kurven", cartSearchAttrs())}`;
}

async function renderShop() {
  const plan = state.plan;
  lookInCarts(); // not awaited: the page is drawn again when it knows
  if (!plan) {
    $("#main").innerHTML = `<div class="hero"><div class="emo">🛒</div><h2>Lav en madplan først</h2>
      <p class="sub">Så finder vi den billigste butik til hele ugen.</p></div>
      <button class="btn primary" data-action="new-plan">Lav ugens madplan</button>
      <div id="goods">${goodsHtml()}</div>
      ${plainStores(true)}`;
    return;
  }
  if (!hasStoreLogin()) return renderShoppingList(plan);
  if (!state.comparisonLoaded) {
    $("#main").innerHTML = `<div class="center"><div class="spinner"></div></div>`;
    try { await loadComparison(); } catch { return; }
    if (state.tab !== "indkob") return;
    renderCta();
  }
  const nothing = plan.emptied && !plan.purchase && goodsHere() && !goodsItems().length;
  const c = nothing ? null : state.comparison; // fees for an empty cart say nothing
  const looking = findingPrices();
  if (nothing) {
    $("#main").innerHTML = `${savedCheckout() ? cartNote() : ""}<div id="plain-cart">${plainCart(plan)}</div>
      <div id="goods">${goodsHtml()}</div>
      ${plainStores()}`;
    return;
  }
  if (!c) {
    const early = nightPricesHtml(looking);
    keepSearchField(() => { $("#main").innerHTML = `${askNote()}${early || `<div class="hero"><div class="emo">⚖️</div><h2>${looking ? "Finder den billigste butik…" : "Find den billigste butik"}</h2>
      <p class="sub">${looking ? "Det kan tage et minut. I kan bruge siden og ændre listen imens." : "Vi prissætter hele ugens indkøb i jeres butikker, inkl. levering, og ser hvad der er udsolgt."}</p></div>`}
      ${state.offline ? `<div class="note">Ingen forbindelse lige nu.</div>` : plan.purchase || weekOver(plan) ? `<button class="btn" data-action="compare" ${looking ? "disabled" : ""}>${looking ? "Finder priser…" : "Find priser"}</button>` : ""}
      <div id="goods">${goodsHtml()}</div>
      <div id="plain-cart">${plainCart(plan)}</div>
      ${plainStores()}`; });
    showTicks();
    return;
  }
  const sel = selectedQuote();
  const byPrice = [...c.stores].sort((a, b) => (b.ok - a.ok) || Number(a.estimated_total) - Number(b.estimated_total));
  const quotes = preferredFirst(byPrice, (q) => q.store);
  const preferred = quotes.find((q) => q.store === preferredStore());
  const storeChip = (q) => {
    if (!preferred) return q.store === c.recommended ? `<span class="chip green">Anbefalet</span>` : "";
    if (q === preferred) return `<span class="chip green">Foretrukken</span>`;
    const saved = preferred.ok ? Number(preferred.total) - Number(q.total) : 0;
    return saved > 0 ? `<span class="chip">${kr(saved)} billigere</span>` : "";
  };

  const storeCards = quotes.map((q) => {
    if (!q.ok) {
      return `<div class="card store bad"><div class="radio"></div><div><b>${esc(storeName(q.store))}</b>
        <div class="facts">${esc(friendlyStoreError(q.error))}</div></div>${cartLink(q.store)}${storeCart(q.store)}</div>`;
    }
    const fees = Object.entries(q.fees || {}).map(([k, v]) => `${k} ${kr(v)}`).join(", ");
    return `<div class="card store ${q.store === sel?.store ? "sel" : ""}" data-action="pick-store" data-store="${esc(q.store)}">
      <div class="radio"></div>
      <div><b>${esc(storeName(q.store))}</b> ${storeChip(q)}
        ${q.delivery_mode === "pickup" ? `<span class="chip">Hentes selv${q.pickup_store ? ": " + esc(q.pickup_store) : ""}</span>` : ""}
        <div class="facts"><span>${fees ? "inkl. " + esc(fees) : "ingen gebyrer"}</span>
          ${q.missing.length ? `<span style="color:var(--red)">${q.missing.length} udsolgt</span>` : `<span>alt på lager</span>`}
          ${q.needs_check.length ? `<span style="color:var(--yellow)">${q.needs_check.length} tjek</span>` : ""}
          ${q.minimum_met === false ? `<span style="color:var(--red)">under minimum ${kr(q.minimum_order)}</span>` : ""}</div></div>
      <div class="total">${kr(q.total)}${cartLink(q.store)}</div>
      ${storeCart(q.store)}
    </div>`;
  });

  let detail = "";
  let cartList = "";
  if (sel) {
    const tjek = sel.lines.filter((l) => l.status === "tjek");
    const missing = sel.lines.filter((l) => l.status === "mangler");
    const notGf = sel.lines.filter((l) => l.status === "ikke_glutenfri" && !l.withdrawn); // those have their own warning
    const ok = dearestFirst(inCart(sel), `${plan.id}|${sel.store}`);
    const ticked = tickedItems(plan.id);
    if (state.list?.plan_id !== plan.id) ensureList(plan).then(() => state.tab === "indkob" && renderShop()).catch(() => {});
    detail = `
      ${pantryNote()}
      ${tjek.length ? `<h3>${tjek.some(onlyGlutenDoubt) ? "Usikker på gluten" : "Tjek etiketten"}</h3>
        <p class="muted small">Kommer først i kurven, når I har sagt god for dem. Svaret huskes.</p>
        <div class="card">${tjek.map((l) => checkLine(sel.store, l)).join("")}</div>` : ""}
      ${favouritesMissing(sel)}
      ${missing.length ? `<h3>Udsolgt eller mangler</h3>
        <div class="card">${missing.map((l) => `<div class="line"><div>${goodsIcon(lineName(l.item), "", "s")}${esc(lineName(l.item))}
          <div class="p">${esc([shownAmount(l.item), l.note || "Ikke på lager lige nu"].filter(Boolean).join(" · "))}</div></div>${swapButton(sel.store, l, "Vælg selv")}</div>${insteadHtml(sel.store, l)}`).join("")}</div>` : ""}
      ${notGf.length ? `<h3>${allergies().length ? "Passer ikke til jer" : "Ikke glutenfri"}</h3>
        <div class="card">${notGf.map((l) => `<div class="line"><div>${goodsIcon(lineName(l.item), "", "s")}${esc(lineName(l.item))}
          <div class="p">${esc(l.note || "Kun varer med gluten fundet. Kommer ikke i kurven.")}</div></div><span class="chip red">${esc(listed(l.gluten?.allergens || []) || "gluten")}</span></div>`).join("")}</div>` : ""}
      ${emptiedCard()}`;
    cartList = withSearch(`<details class="card" data-section="cart" ${goods.open.cart ? "open" : ""}><summary><span>${plural(packs(ok))} i madplanen · ${kr(linesPrice(ok))}<span class="chip" data-ticks></span></span></summary>
        ${cartSearchField() || emptyAllButton()}
        ${dishFolds(ok.map((l) => cartRow(sel.store, l, ticked)))}
      </details>`, "i kurven", cartSearchAttrs());
  }

  setTimeout(() => { showTicks(); findInstead(sel); loadOrganic(sel); });
  keepSearchField(() => { $("#main").innerHTML = `
    ${askNote()}
    ${withdrawnHtml(sel)}
    <h3>Butik</h3>
    ${storeCards.join("")}
    <div id="organic">${organicHtml(sel)}</div>
    <div id="goods">${goodsHtml()}</div>
    ${detail}
    ${cartList ? purchaseNote(plan, cartList) : purchaseNote(plan)}
    <button class="btn ghost" data-action="compare" ${looking ? "disabled" : ""}>${looking ? "Opdaterer priser og lager…" : "↻ Opdater priser og lager"}</button>`; });
}

// "bilkatogo: ... Kør: handle-mcp login bilkatogo" is for a terminal. Here the login is in the app.
function offerError(err) {
  const m = String(err).match(/handle-mcp login (\w+)/);
  return m ? `Log ind på ${storeName(m[1])} under Indstillinger → Butikker for at se tilbud derfra.` : err;
}

function friendlyStoreError(err) {
  if (!err) return "Kunne ikke hentes.";
  if (/403|region|forbidden/i.test(err)) return "Butikken afviser vores server lige nu.";
  if (/login|log ind|auth/i.test(err)) return "Log ind på butikken under Indstillinger → Butikker.";
  return err;
}

// A step's guide: one part per line, each starting with an icon (see src/madplan/guides.py).
const GUIDE_ICONS = { "🔪": "Sådan gør du", "👀": "Se efter", "💡": "Tip", "🧊": "Opbevaring", "🌾": "Gluten", "🔥": "Opvarmning" };
const GUIDE_CLASS = { "🔪": "how", "👀": "done", "💡": "tip", "🧊": "keep", "🌾": "gluten", "🔥": "heat" };

function guideHtml(text) {
  const mark = (t) => esc(t)
    .replace(/(\d+(?:[,-]\d+)*\s*(?:min|sek|timer?)\b)/g, `<span class="g-num">⏱️ $1</span>`)
    .replace(/((?:ca\.\s*)?\d+\s*°C)/g, `<span class="g-num">🌡️ $1</span>`)
    .replace(/(\d+(?:[,-]\d+)*\s*(?:cm|mm|dl|spsk|tsk)\b)/g, `<span class="nowrap">$1</span>`);
  const parts = []; // lines in a row with the same icon share one box
  for (const line of text.split("\n").filter((l) => l.trim())) {
    const icon = Object.keys(GUIDE_ICONS).find((i) => line.startsWith(i)) || "🔪";
    const body = line.startsWith(icon) ? line.slice(icon.length).trim() : line.trim();
    if (parts.at(-1)?.icon === icon) parts.at(-1).lines.push(body);
    else parts.push({ icon, lines: [body] });
  }
  return parts.map(({ icon, lines }) => `<div class="g-part g-${GUIDE_CLASS[icon]}"><span class="g-ico" aria-hidden="true">${icon}</span>
    <div><div class="g-label">${GUIDE_ICONS[icon]}</div>${lines.map((l) => `<p>${mark(l)}</p>`).join("")}</div></div>`).join("");
}

// Traces of gluten are fine with coeliac disease (Sundhedsstyrelsen), so only those who have said
// that they do not tolerate them are told.
const minTraces = () => allergies().includes("gluten");
const glutenReason = (g) => (minTraces() ? g?.reason : g?.reason?.replace(/^Kan indeholde spor af gluten\. /, "")) || "";
function traceChip(g) {
  return minTraces() && g?.trace && g.status === "safe" ? ` <span class="chip" title="${esc(g.reason)}">kan indeholde spor</span>` : "";
}

/** The cart was filled before the gluten was found, so the product is still in it. */
function inFilledCart(store, id) {
  const filled = savedCheckout();
  return !state.plan?.purchase && filled?.store === store && filled.added?.[id]
    ? `<div class="note red" style="margin:8px 0"><b>Den ligger i kurven, appen har fyldt.</b> Fyld kurven igen, eller fjern den hos butikken, før I betaler.</div>` : "";
}

/** Products you have approved that the app stopped, because the ingredient list names gluten. One
    that needs a new look at the label is shown with the others to check instead. */
function withdrawnHtml(q) {
  const lines = (q?.lines || []).filter((l) => l.withdrawn && l.withdrawn.id !== l.product?.id);
  if (!lines.length) return "";
  return `<h3>⚠️ Ikke længere godkendt</h3><div class="card">${lines.map((l) => {
    const w = l.withdrawn;
    const oldCart = inFilledCart(q.store, w.id);
    const other = l.product && `${[l.product.brand, calm(l.product.name)].filter(Boolean).join(" · ")}`;
    return `<div class="check"><div>${goodsIcon(w.name, "", "s")}<b>${esc([w.brand, calm(w.name)].filter(Boolean).join(" · "))}</b> <span class="chip red">${esc(listed(l.gluten?.allergens || []) || "gluten")}</span></div>
      <div class="muted small">${esc(w.reason)}</div>${declarationHtml(w, q.store)}
      ${oldCart}
      <div class="small">${other ? `Til ${esc(lineName(l.item))} har appen valgt <b>${esc(other)}</b> i stedet.${l.status === "tjek" ? " Tjek dens etiket." : ""}`
        : `${oldCart ? "" : "Den kommer ikke i kurven. "}${l.grocery ? "Vælg en anden vare." : "Appen fandt ingen anden her. Vælg selv en vare, eller byt retten ud."}`}</div>
      <div class="btns">${l.grocery ? `<button class="btn small primary" data-good="pick" data-id="${esc(l.grocery)}" data-store="${esc(q.store)}">Vælg en anden</button>` : ""}
        ${oldCart ? "" : `<button class="btn small" data-action="unapprove" data-store="${esc(q.store)}" data-id="${esc(w.id)}">Fjern godkendelsen</button>`}</div></div>`;
  }).join("")}</div>`;
}

async function unapprove(store, id) {
  await busy("Gemmer…", async () => {
    takeChecked(await api(`/profile/blocked-products/${encodeURIComponent(store)}/${encodeURIComponent(id)}`, { method: "POST" }));
  });
  for (const l of state.comparison?.stores.find((s) => s.store === store)?.lines || []) {
    if (l.withdrawn?.id === id) l.withdrawn = null;
  }
  await loadOrder(); // a filled cart may be out of date now
  toast("Godkendelsen er fjernet. Appen køber ikke varen.");
  afterCheckChange();
}

/** Nothing else to look for on this label: then they answer yes or no to gluten. */
const onlyGlutenDoubt = (l) => !ordinary() && !allergies().length && !l.gluten?.allergens?.length;

function checkLine(store, l) {
  const approved = isApproved(store, l.product);
  const p = l.product;
  return `<div class="check">
    <div>${productPic(store, p, goodsIcon(lineName(l.item)), "s")}<b>${esc(calm(p?.name) || lineName(l.item))}</b> ${p ? `<span class="muted small">${kr(p.line_total)}</span>` : ""}</div>
    ${p?.brand || shownSize(p?.size) ? `<div class="muted small">${esc([p.brand, shownSize(p.size)].filter(Boolean).join(" · "))}</div>` : ""}
    ${l.withdrawn?.id === p?.id && !approved
      ? `<div class="note red" style="margin:8px 0">⚠️ ${esc(l.gluten?.reason || l.note || "")}</div>${inFilledCart(store, p.id)}`
      : `<div class="muted small">${boughtFor(l.item, p) ? `Til ${esc(lineName(l.item))}. ` : ""}${esc(glutenReason(l.gluten) || l.note || "")}</div>`}
    ${declarationHtml(p, store)}
    <div class="btns">${approved
      ? `<span class="chip green">✓ Godkendt, kommer i kurven</span>`
      : p ? `<button class="btn small primary" data-action="approve" data-store="${esc(store)}" data-item="${esc(l.item)}" data-id="${esc(p.id)}">✓ ${onlyGlutenDoubt(l) ? "Uden gluten" : "Etiketten er i orden"}</button>
             <button class="btn small danger" data-action="block" data-store="${esc(store)}" data-item="${esc(l.item)}" data-id="${esc(p.id)}">${onlyGlutenDoubt(l) ? "✗ Har gluten" : "Aldrig denne"}</button>` : ""}
      ${swapButton(store, l)}</div>
  </div>`;
}

/** ``again``: ask the stores about everything, also what they answered a moment ago. */
async function compare(again = false) {
  if (!(await unlockStores())) return;
  if (!state.plan) return;
  if (findingPrices()) return priceLook.promise;
  const { id } = state.plan;
  const look = { id };
  priceLook = look;
  const current = () => priceLook === look && state.plan?.id === id;
  if (!state.comparison) showNightPrices(look, current); // not awaited: the stores are asked meanwhile
  look.promise = (async () => {
    let error = null;
    try {
      const fresh = await freshPrices(id, current, again);
      if (current()) Object.assign(state, { comparison: fresh, comparisonLoaded: true, nightPrices: null });
    } catch (err) { error = err; }
    const shown = current();
    if (priceLook === look) priceLook = null;
    if (!shown || error?.status === 401) return; // another week, or the login is shown
    if (state.order) await loadOrder().catch(() => {}); // something in the cart may no longer be safe
    if (state.plan?.id !== id) return;
    toast(error ? error.message || String(error) : "Priser og lager er opdateret", !!error);
    if (!error && !goodsPriced()) priceGoods(); // changed while the stores were asked
    redrawPrices();
  })();
  redrawPrices();
  return look.promise;
}

/** The night's prices at once, only to look at. They are kept apart from state.comparison, so
 *  nothing can be put in a cart, approved or swapped from them. */
async function showNightPrices(look, current) {
  try {
    const { stores } = await api(`/plans/${look.id}/night-prices`);
    if (!stores.length || !current() || state.comparison) return;
    state.nightPrices = { plan: look.id, stores };
    redrawPrices();
  } catch { /* the stores' own answer is on its way */ }
}

function nightPricesHtml(looking) {
  const night = state.nightPrices;
  if (!night || night.plan !== state.plan?.id) return "";
  const stores = preferredFirst([...night.stores].sort((a, b) => Number(a.estimated_total) - Number(b.estimated_total)), (q) => q.store);
  const from = when(stores.map((q) => q.prices_from).sort()[0]);
  return `<div class="card" id="night-prices"><h3 style="margin-top:0">Foreløbige priser</h3>
    <p class="muted small">Hentet ${esc(from)}, uden levering og daglivarer. ${looking ? "Appen tjekker pris og lager hos butikkerne nu." : "Butikkerne er ikke tjekket. Tryk på Find priser, før I handler."}</p>
    ${stores.map((q) => `<details data-section="night-${esc(q.store)}" ${goods.open[`night-${q.store}`] ? "open" : ""}>
      <summary><span>${esc(storeName(q.store))} · ca. ${kr(q.products_total)}<small class="made">${plural(q.lines.length)}${q.not_found.length ? ` · ${q.not_found.length} ikke fundet` : ""}</small></span></summary>
      ${byPrice(q.lines).map((l) => `<div class="line"><div>${goodsIcon(lineName(l.item), "", "s")}${esc(calm(l.product.name))} ${l.product.quantity > 1 ? `<b>× ${l.product.quantity}</b>` : ""}
        ${l.check ? checkMark() : ""}
        <div class="p">${esc([l.product.brand, shownSize(l.product.size), boughtFor(l.item, l.product)].filter(Boolean).join(" · "))}</div></div><span class="price">${kr(l.product.line_total)}</span></div>`).join("")}
      ${q.not_found.length ? `<p class="muted small">Ikke fundet endnu: ${esc(q.not_found.map(lineName).join(", "))}.</p>` : ""}
    </details>`).join("")}</div>`;
}

const PRICE_WAIT = 180e3; // most answer within a minute. Then the button is free again
let priceLook = null; // the look at prices and stock that is running: {id: the plan, promise}
const findingPrices = () => !!priceLook && priceLook.id === state.plan?.id;

/** The server says 409 when they changed something the prices depend on meanwhile: ask again, so
    an old answer never replaces their change. */
async function freshPrices(id, current, again) {
  for (let left = 2; ; left--) {
    try {
      return await api(`/plans/${id}/compare${again ? "?again=true" : ""}`, { method: "POST", unlocked: true, timeout: PRICE_WAIT });
    } catch (err) {
      if (err.status !== 409 || !left || !current()) throw err;
    }
  }
}

/** Draw again under their hands: the goods they may be changing stay at the same place. */
function redrawPrices() {
  if ($("#tabs").hidden || guide.kind || !["uge", "indkob"].includes(state.tab)) return;
  const top = () => $("#goods")?.getBoundingClientRect().top;
  const before = window.scrollY > 0 ? top() : undefined;
  render();
  if (before !== undefined && top() !== undefined) window.scrollBy(0, top() - before);
}

function findLine(store, item, id) {
  return state.comparison.stores.find((s) => s.store === store)?.lines.find((l) => l.item === item && l.product?.id === id);
}

function afterCheckChange() {
  if ($("#order-sheet")) orderSheet();
  render();
}

// Only the checked products: other settings may have edits that are not saved yet.
function takeChecked({ approved_products, blocked_products }) {
  for (const p of [state.profile, state.savedProfile]) Object.assign(p, clone({ approved_products, blocked_products }));
}

async function approve(store, item, id) {
  const l = findLine(store, item, id);
  if (!l?.product) return;
  await busy("Gemmer…", async () => {
    takeChecked(await api("/profile/approved-products", {
      method: "POST", body: { store, product_id: l.product.id, name: l.product.name, brand: l.product.brand, known_gluten: l.product.names || null, checked_for: allergies(), declaration: l.product.declaration || declared.get(`${store}:${l.product.id}`) || null },
    }));
  });
  await loadOrder(); // a filled cart may be out of date now
  toast("Godkendt. Appen husker varen.");
  afterCheckChange();
}

/** Other products for what they said no to, once they are done answering: they can still undo. */
const refusals = { timer: null, plan: false, goods: false };
function findOthers(l) {
  refusals[l.grocery ? "goods" : "plan"] = true;
  clearTimeout(refusals.timer);
  refusals.timer = setTimeout(async () => {
    const { plan, goods: ours } = refusals;
    Object.assign(refusals, { plan: false, goods: false });
    try {
      if (plan) await compare();
      if (ours) await priceGoods();
      if ($("#order-sheet")) orderSheet();
    } catch (err) { toast(err.message || String(err), true); }
  }, 5000);
}

async function block(store, item, id) {
  const l = findLine(store, item, id);
  if (!l?.product) return;
  const path = `/profile/blocked-products/${encodeURIComponent(store)}/${encodeURIComponent(l.product.id)}`;
  const before = { status: l.status, note: l.note };
  await busy("Gemmer…", async () => takeChecked(await api(path, { method: "POST" })));
  l.status = "ikke_glutenfri";
  l.note = "I har sagt nej til varen. Appen finder en anden.";
  await loadOrder(); // a filled cart may be out of date now
  toast("Varen købes ikke. Appen finder en anden.", false, { text: "Fortryd", async run() {
    takeChecked(await api(path, { method: "DELETE" }));
    Object.assign(l, before);
    await loadOrder();
    afterCheckChange();
  } });
  afterCheckChange();
  findOthers(l);
}
