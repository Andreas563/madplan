// The week's plan, moving between weeks and the real cart.
"use strict";

// Madplan -----------------------------------------------------------------------------------

const pillClass = (protein) => (protein || "").split(" ")[0];
const pill = (protein) => `<div class="pill ${esc(pillClass(protein))}">${PROTEIN_EMOJI[protein] || "🍽️"}</div>`;
const addDays = (iso, n) => {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() + n);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const lastDay = (plan) => addDays(plan.week_start, (plan.dinners?.length || 7) - 1);
/** Passed before anything was bought for it: nothing to show or do. ``had``: bought with an earlier plan, so eaten. */
const isGone = (d) => !!d?.passed && !d.had;
const weekOver = (plan) => plan && lastDay(plan) < todayIso();

/** What the week is made of. Only "glutenfrit" when nothing says otherwise. */
function goodsKind(plan) {
  if (ordinary() || (plan.ordinary && (!state.profile || plan.purchase || weekOver(plan)))) return "almindelige varer";
  const list = state.list?.plan_id === plan.id ? state.list : null;
  if (list?.conflicts?.some((c) => c.allergens.includes("gluten"))) return "har retter med gluten";
  return plan.ordinary && !list ? "ikke tjekket for gluten endnu" : "glutenfrit";
}

/** Gluten was chosen after the food came home. */
const boughtOrdinary = (plan) => (plan.ordinary && plan.purchase && !ordinary()
  ? `<div class="note red">⚠️ <b>Ugens varer kan have gluten.</b> De er købt som almindelige varer. Læs etiketten på alt, før I bruger det.</div>` : "");

