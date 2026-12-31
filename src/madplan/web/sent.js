// To the store to pay, and back again: was it bought?
"use strict";

// To the store and back --------------------------------------------------------------------
// The plan remembers that the household went to a store to pay (plan.sent). Back again, the app
// looks in the cart and the orders. Can it not tell, it asks: it never guesses that something was
// bought. This is the only place they say it themselves. Looking in a cart is not going to pay.

const SENT_KEY = "madplan.sent"; // which phone went, so only that one is asked at once
const ASK_OTHERS = 10 * 60 * 1000; // the others in the household, who cannot know when they are back
const ASK_AGAIN = 60 * 60 * 1000;
function sentTo() {
  try { return JSON.parse(localStorage.getItem(SENT_KEY) || "null"); } catch { return null; }
}
const forgetSent = () => localStorage.removeItem(SENT_KEY);
const keepSent = (change) => localStorage.setItem(SENT_KEY, JSON.stringify({ ...sentTo(), ...change }));

/** ``pay``: they go to pay, so they are asked when they are back, also after an earlier "ikke endnu". */
async function rememberSent(store, pay = false) {
  const { plan } = state;
  if (plan.purchase) return;
  const old = plan.sent;
  // From link to link while they shop at REMA: it is still the same trip.
  const known = !pay && old?.store === store && (!old.later || Date.now() - Date.parse(old.later) < ASK_AGAIN);
  keepSent({ plan: plan.id, store, back: false, saved: known, pay });
  if (known) return;
  plan.sent = { store, at: new Date().toISOString(), later: null };
  try {
    await api(`/plans/${plan.id}/sent`, { method: "PUT", body: { store }, keepalive: true, timeout: 5000 });
    keepSent({ saved: true });
  } catch { /* sent again when they are back */ }
}
/** The plan they went to pay for, while the answer still matters. */
function sentPlan() {
  const plan = state.periods.find((p) => p.id === sentTo()?.plan);
  return plan && !plan.purchase && !weekOver(plan) ? plan : null;
}

/** The app filled this cart and can look in it, and in the orders. */
const canSee = (store) => hasStoreLogin() && canFill(store) && savedCheckout()?.store === store;

/** "ask": we cannot tell whether they bought. "later": they said not yet, today. Else "". */
function askState() {
  const { plan } = state;
  const sent = plan?.sent;
  if (!sent || plan.purchase || weekOver(plan) || state.offline) return "";
  const mine = sentTo();
  if (mine?.plan === plan.id ? !mine.back : Date.now() - Date.parse(sent.at) < ASK_OTHERS) return "";
  // Somebody else's trip, and it is still in the cart: not paid. Not looked yet: wait.
  if (mine?.plan !== plan.id && canSee(sent.store) && !["empty", "unknown"].includes(seenCart()?.status)) return "";
  return sent.later && new Date(sent.later).toDateString() === new Date().toDateString() ? "later" : "ask";
}

/** The store's own address, whatever link we were given: only https and only that store. */
function storeUrl(store, url) {
  const home = STORE_URLS[store];
  try {
    const u = new URL(url);
    const domain = new URL(home).hostname.split(".").slice(-2).join(".");
    if (u.protocol === "https:" && (u.hostname === domain || u.hostname.endsWith("." + domain))) return u.href;
  } catch { /* no link, or a strange one */ }
  return home;
}
/** The stores' own cart pages. REMA 1000 has none, only the cart on its front page. */
const CART_URLS = { nemlig: "https://www.nemlig.com/kurv", bilkatogo: "https://www.bilkatogo.dk/kurv", rema1000: STORE_URLS.rema1000 };
/** Only to look: it chooses no store, puts nothing in the cart, and we do not ask if they bought (no data-leave). */
const cartLink = (store) => `<a class="cart-link" data-cart-link="${esc(store)}" href="${CART_URLS[store]}" target="_blank" rel="noopener noreferrer"
  aria-label="Åbn ${store === "rema1000" ? "REMA 1000" : `kurven hos ${esc(storeName(store))}`} i et nyt vindue"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg></a>`;
const storeLink = (store, url, text) => `<a class="btn primary" data-pay="1" data-leave="${esc(store)}" href="${esc(storeUrl(store, url))}" target="_blank" rel="noopener noreferrer">${text}</a>`;

