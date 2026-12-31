// The offers tab.
"use strict";

// Tilbud ------------------------------------------------------------------------------------

// The server keeps the offers and fetches new ones in the background, so it always answers at once
// (wait=false) with what it has. We ask when the app opens, and look again while a store is slow.
const offers = {
  job: null, // the question that is on its way ...
  jobKey: null, // ... and what it was asked for
  at: 0, // when we last asked
  stores: {}, // {store: {updated, updating, error}}
  marks: "", // changes when the server has new offers
  timer: 0,
  until: 0, // stop looking for new ones then
};
const FIRST_OFFERS = 3; // under each heading, until they tap "Vis flere"
const OFFERS_LOOK = 3000; // ms between two looks while a store is being fetched
const OFFERS_GIVE_UP = 6 * 60e3;
const OFFERS_SOON = 60e3; // opening the tab asks again after this
const OFFERS_LATER = 10 * 60e3; // coming back to the app asks again after this

/** What the offers depend on in the settings: all but what surely does not matter. */
function offersProfile() {
  const { household_name, guide_step, likes, wishes, favourite_recipes, excluded_recipes, rules, ...rest } = state.savedProfile || {};
  return JSON.stringify(rest);
}
// The plan's dishes decide what is at the top, so another plan or a swapped dish asks again. So does
// another allergy: offers rated for the old settings are never shown.
const offersKey = () => `${state.plan ? `${state.plan.id}:${(state.plan.dinners || []).map((d) => d.recipe_id).join()}` : ""}|${offersProfile()}`;
const offersReady = () => !!state.offers && state.offersKey === offersKey();
const offersUpdating = () => Object.values(offers.stores).some((s) => s.updating);

function forgetOffers() {
  state.offers = null;
  state.offersError = null;
  state.homeOffers = null;
  offers.job = offers.jobKey = null; // an answer on its way was made for the old settings
  offers.at = 0;
}

/** Get the offers before anyone asks for them. Never awaited: the app is used meanwhile. */
function preloadOffers() {
  if (!state.me || state.offline || guide.kind || document.hidden) return;
  loadOffers().catch(() => {});
}
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && state.offers && Date.now() - offers.at > OFFERS_LATER) preloadOffers();
});

/** Ask for the food. Two who ask for the same at once share the answer. */
async function loadOffers(refresh = false) {
  await (profileDirty() ? saveProfile() : saving); // the server must know the newest allergies
  const key = offersKey();
  if (offers.job && offers.jobKey === key && !refresh) return offers.job;
  offers.jobKey = key;
  const job = offers.job = fetchOffers(key, refresh).finally(() => { if (offers.job === job) offers.job = null; });
  return job;
}

async function fetchOffers(key, refresh) {
  const query = new URLSearchParams({ wait: "false" });
  if (state.plan) query.set("plan_id", state.plan.id);
  if (refresh) query.set("refresh", "true");
  const current = () => offers.jobKey === key && offersKey() === key;
  let res;
  try {
    res = await api(`/offers/tab?${query}`);
  } catch (err) {
    if (err.status === 401 || !current()) return;
    if (!offersReady()) Object.assign(state, { offers: [], homeOffers: null, offersKey: key });
    state.offersError = err.message;
    offers.at = 0; // ask again the next time the tab is opened
    return drawOffers();
  }
  if (!current()) return;
  if (state.offersKey !== key) state.homeOffers = null;
  Object.assign(state, { offers: res.offers, offersError: null, offersKey: key });
  offers.at = Date.now();
  setOfferStatus(res);
  drawOffers();
  loadHomeOffers(key).then(watchOffers); // not awaited: the food never waits for it
}

/** Soap, toilet paper ... */
async function loadHomeOffers(key) {
  let res;
  try {
    res = await api("/offers/household?wait=false");
  } catch {
    res = { offers: state.homeOffers || [], errors: ["failed"] };
  }
  if (offersKey() !== key || !state.offers) return;
  state.homeOffers = res.offers;
  state.homeOffersError = !!res.errors?.length;
  drawOffers();
}

function setOfferStatus({ stores, marks }) {
  offers.stores = stores;
  const now = JSON.stringify(marks);
  if (now === offers.marks) return false;
  offers.marks = now;
  if (state.tab === "indkob" && $("#goods")) loadGoodsOffers();
  return true;
}