function renderWeek() {
  const plan = state.plan;
  if (!plan && state.periods.length && state.viewWeek) return renderEmptyWeek(state.viewWeek);
  if (!plan) {
    $("#main").innerHTML = `
      <div class="hero"><div class="emo">🍽️</div><h2>Klar til ugens madplan?</h2>
        <p class="sub">Vi finder ugens tilbud og laver 7 ${ordinary() ? "" : "glutenfri "}aftensmåltider,
          med madpakker hvis I vil.</p></div>
      ${guideCard()}
      ${installHint()}
      <button class="btn primary" data-action="new-plan">Lav ugens madplan</button>
      <div class="spacer"></div>
      ${shareHint()}
      <div class="spacer"></div>
      <p class="muted small center" style="padding:0">Tip: fortæl først om jer under
        <a href="#os" data-tab-link="os">Indstillinger</a>, så planen passer.</p>`;
    return;
  }
  const today = todayIso();
  const mpByDate = {};
  for (const mp of plan.madpakker || []) mpByDate[mp.date] = mp;
  const todayIdx = plan.dinners.findIndex((d) => d.date === today);
  const tonight = todayIdx >= 0 && !plan.dinners[todayIdx].skipped ? plan.dinners[todayIdx] : null;
  const done = !!plan.purchase; // bought: the page is about cooking, not shopping
  const canSkip = !done && !weekOver(plan) && !state.offline;
  const tomorrowMp = tonight ? mpByDate[addDays(today, 1)] : null;
  const favs = new Set(state.profile?.favourite_recipes || []);
  // The list tells which dishes were planned before an allergy was set.
  if ((allergies().length || avoids().length || (plan.ordinary && !ordinary())) && !weekOver(plan) && !state.offline && state.listFor !== plan) {
    ensureList(plan).then((l) => (l?.conflicts?.length || l?.avoided?.length || plan.ordinary) && state.tab === "uge" && state.plan === plan && renderWeek()).catch(() => {});
  }

  const rows = plan.dinners.map((d, i) => {
    if (d.date < today && !weekOver(plan)) return ""; // gone by: not shown. A finished week is still whole
    if (isGone(d)) {
      return `<div class="dayrow past gone ${canSkip ? "has-check" : ""}">
        <div class="wd"><b>${esc(d.weekday.slice(0, 3))}</b><span>${esc(new Date(d.date + "T12:00:00").getDate())}</span></div>
        <div class="meta">Dagen er gået</div></div>`;
    }
    const off = d.skipped && !d.had;
    const mp = mpByDate[d.date];
    const cls = d.date === today ? "today" : d.date < today ? "past" : "";
    const note = state.dayNote?.plan === plan && state.dayNote.day === i ? `<div class="day-note" role="status">${esc(state.dayNote.text)}</div>` : "";
    const box = canSkip && !d.had ? `<button class="day-check" role="checkbox" aria-checked="${!d.skipped}" aria-label="Aftensmad ${esc(d.weekday)}" data-action="skip-day" data-day="${i}"><span aria-hidden="true">✓</span></button>` : "";
    return `<div class="dayrow ${cls} ${canSkip ? "has-check" : ""} ${off ? "off" : ""}" data-action="open-dinner" data-day="${i}">
      <div class="wd"><b>${esc(d.weekday.slice(0, 3))}</b><span>${esc(new Date(d.date + "T12:00:00").getDate())}</span></div>
      <div><div class="name">${d.leftover ? "🍲 Rester: " : favs.has(d.recipe_id) ? "❤️ " : ""}${esc(d.name)}</div>
        <div class="meta">${off ? `<span>Fravalgt, købes ikke</span>` : `${d.leftover ? `<span>Ingen madlavning i dag</span>` : `<span>${timeText(d)}</span>`}
          ${kcalSlot(d.recipe_id)}
          ${d.moved ? `<span class="chip">Laves i dag</span>` : ""}
          ${eatsLeftovers(plan.dinners[i + 1]) ? `<span class="chip green">×2 Lav dobbelt</span>` : ""}
          ${!done && d.offers?.some((o) => o.store === shopStore()) ? `<span class="chip green">Tilbud</span>` : ""}
          ${!done && d.uses_leftovers?.length ? `<span class="chip green" title="${esc(d.uses_leftovers.join(", "))}">♻️ Genbrug</span>` : ""}
          ${d.freeze?.length ? `<span class="chip" title="${esc(d.freeze.join(", "))}">❄️ Frys</span>` : ""}`}</div>
        ${mp ? `<div class="mp">🥪 ${esc(mp.name)}</div>` : ""}
        ${done && !off && !d.leftover ? tasteHtml(i, true) : ""}
        ${(plan.extras || []).filter((e) => e.date === d.date).map((e) => `<button class="extra" data-action="open-extra" data-id="${esc(e.id)}">${extraEmoji(e)} ${esc(e.name)} <span aria-hidden="true">›</span></button>`).join("")}</div>
      ${pill(d.protein)}${box}${note}
    </div>`;
  });

  $("#main").innerHTML = `
    <div class="week-head">
      <button class="icon-btn nav" data-action="week-step" data-d="-1" aria-label="Ugen før">‹</button>
      <div><h2>${weekTitle(plan)} ${periodChip(plan)}</h2>
      <p class="sub">${esc(fmtDate(plan.week_start))} til ${esc(fmtDate(lastDay(plan)))} · ${plan.dinners.some((d) => d.skipped && !d.had) ? `${plan.dinners.filter((d) => !d.skipped || d.had).length} af ` : ""}${plan.dinners.length} dage · ${portionsText(plan.portions)} · ${goodsKind(plan)}</p></div>
      <button class="icon-btn nav" data-action="week-step" data-d="1" aria-label="Ugen efter">›</button></div>
    ${weekOver(plan) ? "" : boughtOrdinary(plan) + conflictNote() + avoidedNote()}
    ${offersFrom(plan)}
    ${done ? "" : weekOver(plan) ? "" : cartMayHaveGluten() ? cartNote() : askNote()}
    ${state.offline ? `<div class="note">Ingen forbindelse. Viser den senest hentede plan.</div>` : ""}
    ${weekOver(plan) ? `<div class="note">Den her uge er slut. Du kan se den, men ikke ændre den.
      ${currentPeriod() && currentPeriod() !== plan ? `<a href="#" data-action="week-go" data-id="${esc(currentPeriod().id)}"><b>Gå til denne uge</b></a>` : ""}</div>` : ""}
    ${done ? "" : guideCard()}
    ${babyCard()}
    ${done ? "" : shareHint() + installHint()}
    ${tonight ? `<div class="card tap tonight" data-action="open-dinner" data-day="${todayIdx}">
      <div class="label">I aften</div><div class="name">${tonight.leftover ? "Rester: " : ""}${esc(tonight.name)}</div>
      <div class="meta">${tonight.leftover ? "Varm resterne fra i går" : `${timeText(tonight)} · ${portionsText(tonight.cook_portions)}`} ${kcalSlot(tonight.recipe_id)}</div>
      <div class="big-emo">${PROTEIN_EMOJI[tonight.protein] || "🍽️"}</div>
      ${eatsLeftovers(plan.dinners[todayIdx + 1]) ? `<div class="mp-note">Lav dobbelt: i morgen er der rester til aftensmaden.</div>`
        : tomorrowMp?.leftovers_from === tonight.recipe_id ? `<div class="mp-note">Lav ekstra: resten er madpakke i morgen.</div>` : ""}
    </div>` : ""}
    <div class="card days" style="padding:0">${rows.join("")}</div>
    ${done || weekOver(plan) || state.offline ? "" : `<button class="btn add-dish" data-action="find-dish">＋ Tilføj ret eller dessert</button>`}
    ${(plan.warnings || []).map((w) => `<div class="note">${esc(w)}</div>`).join("")}
    ${nextWeekCard(plan)}
    ${done ? purchaseNote(plan)
      : weekOver(plan) || state.offline ? "" : `<button class="btn ghost" data-action="new-plan">↻ Ikke tilfreds? Lav planen om</button>`}`;
  fillKcal(plan);
}