let lookedBack = 0;
async function backFromStore() {
  const sent = sentTo();
  if (!sent || !state.profile || state.offline || document.visibilityState !== "visible") return;
  const plan = sentPlan();
  if (!plan) return state.periods.length ? forgetSent() : undefined;
  if (state.plan?.id !== plan.id || Date.now() - lookedBack < 3000) return;
  lookedBack = Date.now();
  if (!sent.saved) await rememberSent(sent.store, sent.pay);
  keepSent({ back: true });
  await loadOrder();
  const seen = canSee(sent.store);
  if (seen) await checkCart();
  if (state.plan?.id !== plan.id) return;
  const paid = sent.pay && !sent.back; // the first time back from paying
  if (state.plan.purchase) {
    forgetSent();
    if (paid) { closeSheet(); return show("uge"); } // found in the orders: straight to the week
  }
  if (seen && $("#sheet-body [data-leave]")) closeSheet(); // a list they shop from stays open
  if (["uge", "indkob"].includes(state.tab)) render();
  if (paid && askState() === "ask") boughtSheet(sent.store);
}

/** Asked at once when they are back from paying. Closed unanswered, the note stays on the page. */
function boughtSheet(store) {
  const full = canSee(store) && !["empty", "unknown", undefined].includes(seenCart()?.status);
  openSheet(`<h2>Har I købt varerne?</h2>
    ${full ? `<div class="note">Der ligger stadig varer i kurven hos ${esc(storeName(store))}. Svar kun ja, hvis I har betalt.</div>` : ""}
    <div class="stack"><button class="btn primary" data-action="bought" data-store="${esc(store)}">✓ Ja, vi har købt</button>
      <button class="btn" data-action="sent-no">Ikke endnu</button></div>`);
}
document.addEventListener("visibilitychange", () => backFromStore().catch(() => {}));
for (const type of ["pageshow", "focus"]) window.addEventListener(type, () => backFromStore().catch(() => {}));

/** The question stays on the page. After "ikke endnu" only a small button is left, in Indkøb. */
function askNote() {
  const how = askState();
  if (!how) return "";
  const { store } = state.plan.sent;
  if (how === "later") return state.tab === "indkob" ? `<div class="cart-actions" style="margin-bottom:10px">${cartAct("bought", store, `✓ Bekræft køb hos ${esc(storeName(store))}`)}</div>` : "";
  return cartCard({
    store, title: `Har I købt hos ${storeName(store)}?`, text: "Appen har ikke set bestillingen.",
    actions: [cartAct("bought", store, "✓ Bekræft køb", "primary"), cartAct("sent-no", store, "Ikke endnu")],
  });
}

async function notBoughtYet() {
  const { plan } = state;
  const fresh = await busy("Gemmer…", () => api(`/plans/${plan.id}/sent`, { method: "PUT", body: { later: true } }));
  replacePlan(fresh);
  if (state.plan?.id === fresh.id) state.plan = fresh;
  closeSheet();
  render();
}

async function markBought(id, on, store = null) {
  const was = state.periods.find((p) => p.id === id)?.purchase?.store;
  const fresh = await api(`/plans/${id}/purchase`, on ? { method: "PUT", body: { ...(store && { store }) } } : { method: "DELETE" });
  replacePlan(fresh);
  if (state.plan?.id === id) state.plan = fresh;
  if (sentTo()?.plan === id) forgetSent();
  if (!on) { state.cart = null; checkCart(); }
  closeSheet();
  if (on) toast("✓ Markeret som købt");
  // Nothing is ordered or cancelled by this, so one tap does it, with a way back.
  else toast("Ugen er nulstillet", false, was && { text: "Fortryd", run: () => markBought(id, true, was).catch((e) => toast(e.message, true)) });
  render();
}

// When the app stays open over midnight: the day that passed may be out of the plan now, and
// into Monday, move on to the new week.
let shownDay = todayIso();
document.addEventListener("visibilitychange", async () => {
  if (document.visibilityState !== "visible" || todayIso() === shownDay) return;
  shownDay = todayIso();
  if (state.profile && !state.offline) await loadPlans().catch(() => {});
  showWeek(mondayOf(shownDay));
});

