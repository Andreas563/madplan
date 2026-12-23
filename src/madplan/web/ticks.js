"use strict";
// The ticks on the shopping list, shared by every phone in the household.
//
// Each tap is sent on its own ("milk: yes"), never the whole list, so two phones in the shop do not
// undo each other's. A tap without internet waits on the phone and is sent when it is back.

const TICKS_KEY = "madplan.bought";
const LIST_KEY = "madplan.liste";
const TICKS_EVERY = 4000;
const ticks = { sync: null, again: false, goods: null };

/** {plan, items: what the server has, waiting: {line: ticked} not sent yet}. */
function savedTicks(planId) {
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(TICKS_KEY) || "{}") || {}; } catch { /* not ours */ }
  if (saved.plan !== planId) return { plan: planId, items: [], waiting: {} };
  // From before they were shared: only this phone knew them, so all are still to be sent.
  return saved.waiting ? saved : { plan: planId, items: [], waiting: Object.fromEntries((saved.items || []).map((i) => [i, true])) };
}
const saveTicks = (saved) => localStorage.setItem(TICKS_KEY, JSON.stringify(saved));

function tickedItems(planId) {
  const { items, waiting } = savedTicks(planId);
  const all = new Set(items);
  for (const [line, on] of Object.entries(waiting)) if (on) all.add(line); else all.delete(line);
  return all;
}

const tickBoxes = () => [...document.querySelectorAll("[data-buy]")];

function showTicks() {
  if (!state.plan) return;
  const done = tickedItems(state.plan.id);
  const boxes = tickBoxes();
  for (const box of boxes) box.checked = done.has(box.dataset.buy);
  const waits = Object.keys(savedTicks(state.plan.id).waiting).length > 0;
  for (const el of document.querySelectorAll("[data-ticks]")) {
    const lines = new Set(boxes.map((b) => b.dataset.buy));
    const text = `${[...lines].filter((l) => done.has(l)).length} af ${lines.size} i kurven${waits && ticks.failed ? " · sendes, når der er internet" : ""}`;
    if (el.textContent !== text) el.textContent = text;
  }
}

/** Send what waits, and get what the others ticked. One at a time; a tap meanwhile gives one more. */
function syncTicks() {
  if (ticks.sync) { ticks.again = true; return ticks.sync; }
  ticks.sync = (async () => {
    do {
      ticks.again = false;
      const id = state.plan?.id;
      if (!id || !localStorage.getItem(TOKEN_KEY)) return;
      const changes = savedTicks(id).waiting;
      const path = `/plans/${id}/ticks`;
      let fresh;
      try {
        fresh = await (Object.keys(changes).length ? api(path, { method: "PUT", body: { changes } }) : api(path));
        ticks.failed = false;
      } catch (err) {
        ticks.failed = err.status === 0;
        // Refused for good, e.g. the plan is gone: do not send it for ever.
        if ([404, 422].includes(err.status)) saveTicks({ ...savedTicks(id), waiting: {} });
        return;
      }
      if (state.plan?.id !== id || !localStorage.getItem(TOKEN_KEY)) return;
      const now = savedTicks(id);
      for (const [line, on] of Object.entries(changes)) if (now.waiting[line] === on) delete now.waiting[line];
      saveTicks({ ...now, items: fresh.items });
      if (ticks.goods !== null && ticks.goods !== fresh.goods) loadGoods().then(showTicks).catch(() => {}); // the other phone added something
      ticks.goods = fresh.goods;
    } while (ticks.again);
  })().finally(() => { ticks.sync = null; showTicks(); });
  return ticks.sync;
}

document.addEventListener("change", (e) => {
  const line = e.target.dataset?.buy;
  if (!line || !state.plan) return;
  const saved = savedTicks(state.plan.id);
  saved.waiting[line] = e.target.checked;
  saveTicks(saved);
  showTicks();
  syncTicks();
});

const lookAtTicks = () => { if (document.visibilityState === "visible" && tickBoxes().length) syncTicks(); };
setInterval(lookAtTicks, TICKS_EVERY);
document.addEventListener("visibilitychange", lookAtTicks);
window.addEventListener("online", () => syncTicks());

/** The shopping list, also in a shop without internet: then the latest one this phone saw. */
async function fetchList(plan) {
  try {
    const list = await api(`/plans/${plan.id}/shopping-list`);
    localStorage.setItem(LIST_KEY, JSON.stringify(list));
    return list;
  } catch (err) {
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(LIST_KEY) || "null"); } catch { /* not ours */ }
    if (err.status !== 0 || saved?.plan_id !== plan.id) throw err;
    return saved;
  }
}

/** For the one who walks around in the shop, whether or not the app can fill a cart. */
async function shopListSheet() {
  const plan = state.plan;
  await busy("Henter indkøbslisten…", () => ensureList(plan));
  openSheet(`
    <h2>Indkøbsliste</h2>
    <p class="muted" style="margin-top:0">Alle i husstanden ser de samme krydser på deres egen telefon.</p>
    ${listHtml(plan, [])}`);
  syncTicks();
}