// Weeks -------------------------------------------------------------------------------------

// Every plan is kept. For one period (same first day) the newest plan counts.
function setPlans(plans) {
  const byStart = new Map();
  for (const p of plans) {
    const have = byStart.get(p.week_start);
    if (!have || p.created > have.created) byStart.set(p.week_start, p);
  }
  state.periods = [...byStart.values()].sort((a, b) => a.week_start.localeCompare(b.week_start));
}

// Half a year at a time: after some years, every plan is a lot to fetch each time the app opens.
const PERIODS = 26;

async function loadPlans() {
  const plans = await api(`/plans?periods=${PERIODS}`);
  setPlans(plans);
  state.olderPlans = plans.length === PERIODS;
}

async function loadOlderPlans() {
  const plans = await api(`/plans?periods=${PERIODS}&before=${state.periods[0].week_start}`);
  setPlans([...plans, ...state.periods]);
  state.olderPlans = plans.length === PERIODS;
}

async function stepWeek(n) {
  const monday = addDays(state.viewWeek || mondayOf(todayIso()), 7 * n);
  // A plan from before the oldest one we have can reach into this week.
  if (!state.offline && state.olderPlans && monday <= state.periods[0].week_start) await busy("Henter ældre uger…", loadOlderPlans);
  showWeek(monday);
}

function replacePlan(plan) {
  state.periods = (state.periods || []).map((p) => (p.week_start === plan.week_start ? plan : p));
  localStorage.setItem("madplan.plan", JSON.stringify(plan));
}

const currentPeriod = () => (state.periods || []).find((p) => p.week_start <= todayIso() && lastDay(p) >= todayIso()) || null;

// This week's plan; before it exists the next one; else the newest. So on Monday it moves on by itself.
function defaultPlan() {
  const today = todayIso();
  // This week, also when it has no plan yet: the arrows lead to the others.
  return currentPeriod() || planForWeek(mondayOf(today));
}

function weekTitle(plan) {
  const a = isoWeek(plan.week_start), b = isoWeek(lastDay(plan));
  return a === b ? `Uge ${a}` : `Uge ${a}–${b}`;
}

function periodChip(plan) {
  const today = todayIso();
  if (plan.week_start <= today && lastDay(plan) >= today) return `<span class="chip green">Nu</span>`;
  if (plan.week_start > today) return `<span class="chip">Kommende</span>`;
  return "";
}