function shareHint() {
  if (state.passkeyCount !== 1 || localStorage.getItem("madplan.hideShare")) return "";
  return `<div class="card" style="display:flex;gap:12px;align-items:center">
    <div style="font-size:30px">👫</div>
    <div style="flex:1"><b>Del madplanen med din partner</b>
      <div class="muted small">Så ser I den samme plan og indkøbsliste på hver jeres telefon.</div>
      <div class="row" style="margin-top:8px;justify-content:flex-start">
        <button class="btn small primary" style="flex:none" data-action="invite">Del nu</button>
        <button class="btn small" style="flex:none" data-action="hide-share">Senere</button></div></div></div>`;
}

function portionsText(p) {
  const n = Math.ceil(Math.round(p * 100) / 100); // never a part of a portion
  return `${n} ${n === 1 ? "portion" : "portioner"}`;
}

function newPlanSheet(start = null, maxDays = null) {
  if (!start && !state.plan && state.viewWeek && state.periods.length) {
    start = state.viewWeek < todayIso() ? todayIso() : state.viewWeek; // the week on screen
  }
  state.npStart = start;
  state.npMax = Math.max(1, Math.min(14, maxDays || 14));
  const anyMadpakke = (state.profile?.members || []).some((m) => m.madpakke) || (state.plan?.madpakker || []).length > 0;
  const r = state.profile?.rules || {};
  const plan = !start && state.plan && !weekOver(state.plan) ? state.plan : null;
  const prev = start ? state.periods.filter((p) => p.week_start < start).at(-1) : null;
  openSheet(`
    <h2>${start ? `Madplan fra ${esc(fmtDate(start, { weekday: "long", day: "numeric", month: "short" }))}` : plan ? "Lav planen om" : "Ny madplan"}</h2>
    ${prev?.sent && !prev.purchase && (prev.left_after || []).length ? `<div class="note">Ugen før er ikke markeret som købt, så det, der er til overs derfra, bliver ikke regnet med.
      <a href="#" data-action="bought" data-id="${esc(prev.id)}" data-reopen="1"><b>✓ Bekræft køb</b></a></div>` : ""}
    ${prev?.purchase && (prev.left_after || []).length ? `<div class="note green">♻️ Planen bruger det, der er til overs fra ugen før.</div>` : ""}
    ${plan ? `<p class="muted" style="margin-top:0">Alle dage, der er tilbage, får nye retter. Fravalgte dage bliver ved med at være fravalgte.</p>`
      : `<p class="muted" style="margin-top:0">Vi henter ugens tilbud og laver ${ordinary() ? "" : "glutenfri "}aftensmåltider til det antal dage, I vælger.</p>`}
    ${(state.profile?.stores || []).length > 1 ? choices("np-store", "Foretrukken butik", state.profile.stores.map((s) => [s, storeName(s)]), shopStore()) : ""}
    <label class="toggle"><span>Madpakker på hverdage<small>Rester fra aftensmaden eller ${ordinary() ? "" : "glutenfrit "}rugbrød.</small></span>
      <input type="checkbox" id="np-madpakke" ${anyMadpakke ? "checked" : ""}></label>
    <label class="toggle"><span>Kun retter med tilbud<small>Kød, fisk eller bælgfrugter skal være på tilbud.</small></span>
      <input type="checkbox" id="np-offers" ${r.offers_only !== false ? "checked" : ""}></label>
    <label class="toggle"><span>Nem mad<small>${r.own_recipes ? "Mere købes færdigt eller skåret, hvor retten har en nem udgave." : "Hurtige, kendte retter."}</small></span>
      <input type="checkbox" id="np-easy" ${r.easy ?? state.plan?.easy ? "checked" : ""}></label>
    <label class="toggle"><span>Retter efter årstiden<small>F.eks. gryderetter om vinteren og salater om sommeren.</small></span>
      <input type="checkbox" id="np-season" ${r.seasonal !== false ? "checked" : ""}></label>
    <div class="stepper"><span>Antal dage<small class="muted" style="display:block;font-size:13px">Flere dage: mere af pakkerne bliver brugt.</small></span>
      <div class="ctl"><button data-action="np-days" data-d="-1" aria-label="Færre">−</button><b id="np-days">${Math.min(state.npMax, r.plan_days || 7)}</b>
      <button data-action="np-days" data-d="1" aria-label="Flere">+</button></div></div>
    <div class="stepper"><span>Rester til dagen efter<small class="muted" style="display:block;font-size:13px">Så mange gange laves der dobbelt, så næste aften er rester.</small></span>
      <div class="ctl"><button data-action="np-step" data-target="np-leftovers" data-d="-1" data-max="7" aria-label="Færre">−</button><b id="np-leftovers">${r.leftover_dinners || 0}</b>
      <button data-action="np-step" data-target="np-leftovers" data-d="1" data-max="7" aria-label="Flere">+</button></div></div>
    <div class="stepper"><span>Dage med rugbrød<small class="muted" style="display:block;font-size:13px">${ordinary() ? "Rugbrød" : "Glutenfrit rugbrød"} med pålæg i stedet for varm mad. Helst pålæg på tilbud.</small></span>
      <div class="ctl"><button data-action="np-step" data-target="np-rye" data-d="-1" aria-label="Færre">−</button><b id="np-rye">${Math.min(state.npMax, r.plan_days || 7, r.rye_dinners || 0)}</b>
      <button data-action="np-step" data-target="np-rye" data-d="1" aria-label="Flere">+</button></div></div>
    <div class="stepper"><span>Dage med færdigret<small class="muted" style="display:block;font-size:13px">Skal kun varmes. Helst på tilbud.</small></span>
      <div class="ctl"><button data-action="np-step" data-target="np-ready" data-d="-1" aria-label="Færre">−</button><b id="np-ready">${Math.min(state.npMax, r.plan_days || 7, r.ready_dinners || 0)}</b>
      <button data-action="np-step" data-target="np-ready" data-d="1" aria-label="Flere">+</button></div></div>
    <div class="spacer"></div>
    <button class="btn primary" data-action="make-plan">Lav ny madplan</button>`);
}