/** While a store is being fetched: look for its offers now and then. */
function watchOffers() {
  clearTimeout(offers.timer);
  if (!offersUpdating()) return void (offers.until = 0);
  offers.until ||= Date.now() + OFFERS_GIVE_UP;
  if (Date.now() > offers.until) {
    offers.until = 0;
    Object.values(offers.stores).forEach((s) => { s.updating = false; });
    return drawOffers();
  }
  offers.timer = setTimeout(async () => {
    if (document.hidden || !state.offers) return watchOffers();
    let res;
    try { res = await api("/offers/status"); } catch (err) { return err.status === 401 ? undefined : watchOffers(); }
    if (setOfferStatus(res)) loadOffers().catch(() => {}); // it goes on looking when they are here
    else {
      drawOffers();
      if (state.tab === "indkob" && !offersUpdating()) redrawGoods();
      watchOffers();
    }
  }, OFFERS_LOOK);
}

/** "i dag kl. 05.12" */
function when(iso) {
  const d = new Date(iso);
  const days = Math.round((new Date().setHours(12, 0, 0, 0) - new Date(d).setHours(12, 0, 0, 0)) / 864e5);
  const day = days === 0 ? "i dag" : days === 1 ? "i går" : d.toLocaleDateString("da-DK", { day: "numeric", month: "short" });
  return `${day} kl. ${d.toLocaleTimeString("da-DK", { hour: "2-digit", minute: "2-digit" })}`;
}

/** One time when the stores were fetched together, and otherwise one for each. */
function offersUpdated() {
  const known = Object.entries(offers.stores).filter(([, s]) => s.updated);
  if (!known.length) return "";
  const times = known.map(([, s]) => Date.parse(s.updated));
  const oldest = known[times.indexOf(Math.min(...times))][1].updated;
  return Math.max(...times) - Math.min(...times) < 10 * 60e3 ? `Opdateret ${when(oldest)}`
    : `Opdateret: ${known.map(([name, s]) => `${storeName(name)} ${when(s.updated)}`).join(" · ")}`;
}

function offersStatusHtml() {
  const line = [offersUpdated(), offersUpdating() ? "Henter nye tilbud…" : ""].filter(Boolean).join(" · ");
  const failed = Object.entries(offers.stores).filter(([, s]) => s.error && !s.updating).map(([name, s]) => {
    const hint = offerError(s.error);
    return hint !== s.error ? hint : `${storeName(name)} svarer ikke lige nu. ${s.updated ? `Tilbuddene er fra ${when(s.updated)}.` : "Appen prøver igen senere."}`;
  });
  return `${line ? `<p class="muted small offers-updated">${esc(line)}</p>` : ""}
    ${[...(state.offersError ? [state.offersError] : []), ...failed].map((e) => `<div class="note">${esc(e)}</div>`).join("")}`;
}

/** The store whose offers are shown. All of them are only for comparing. */
function offerStore() {
  const now = state.offerStore || shopStore();
  return now !== "alle" && [...state.offers, ...(state.homeOffers || [])].some((o) => o.store === now) ? now : "alle";
}

function offerStoresHtml() {
  const stores = [...new Set([...state.offers, ...(state.homeOffers || [])].map((o) => o.store))];
  const now = offerStore();
  return stores.length > 1 ? `<div class="filters">
      <button data-action="offer-store" data-store="alle" class="${now === "alle" ? "on" : ""}">Alle</button>
      ${stores.map((s) => `<button data-action="offer-store" data-store="${esc(s)}" class="${now === s ? "on" : ""}">${esc(storeName(s))}</button>`).join("")}
    </div>` : "";
}

/** New offers on the screen. Only what changed, so a search being typed keeps its focus. */
function drawOffers() {
  if (state.tab !== "tilbud" || !$("#offer-list") || !offersReady()) return;
  const parts = { "#offer-status": offersStatusHtml(), "#offer-stores": offerStoresHtml(), "#offer-list": offerList() };
  for (const [id, html] of Object.entries(parts)) {
    const el = $(id);
    if (el.drawn !== html) el.innerHTML = el.drawn = html;
  }
}