// Any week can be shown, also one without a plan. ``monday`` is the week's Monday.
function mondayOf(iso) {
  const d = new Date(iso + "T12:00:00");
  return addDays(iso, -((d.getDay() + 6) % 7));
}

// The plan that covers (part of) the week, the one starting in it first.
function planForWeek(monday) {
  const sunday = addDays(monday, 6);
  return (state.periods || []).filter((p) => p.week_start <= sunday && lastDay(p) >= monday)
    .sort((a, b) => a.week_start.localeCompare(b.week_start))[0] || null;
}

function showWeek(monday) {
  state.viewWeek = monday;
  const plan = planForWeek(monday);
  if (plan) return goToPlan(plan.id, monday);
  state.plan = null;
  state.order = null;
  resetShop();
  render();
  window.scrollTo(0, 0);
}

function renderEmptyWeek(monday) {
  const today = todayIso();
  const sunday = addDays(monday, 6);
  const past = sunday < today;
  // The plan starts on Monday, or today when this week has begun. It never overlaps the next plan.
  const start = monday < today ? today : monday;
  const next = (state.periods || []).find((p) => p.week_start > start);
  const maxDays = next ? Math.round((new Date(next.week_start) - new Date(start)) / 864e5) : 14;
  const a = isoWeek(monday);
  $("#main").innerHTML = `
    <div class="week-head">
      <button class="icon-btn nav" data-action="week-step" data-d="-1" aria-label="Ugen før">‹</button>
      <div><h2>Uge ${a} ${monday <= today && sunday >= today ? `<span class="chip green">Nu</span>` : monday > today ? `<span class="chip">Kommende</span>` : ""}</h2>
      <p class="sub">${esc(fmtDate(monday))} til ${esc(fmtDate(sunday))}</p></div>
      <button class="icon-btn nav" data-action="week-step" data-d="1" aria-label="Ugen efter">›</button></div>
    <div class="hero" style="padding-top:24px"><div class="emo">${past ? "🗓️" : "🍽️"}</div>
      <h2>Ingen madplan ${past ? "for den uge" : "endnu"}</h2>
      <p class="sub">${past ? "Der blev ikke lavet en madplan for uge " + a + "." : "Lav en madplan for uge " + a + ". Den bruger det, der er til overs fra ugen før, hvis den er købt."}</p></div>
    ${past || state.offline ? "" : `<button class="btn primary" data-action="new-plan" data-start="${esc(start)}" data-max="${maxDays}">Lav madplan for uge ${a}</button>`}
    ${monday <= today && sunday >= today ? "" : `<div class="spacer"></div><button class="btn ghost" data-action="week-today">Gå til denne uge</button>`}`;
}

function goToPlan(id, monday = null) {
  const plan = state.periods.find((p) => p.id === id);
  if (!plan) return;
  state.viewWeek = monday || mondayOf(plan.week_start < todayIso() && lastDay(plan) >= todayIso() ? todayIso() : plan.week_start);
  state.plan = plan;
  state.order = null;
  resetShop();
  localStorage.setItem("madplan.plan", JSON.stringify(plan));
  loadOrder().then(() => { renderCta(); return cartIsFresh() ? null : checkCart(); }).catch(() => {});
  render();
  window.scrollTo(0, 0);
}

const nextStart = (plan) => addDays(lastDay(plan), 1);

