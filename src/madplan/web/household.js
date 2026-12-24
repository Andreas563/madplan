"use strict";
// What one member changes, the others see by themselves: dishes, goods, prices, the store and the
// cart. While the app is open and in use it asks for a few small marks, and fetches only what is
// new. Two changes to the same dish never overwrite each other: the server refuses the last one
// ("was"), and this phone shows what is there now.

const LOOK_EVERY = 8000;
const LOOK_IDLE = 10 * 60 * 1000; // an open window nobody uses stops asking
const household = { seen: null, look: null, writes: 0, writeNo: 0 };

/** The dishes as they are shown, to tell another phone's change from this one's own. */
const dishesOf = (p) => JSON.stringify([p.id, p.dinners.map((d) => [d.recipe_id, !!d.skipped, !!d.leftover, d.portions]), (p.extras || []).map((e) => [e.id, e.portions]), p.variants || {}]);

const mayLook = () => document.visibilityState === "visible" && !!localStorage.getItem(TOKEN_KEY) && !!state.me && !!state.profile
  && !state.offline && !guide.kind && !$("#tabs").hidden && !household.writes && Date.now() - lastTouch < LOOK_IDLE;

/** Fetch what the others have changed since the last look. */
function lookAtHousehold() {
  if (household.look || !mayLook()) return household.look || Promise.resolve();
  household.look = takeChanges().catch(() => {}).finally(() => { household.look = null; }); // no connection: at the next look
  return household.look;
}

async function takeChanges() {
  const { writeNo } = household;
  const shown = state.plan?.id;
  // Something was changed on this phone meanwhile: what we fetched may be from before it.
  const late = () => household.writes > 0 || household.writeNo !== writeNo || state.plan?.id !== shown;
  const now = await api(`/household/now${shown ? `?plan_id=${encodeURIComponent(shown)}` : ""}`);
  const before = household.seen;
  const changed = Object.entries(now.plans).filter(([start, mark]) => before?.plans[start] !== mark);
  const fresh = await Promise.all(changed.map(([, mark]) => api(`/plans/${encodeURIComponent(mark.split(":")[0])}`)));
  if (late()) return;
  const same = (key) => !before || (before.shown === shown && before[key] === now[key]);
  household.seen = { ...now, shown };

  let redraw = false;
  if (fresh.length) {
    const old = state.plan;
    const mine = old && fresh.find((p) => p.week_start === old.week_start);
    const isNew = fresh.some((p) => !state.periods.some((x) => x.week_start === p.week_start));
    setPlans([...fresh, ...state.periods]); // the first of two with the same age counts
    if (mine && !sameJson(mine, old)) {
      const emptied = !!mine.emptied !== !!old.emptied;
      const other = emptied || dishesOf(mine) !== dishesOf(old);
      const bought = !!mine.purchase !== !!old.purchase;
      if (other) await planChanged(mine);
      else { state.plan = mine; replacePlan(mine); }
      if (other || bought) toast(bought ? `Indkøbet er ${mine.purchase ? "markeret som købt" : "ikke længere købt"} på en anden telefon` : emptied ? `Kurven er ${mine.emptied ? "tømt" : "fyldt igen"} på en anden telefon` : "Madplanen er ændret på en anden telefon");
      redraw = other || bought || mine.store !== old.store || !sameJson(mine.sent, old.sent);
    } else if (!old && isNew) {
      state.plan = planForWeek(state.viewWeek || mondayOf(todayIso()));
      redraw = !!state.plan;
      if (redraw) await loadOrder();
    }
  }
  if (!same("orders")) { await loadOrder(); redraw = true; } else if (!same("goods")) await loadGoods();
  if (!same("prices") && !findingPrices()) {
    state.comparisonLoaded = false;
    if (state.tab === "indkob") await loadComparison();
    redraw = true;
  }
  if (!same("profile")) await refreshProfile();
  if (redraw) redrawPrices();
}

setInterval(lookAtHousehold, LOOK_EVERY);
document.addEventListener("visibilitychange", lookAtHousehold);