async function makePlan() {
  const madpakke = $("#np-madpakke").checked;
  const offersOnly = $("#np-offers").checked;
  const seasonal = $("#np-season").checked;
  const easy = $("#np-easy").checked;
  const days = Number($("#np-days").textContent) || 7;
  const leftoverDinners = Math.min(Math.floor(days / 2), Number($("#np-leftovers").textContent) || 0);
  const rye = Math.min(days, Number($("#np-rye").textContent) || 0);
  const ready = Math.min(days, Number($("#np-ready").textContent) || 0);
  const store = $("input[name=np-store]:checked")?.value;
  const start = state.npStart;
  const old = !start && state.plan && !weekOver(state.plan) ? state.plan : null;
  const avoid = old ? old.dinners.map((d) => d.recipe_id) : [];
  closeSheet();
  await busy("Laver planen ud fra ugens tilbud…", async () => {
    if (store) state.profile.home_store = store;
    const r = state.profile?.rules;
    if (r && (r.offers_only !== offersOnly || (r.seasonal !== false) !== seasonal || r.plan_days !== days || (r.leftover_dinners || 0) !== leftoverDinners || (r.rye_dinners || 0) !== rye || (r.ready_dinners || 0) !== ready || (r.easy ?? false) !== easy)) {
      r.offers_only = offersOnly;
      r.seasonal = seasonal;
      r.plan_days = days;
      r.leftover_dinners = leftoverDinners;
      r.rye_dinners = rye;
      r.ready_dinners = ready;
      r.easy = easy;
    }
    if (!(await saveProfile())) throw new Error("Indstillingerne kunne ikke gemmes. Prøv igen.");
    const body = { madpakke, avoid, days, leftover_dinners: leftoverDinners, rye_dinners: rye, ready_dinners: ready, easy, ...(store ? { store } : {}) };
    if (old) body.week_start = old.week_start;
    if (start) body.week_start = start;
    // Null: this phone shows none. Then a plan somebody else just made is not replaced unseen.
    if (body.week_start) body.replaces = state.periods.find((p) => p.week_start === body.week_start)?.id ?? null;
    state.plan = await api("/plans", { method: "POST", body, again: true });
    await loadPlans();
    localStorage.setItem("madplan.plan", JSON.stringify(state.plan));
    resetShop();
  });
  toast("Ny madplan klar");
  show("uge");
}