function weeksSheet() {
  const today = todayIso();
  const last = state.periods.at(-1);
  const rows = [...state.periods].reverse().map((p) => `
    <div class="line tap week-line ${p.id === state.plan?.id ? "sel" : ""}" data-action="week-go" data-id="${esc(p.id)}">
      <div><b>${weekTitle(p)}</b> ${periodChip(p)}
        <div class="p">${esc(fmtDate(p.week_start))} til ${esc(fmtDate(lastDay(p)))} · ${p.dinners.length} dage</div></div>
      <div>${p.purchase ? `<span class="chip green">✓ Købt</span>` : p.week_start > today ? "" : lastDay(p) < today ? `<span class="chip">Ikke købt</span>` : ""}</div>
    </div>`).join("");
  openSheet(`
    <h2>Uger</h2>
    <p class="muted" style="margin-top:0">Alle jeres madplaner. Appen viser selv denne uge, og skifter om mandagen.</p>
    ${last && last.week_start <= today && !state.offline ? `<button class="btn primary" data-action="new-plan" data-start="${esc(nextStart(last))}">＋ Lav madplan for næste uge</button><div class="spacer"></div>` : ""}
    <div class="card" style="padding:0 16px">${rows}</div>
    ${state.olderPlans && !state.offline ? `<div class="spacer"></div><button class="btn ghost" data-action="older-weeks">Vis ældre uger</button>` : ""}`);
}

function nextWeekCard(plan) {
  if (state.offline || plan !== state.periods.at(-1) || weekOver(plan)) return "";
  return `<div class="card tap next-week" data-action="new-plan" data-start="${esc(nextStart(plan))}">
    <div><b>📅 Næste uge</b><div class="muted small">Lav madplanen på forhånd. Den bruger det, der er til overs fra denne uge.</div></div>
    <span class="chev">›</span></div>`;
}

/** The cart and the purchase, as one card in the same style wherever it is shown. ``actions``: the
    first is the one that matters most. */
function cartCard({ store, title = storeName(store), chip = "", text = "", more = "", actions = [], body = "" }) {
  return `<div class="card cart-card">
    <div class="cart-head"><span class="cart-icon" aria-hidden="true">🛒</span>
      <div><b>${esc(title)}</b>${text ? `<div class="muted small">${text}</div>` : ""}</div>${chip}</div>
    ${more ? `<p class="muted small cart-more">${more}</p>` : ""}
    ${actions.length ? `<div class="cart-actions">${actions.join("")}</div>` : ""}${body}</div>`;
}
const cartAct = (action, store, text, cls = "") => `<button class="btn small ${cls}" data-action="${action}" data-store="${esc(store)}">${text}</button>`;

/** Which store's offers the dishes were chosen from, and that they no longer fit when they shop elsewhere. */
function offersFrom(plan) {
  const from = plan.offers_store;
  if (!from || plan.purchase || weekOver(plan)) return "";
  const now = shopStore();
  if (now === from) return `<p class="muted small offers-from">🏷️ Valgt ud fra tilbud hos <b>${esc(storeName(from))}</b></p>`;
  return `<div class="note offers-from">🏷️ Retterne passer til tilbud hos <b>${esc(storeName(from))}</b>, men I handler hos <b>${esc(storeName(now))}</b>.
    ${state.offline ? "" : `<a href="#" data-action="new-plan"><b>Lav planen om</b></a>`}</div>`;
}

/** Filled with ordinary goods before somebody here had to avoid gluten: that must be seen everywhere. */
const cartMayHaveGluten = () => { const done = savedCheckout(); return !!done?.outdated && done.ordinary && !ordinary(); };

function purchaseNote(plan, body = "") {
  if (plan.purchase) {
    return cartCard({
      body,
      store: plan.purchase.store, chip: `<span class="chip green">✓ Købt</span>`,
      text: plan.purchase.auto ? "Fundet i jeres ordrer" : "",
      actions: weekOver(plan) ? [] : [cartAct("not-bought", plan.purchase.store, "↺ Nulstil uge")],
    });
  }
  return weekOver(plan) ? body : cartNote(body);
}

// The real cart ------------------------------------------------------------------------------
// The server remembers that the app filled a cart, but only the store knows what is in it now.

const CART_FRESH = 60000; // ms a look in the store's cart counts
let cartLook = null; // the look that is running

/** What we last saw in the store's cart for this plan, or null: not looked yet. */
function seenCart() {
  const done = savedCheckout();
  const c = state.cart;
  return done && c && c.plan === state.plan.id && c.store === done.store && c.filled_at === done.filled_at ? c : null;
}
const cartIsFresh = () => { const c = seenCart(); return !!c && c.status !== "unknown" && Date.now() - c.at < CART_FRESH; };