async function renderOffers() {
  if (!offersReady() || profileDirty()) {
    $("#main").innerHTML = `<div class="center"><div class="spinner"></div><p class="muted">Finder ugens tilbud…</p></div>`;
    for (let n = 0; n < 3 && (!offersReady() || !n); n++) await loadOffers(); // again: the settings changed meanwhile
    if (state.tab !== "tilbud" || !offersReady()) return;
  } else if (Date.now() - offers.at > OFFERS_SOON) loadOffers().catch(() => {}); // not awaited: draws what is new
  $("#main").innerHTML = `
    <div id="offer-status" aria-live="polite"></div>
    ${allergies().length ? `<p class="muted small" style="margin-top:0">Mad med ${esc(listed(allergies()))} i navnet er skjult. Butikkens tilbud siger ikke altid alt, så læs etiketten.</p>` : ""}
    <input type="search" id="offer-search" aria-label="Søg i tilbud" placeholder="Søg i tilbud" value="${esc(state.offerSearch)}">
    <div class="spacer" style="height:8px"></div>
    <div id="offer-stores"></div>
    <div id="offer-list"></div>
    <button class="btn" data-action="reload-offers">Hent tilbud igen</button>`;
  drawOffers();
  $("#offer-search").addEventListener("input", (e) => {
    state.offerSearch = e.target.value;
    drawOffers();
  });
}

/** "Hent tilbud igen": the old ones stay on the screen meanwhile. */
async function reloadOffers() {
  await loadOffers(true);
  if (!state.offersError && !offersUpdating()) toast("Tilbuddene er lige blevet hentet");
}

function offerList() {
  const now = offerStore();
  const inStore = (o) => now === "alle" || o.store === now;
  if (!state.offers.length && !state.homeOffers?.length && offersUpdating()) {
    return `<div class="center"><div class="spinner"></div><p class="muted">Henter ugens tilbud fra butikkerne. Det kan tage et par minutter første gang.</p></div>`;
  }
  const food = state.offers.filter(inStore);
  const home = [...food.filter((o) => o.section === "home"), ...(state.homeOffers || []).filter(inStore)];
  const q = state.offerSearch.trim().toLowerCase();
  if (q) {
    const found = [...food.filter((o) => o.section !== "home"), ...home].filter((o) =>
      [o.name, o.brand, o.kind, ...o.dishes].some((t) => (t || "").toLowerCase().includes(q)));
    return found.length ? `<div class="card offers">${found.map(offerRow).join("")}</div>` : `<p class="center muted">Ingen tilbud fundet.</p>`;
  }

  const plan = food.filter((o) => o.section === "plan");
  const best = plan.filter((o) => o.best_in_store);
  const extras = food.filter((o) => o.section === "extras");
  const breakfast = food.filter((o) => o.section === "breakfast");
  const saving = food.filter((o) => o.section === "saving");
  const other = food.filter((o) => o.section === "other");
  const labelled = home.filter((o) => o.allergy).sort((a, b) => (b.percent || 0) - (a.percent || 0));
  const unknown = home.filter((o) => !o.allergy);
  return `
    <h3>Til madplanen</h3>
    ${plan.length ? moreOffers("plan", [...best, ...plan.filter((o) => !o.best_in_store)])
      : `<p class="muted small offers-empty">${state.plan ? "Ingen af madplanens varer er på tilbud." : "Lav en madplan, så står dens varer her."}</p>`}
    ${extras.length ? `<h3>Tilbehør</h3>${moreOffers("extras", extras)}` : ""}
    ${breakfast.length ? `<h3>Morgenmad</h3>${moreOffers("breakfast", breakfast)}` : ""}
    ${saving.length ? `<h3>Største besparelser</h3>${moreOffers("saving", saving)}` : ""}
    <h3>Til hjemmet</h3>
    ${labelled.length ? moreOffers("home", labelled) : ""}
    ${!state.homeOffers || (!home.length && offersUpdating()) ? `<p class="muted small offers-empty">Henter sæbe, papir og opvask…</p>`
      : state.homeOffersError ? `<p class="muted small offers-empty">Sæbe, papir og opvask kunne ikke hentes fra alle butikker.</p>`
      : !labelled.length ? `<p class="muted small offers-empty">Ingen varer med allergimærke på tilbud.</p>` : ""}
    ${foldedOffers("unknown", "Allergi ikke oplyst", unknown, "Butikken oplyser ikke parfume eller allergimærke. Tjek pakken.")}
    ${other.length ? `<h3>Uden normalpris</h3>${foldedOffers("other", "Andre tilbud", other)}` : ""}`;
}

/** The first offers, and a button for the rest. */
function firstOffers(id, list) {
  const all = state.offersOpen.has(`all:${id}`);
  const rest = list.length - FIRST_OFFERS;
  return `${(all ? list : list.slice(0, FIRST_OFFERS)).map(offerRow).join("")}
    ${rest > 0 ? `<button class="btn ghost" data-action="offers-more" data-id="all:${id}">${all ? "Vis færre" : `Vis flere (${rest})`}</button>` : ""}`;
}

const moreOffers = (id, list) => `<div class="card offers">${firstOffers(id, list)}</div>`;