/** Look in the store's cart (read only) and in the orders: still filled, paid, or gone? */
function checkCart() {
  const plan = state.plan;
  const done = savedCheckout();
  if (!plan || plan.purchase || !done || state.offline || weekOver(plan)) return Promise.resolve();
  if (cartLook?.plan === plan.id && cartLook.filled_at === done.filled_at) return cartLook.promise;
  const look = { plan: plan.id, filled_at: done.filled_at };
  look.promise = (async () => {
    let seen = { status: "unknown", missing: [] };
    try {
      seen = await api(`/plans/${plan.id}/checkout/check`, { method: "POST", unlocked: true });
      if (seen.status === "bought") {
        const fresh = await api(`/plans/${plan.id}`);
        replacePlan(fresh);
        if (state.plan?.id === fresh.id) state.plan = fresh;
        toast("✓ Købet er fundet i jeres ordrer");
      } else if (seen.plan_changed) { // not paid, so the days that passed are out of the plan
        const fresh = await api(`/plans/${plan.id}`);
        if (state.plan?.id === fresh.id) await planChanged(fresh);
        else replacePlan(fresh);
      }
    } catch { /* shown as not checked */ }
    const before = seenCart();
    state.cart = { ...seen, plan: plan.id, store: done.store, filled_at: done.filled_at, at: Date.now() };
    if (cartLook === look) cartLook = null;
    if (state.plan?.id !== plan.id) return;
    if (seen.plan_changed) return ["uge", "indkob"].includes(state.tab) ? render() : renderCta();
    renderCta();
    const same = (c) => JSON.stringify([c?.status, c?.missing, c?.short]);
    if (seen.prices_changed) { // something is sold out: it is not in the app's cart any more either
      state.comparisonLoaded = false;
      await loadComparison();
      if (state.plan?.id !== plan.id) return;
      renderCta();
    }
    if (seen.status !== "bought" && same(before) === same(seen)) return; // do not redraw for nothing
    if (state.tab === "uge") renderWeek();
    if (state.tab === "indkob" && state.comparisonLoaded) renderShop();
  })();
  cartLook = look;
  return look.promise;
}
document.addEventListener("visibilitychange", () => { // back from the store's page: paid?
  if (document.visibilityState === "visible" && savedCheckout() && !cartIsFresh()) checkCart();
});

/** What a store's cart holds, as we last saw it: {count, own, total}. Null: not known. */
function cartHolds(store) {
  const c = savedCheckout()?.store === store ? seenCart() : state.carts[store];
  return c && c.status !== "unknown" && c.count !== undefined ? c : null;
}

/** Look (read only) in the carts the app has not filled for this plan: there may be goods they put
    there themselves. Those are theirs: we say so in one line and leave them alone. */
let cartsLook = null;
function lookInCarts() {
  if (cartsLook || state.offline || !hasStoreLogin() || (isGuest() && !Vault.current())) return;
  const old = state.profile.stores.filter((s) => canFill(s) && s !== savedCheckout()?.store
    && !(Date.now() - state.carts[s]?.at < CART_FRESH));
  if (!old.length) return;
  cartsLook = Promise.all(old.map(async (s) => {
    let seen = {}; // could not be read: say nothing about it
    try {
      const cart = await api(`/carts/${s}`, { unlocked: true });
      seen = { count: packs(cart.lines), own: cart.own, total: cart.total };
    } catch { /* shown as unknown */ }
    state.carts[s] = { ...seen, at: Date.now() };
  })).finally(() => {
    cartsLook = null;
    if (state.tab === "indkob" && (!state.plan || state.comparisonLoaded)) renderShop();
  });
}
document.addEventListener("visibilitychange", () => { // they may have been at the store
  if (document.visibilityState !== "visible" || !state.profile) return;
  state.carts = {};
  if (state.tab === "indkob") lookInCarts();
});

const inCartText = (c) => `${plural(c.count)}${c.total ? ` · ${esc(kr(c.total))}` : ""}`;

/** "Hindbær, Mælk (kun 1)": what the store's own cart says it cannot deliver. */
const shortText = (lines) => lines.map((l) => calm(l.name) + (l.left ? ` (kun ${l.left})` : "")).join(", ");

/** The cart the app has filled for this plan. ``body``: the plan's own cart, shown in the same card
    on Indkøb (the question about the purchase then stands at the top of the page, not here). */
function cartNote(body = "") {
  const done = savedCheckout();
  const ask = body ? "" : askNote();
  const plain = () => (body ? `<h3>Kurven</h3>${body}` : ask);
  if (state.plan.purchase) return body;
  if (!done) return plain();
  if (askState() === "ask" && seenCart()?.status === "empty") return plain();
  const { store } = done;
  const c = seenCart();
  const own = c?.count && c.status !== "empty" && c.own.length
    ? `${plural(c.own.length)} har I selv lagt i.${ordinary() ? "" : ` ${c.own.length === 1 ? "Den" : "De"} er ikke tjekket for gluten.`}` : "";
  const card = (chip, text, ...actions) => cartCard({ store, title: `Kurven hos ${storeName(store)}`, chip, text, more: own, actions: actions.filter(Boolean), body }) + ask;
  const yellow = (t) => `<span class="chip yellow">${t}</span>`;
  if (state.offline) return card("", "Kurven kan ikke ses uden forbindelse.");
  // The big button at the bottom of Indkøb already does the main thing for the chosen store.
  const below = state.tab === "indkob" && selectedStore() === store;
  const refill = (text) => (below ? "" : cartAct("refill", store, text, "primary"));
  if (!c) return card("", "Ser i kurven…");
  if (c.status === "empty" && c.count) { // they use the cart for something else now
    return card("", `${inCartText(c)} i kurven, men ikke madplanens. Appen lader varerne ligge.`);
  }
  // Only the app's cart was emptied: the store's goods must still be in sight, and can be removed.
  if (state.plan.emptied && c.count && !(goodsHere() && goodsItems().length)) {
    return card("", `${inCartText(c)} ligger stadig i kurven.`, cartAct("empty-show", store, "🗑️ Tøm butikkens kurv"));
  }
  if (cartMayHaveGluten()) return card(yellow("Kan have gluten"), `<b>Kurven er fyldt med almindelige varer.</b> Betal ikke, før I har fyldt den igen.`, refill("Fyld igen"));
  if (done.outdated) return card(yellow("Ændret"), `Noget er ændret, siden kurven blev fyldt.`, refill("Fyld igen"));
  if (c.status === "empty") {
    return card(yellow("Tom"), "Madplanens varer ligger ikke i den mere.", refill("Fyld igen"), cartAct("empty-show", store, "Nulstil"));
  }
  if (goodsOutdated()) return card(yellow("Ændret"), `Daglivarerne er ændret, siden kurven blev fyldt.`, refill("Opdater kurven"));
  if (c.status === "partial") {
    return card(yellow(`${c.missing.length} mangler`), `Ikke i kurven: ${esc(c.missing.slice(0, 5).join(", "))}${c.missing.length > 5 ? " m.fl." : ""}.`,
      below ? cartAct("refill", store, "Fyld igen") : refill("Fyld igen"));
  }
  if (c.status === "unknown") {
    return card(yellow("Ikke tjekket"), "Butikken svarer ikke lige nu. Se kurven efter, før I betaler.", cartAct("cart-check", store, "Prøv igen", "primary"));
  }
  if (c.short?.length) {
    return card(yellow("Udsolgt"), `${esc(shortText(c.short))}. Vælg en anden, og fyld kurven igen.`, below ? "" : cartAct("refill", store, "Fyld igen"));
  }
  const pay = below ? "" : `<a class="btn small primary" data-action="pay" href="${esc(storeUrl(store, done.url))}" target="_blank" rel="noopener noreferrer">Gå til betaling</a>`;
  const account = storeAccount(store);
  return card(`<span class="chip green">Klar</span>`, `${inCartText(c)} i kurven${account ? ` på kontoen ${esc(account)}` : ""}.`, pay);
}