function foldedOffers(id, title, list, note = "") {
  return list.length ? `<details class="card offers" data-offers="${id}" ${state.offersOpen.has(id) ? "open" : ""}>
    <summary>${title} (${list.length})</summary>
    ${note ? `<p class="muted small">${note}</p>` : ""}${firstOffers(id, list)}</details>` : "";
}

const perPiece = (o) => Number(o.multi.total) / o.multi.count;

function offerRow(o) {
  const chips = [
    o.section === "home" && o.allergy ? `<span class="chip green">${esc(o.allergy)}</span>` : "",
    o.section !== "home" && o.gluten?.status === "uncertain" ? checkMark(o.gluten.allergens) : "",
    o.section !== "home" || o.aisle === "kolonial" ? traceChip(o.gluten) : "",
    !o.available ? `<span class="chip red">udsolgt</span>` : "",
    o.price_note ? `<span class="chip ${o.price_good ? "green" : ""}">${o.price_good ? "laveste pris" : "set billigere"}</span>` : "",
    o.rule_note ? `<span class="chip yellow">${esc(o.rule_note)}</span>` : "",
  ].join(" ").trim();
  return `<button class="offer" data-action="open-offer" data-store="${esc(o.store)}" data-id="${esc(o.id)}">
    <span class="pct">${productPic(o.store, o, goodsIcon(o.name, o.aisle, "", o.drink))}${o.percent ? `-${o.percent}%` : offerSaving(o)}</span>
    <span class="what"><b>${esc(o.title)}</b>
      <small>${[o.short_size, o.brand === storeName(o.store) && offerStore() === "alle" ? "" : o.brand, offerStore() === "alle" ? storeName(o.store) : ""].filter(Boolean).map(esc).join(" · ")}</small>
      ${o.dishes.length ? `<small class="dish">${esc(o.dishes.join(", "))}</small>` : ""}
      ${chips ? `<span class="tags">${chips}</span>` : ""}</span>
    <span class="price"><b>${o.multi ? `${o.multi.count} for ${kr(o.multi.total)}` : kr(o.price)}</b>
      ${o.multi ? `<small>1 stk. ${kr(o.price)}</small>` : o.normal_price ? `<small class="before">${kr(o.normal_price)}</small>` : ""}</span>
  </button>`;
}

/** Every offer fetched so far. */
const knownOffers = () => [...(state.offers || []), ...(state.homeOffers || [])];

function openOffer(store, id) {
  const o = knownOffers().find((x) => x.store === store && x.id === id);
  if (!o) return;
  const food = o.section !== "home" || o.aisle === "kolonial";
  const facts = [
    ["Butik", storeName(o.store)],
    ["Mærke", o.brand],
    ["Størrelse", o.size],
    ["Pris", o.multi ? `${o.multi.count} for ${kr(o.multi.total)} (${kr(perPiece(o))} pr. stk.)` : kr(o.price)],
    ["Normalpris", o.normal_price == null ? "Ikke oplyst" : kr(o.normal_price)],
    ["Du sparer", o.percent ? `${o.percent}%${offerSaving(o).endsWith("kr") ? ` (${offerSaving(o).slice(1)})` : ""}${o.multi ? `, når du køber ${o.multi.count}` : ""}` : ""],
    ["Prishistorik", o.price_note],
    ["Højst", o.max_per_order ? `${o.max_per_order} stk.` : ""],
    ["Gælder til", o.offer_until ? fmtDate(o.offer_until) : ""],
    ["Til", o.dishes.join(", ")],
    ["Gluten", food && o.gluten?.status !== "safe" ? glutenReason(o.gluten) : ""],
    ["Allergi", food ? "" : !o.allergy ? "Butikken oplyser ikke parfume eller allergimærke. Tjek pakken."
      : o.allergy === "Uden parfume" ? "Uden parfume. Varen kan stadig indeholde andet, man kan være allergisk over for."
      : o.allergy.startsWith("Mærke: ") ? `Foreslået, fordi I har valgt mærket ${o.allergy.slice(7)}. Butikken oplyser ikke parfume eller allergimærke.`
      : `Mærket med ${o.allergy}.`],
  ];
  openSheet(`${productPic(o.store, o, goodsIcon(o.name, o.aisle, "", o.drink), "l")}<h2>${esc(o.name)}</h2>
    ${facts.filter(([, v]) => v).map(([k, v]) => `<div class="line fact"><span class="muted">${k}</span><span>${esc(v)}</span></div>`).join("")}
    ${declarationHtml(o)}${offerBuyHtml(o)}`);
}
