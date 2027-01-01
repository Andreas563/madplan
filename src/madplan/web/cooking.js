// A dish that is open: its recipe, ingredients and cooking.
"use strict";

function resetShop() {
  state.comparison = null;
  state.nightPrices = null;
  state.comparisonLoaded = false;
}

async function loadRecipes() {
  if (!state.recipes) {
    const { recipes, countries } = await api("/recipes/index");
    const area = Object.fromEntries(countries.flatMap((c) => c.dishes.map((id) => [id, c.area])));
    for (const r of recipes) r.area = area[r.id]; // so a search for "asien" finds them
    Object.assign(state, { recipes, countries, fullRecipes: {} });
  }
  return state.recipes;
}

async function loadRecipe(id) {
  return (state.fullRecipes[id] ||= await api(`/recipes/${encodeURIComponent(id)}`));
}

/** The recipe the shown plan was made with. It can be another than the one chosen since. */
const planRecipe = (id) => api(`/recipes/${encodeURIComponent(id)}?plan_id=${encodeURIComponent(state.plan.id)}`);

/** What a search looks in. */
const cardText = (r) => (r.text ||= [r.name, r.about, r.cuisine, r.area, r.protein, ...r.tags, r.words].join(" ").toLowerCase());

/** Whether a text has a word that was searched for, also with another ending: "jordskokker" finds
 *  "jordskok". Only for searching, where one dish too many does no harm. What they like and do not
 *  like is decided by the server (foodwords.py). */
function hasWord(text, word) {
  if (text.includes(word)) return true;
  const one = word.replace(/rødder(ne)?$/, "rod").replace(/^ænder(ne)?$/, "and");
  const base = one.replace(/(erne|ene|er|en|et|e|r)$/, "");
  const short = base.replace(/([^aeiouyæøå])\1$/, "$1").replace(/([^aeiouyæøål])l$/, "$1"); // kartofler: kartof
  const many = one.replace(/rod$/, "rødder").replace(/([^aeiouyæøå])\1?el$/, "$1l"); // kartoffel: kartofler
  return [one, base, short, many].some((w) => w.length >= (w === one ? 3 : 4) && text.includes(w));
}

let wakeLock = null;
let askingWakeLock = false;
const SCREEN_ON_MS = 2 * 60 * 60 * 1000;
let lastTouch = Date.now();
let screenTimer;
/** The screen stays on while a dish is open, until nobody has touched it for two hours: a forgotten
 *  phone must not lie there lit and unlocked. The browser drops the lock when the app is hidden, so
 *  it is taken again when they come back. */
async function keepScreenOn() {
  const cooking = () => Date.now() - lastTouch < SCREEN_ON_MS && !$("#sheet").hidden && !!$("#sheet-body").querySelector("ol.steps, .guide.plain");
  if (askingWakeLock || !("wakeLock" in navigator)) return;
  askingWakeLock = true; // one at a time, else a lock could be lost and never let go
  try {
    for (;;) { // again when it was opened or closed while we asked
      const held = !!wakeLock && !wakeLock.released;
      if (cooking() === held || (!held && document.visibilityState !== "visible")) break;
      if (held) await wakeLock.release();
      else wakeLock = await navigator.wakeLock.request("screen");
    }
  } catch { /* not allowed, e.g. when the phone saves power: fine */ }
  askingWakeLock = false;
}
/** Someone is here: the two hours start again. */
function touched() {
  lastTouch = Date.now();
  clearTimeout(screenTimer);
  screenTimer = setTimeout(keepScreenOn, SCREEN_ON_MS + 1000); // a little late, never early
  keepScreenOn();
}
document.addEventListener("visibilitychange", () => (document.visibilityState === "visible" ? touched() : keepScreenOn()));
for (const event of ["pointerdown", "keydown"]) document.addEventListener(event, touched, { passive: true });

// Grams in one teaspoon, for what a kitchen measures with a spoon. The basket still counts grams.
const TSP = {
  "ingefær": 3, "tomatpuré": 6, "dijonsennep": 6, "kapers": 3, "honning": 7, "sukker": 4,
  "brun farin": 4, "ahornsirup": 6, "flormelis": 3, "kakaopulver": 2.5, "glutenfri bagepulver": 4,
  "natron": 5, "peberrod": 5, "ketchup": 5, "sambal oelek": 5, "tamarindpasta": 5,
  "glutenfri rød karrypasta": 5, "glutenfri grøn karrypasta": 5, "kanel": 2.5, "spidskommen": 2,
  "paprika": 2, "røget paprika": 2, "karry": 2, "garam masala": 2, "gurkemeje": 3, "oregano": 1,
  "tørret timian": 1, "kardemomme": 2, "muskatnød": 2, "kommen": 2, "chilipulver": 2.5,
  "stødt koriander": 2, "fennikelfrø": 2, "allehånde": 2, "sumak": 3, "majsstivelse": 3,
  "kartoffelmel": 3.5,
};
const SPOON_ML = ["olie", "olivenolie", "sesamolie", "tamari", "tamari glutenfri", "fiskesauce",
  "riseddike", "balsamico", "eddike", "sriracha"];

/** "½ tsk", "1½ spsk": null when grams or ml say it better. */
function spoons(name, amount, unit) {
  const per = unit === "g" ? TSP[name] : unit === "ml" && SPOON_ML.includes(name) ? 5 : 0;
  if (!per) return null;
  const tsp = amount / per;
  if (tsp > 18) return null; // more than 6 spsk: weigh it
  const big = tsp >= 3;
  const n = Math.max(big ? 1 : 0.25, big ? Math.round((tsp / 3) * 2) / 2 : Math.round(tsp * (tsp < 1 ? 4 : 2)) / (tsp < 1 ? 4 : 2));
  const part = { 0.25: "¼", 0.5: "½", 0.75: "¾" }[n % 1] || "";
  return `${Math.floor(n) || ""}${part} ${big ? "spsk" : "tsk"}`;
}

/** What the app expects them to have: it is not bought by itself. */
const isBasis = (i) => i.pantry || [i.name, i.shop_as].some((n) => n && (state.profile?.pantry || []).some((p) => p.toLowerCase() === n.toLowerCase()));

const isOff = (dish, i) => !!state.plan?.unticked?.[dish]?.includes(i.name);

/** The mark that chooses whether an ingredient is bought. What they are expected to have starts
    without it, and goes on the everyday goods when they tap it. */
function buyBox(dish, i) {
  const name = i.shop_as || i.name;
  const basis = isBasis(i);
  if (state.offline || (basis && (!goods.list || name.toLowerCase() === "vand"))) return `<span></span>`;
  const on = basis ? !!onList(name) : !isOff(dish, i);
  return `<button type="button" class="buy-check" role="checkbox" aria-checked="${on}" aria-label="Køb ${esc(name)}"
    data-action="${basis ? "basis" : "buy-ingredient"}" data-name="${esc(basis ? name : i.name)}" data-dish="${esc(dish)}"><span aria-hidden="true">✓</span></button>`;
}

const drawRecipe = () => { const box = $("#recipe-body"); if (box?.madeFrom) box.innerHTML = box.madeFrom(); };
function focusBuyBox({ name, dish }) {
  $(`.buy-check[data-name="${CSS.escape(name)}"][data-dish="${CSS.escape(dish)}"]`)?.focus({ preventScroll: true });
}

async function toggleBasis(el) {
  const { name } = el.dataset;
  const has = onList(name);
  el.disabled = true; // one at a time
  try { await (has ? takeOff(has) : addGood(name)); } finally {
    drawRecipe();
    focusBuyBox(el.dataset);
  }
}

/** Seen at once, and saved one after the other. The products stay in sight until the dish is closed. */
let buySave = Promise.resolve();
async function toggleBuy(el) {
  const { name, dish } = el.dataset;
  const { plan } = state;
  const on = el.getAttribute("aria-checked") !== "true";
  const rest = (plan.unticked?.[dish] || []).filter((n) => n !== name);
  plan.unticked = { ...plan.unticked, [dish]: on ? rest : [...rest, name] };
  drawRecipe();
  focusBuyBox(el.dataset);
  household.writes++; // what the other phones did is not fetched over it before it is saved
  const mine = buySave = buySave.then(async () => {
    try {
      const fresh = await api(`/plans/${plan.id}/ingredients`, { method: "PUT", body: { recipe_id: dish, name, on } });
      if (buySave !== mine) return; // they tapped again, and that answer is the newest
      if (state.plan?.id !== plan.id) return replacePlan(fresh);
      await planChanged(fresh);
    } catch (err) {
      if (err?.status === 401) return;
      const kept = await api(`/plans/${plan.id}`).catch(() => null); // show what is really saved
      if (kept && state.plan?.id === kept.id) await planChanged(kept);
      toast(err?.message || "Valget blev ikke gemt", true);
      drawRecipe();
    } finally { household.writes--; }
  });
  await mine;
  if (buySave === mine && ["uge", "indkob"].includes(state.tab)) render();
}

/** The products in the store they shop in, for an open dish: from the prices they have found, else
    from the night's products, which are only to look at. */
let dishGoods = { plan: null, store: null, lines: [] };
async function findDishGoods() {
  const { plan } = state;
  const store = shopStore();
  const known = dishGoods.plan === plan?.id && dishGoods.store === store ? dishGoods.lines : []; // until the new ones are here
  const mine = dishGoods = { plan: plan?.id, store, lines: known };
  const quote = selectedQuote();
  if (quote?.store === store) { mine.lines = quote.lines; return; }
  if (!plan || plan.purchase || state.offline) return;
  try {
    const { stores } = await api(`/plans/${plan.id}/night-prices?store=${encodeURIComponent(store)}`);
    if (dishGoods !== mine) return;
    mine.lines = (stores[0]?.lines || []).map((l) => ({ item: l.item, product: l.product, status: l.check ? "tjek" : "ok" }));
    drawRecipe();
  } catch { /* the dish can be read without them */ }
}

/** The product we buy for an ingredient, with its picture, price and offer. */
function buyRow(i, offers, dish, change) {
  const basis = isBasis(i);
  const good = basis && onList(i.shop_as || i.name);
  const line = basis ? good && goodLine(selectedQuote(), good.id) : chosenLine(i);
  const p = ["ok", "tjek"].includes(line?.status) ? line.product : null;
  const o = !p && !basis && offers.find((x) => x.ingredient === i.name && x.store === shopStore()); // never another store's
  const swap = change && p && !isOff(dish, i) ? swapButton(dishGoods.store, line) : "";
  const goods = `${basis ? "" : glutenChip(i)}${productLine(line)}`;
  return {
    pricefree: goods,
    pic: p ? productPic(dishGoods.store, p, goodsIcon(i.name), "s") : goodsIcon(i.name, "", "s"),
    text: `${goods}${o ? `<small class="made">${esc(calm(o.product))}</small>` : ""}
      ${p ? productSaving(p) : o ? `<span class="chip green">Tilbud ${kr(o.price)}</span>` : ""}`,
    side: `${p?.price ? `<span class="price">${kr(p.price)}</span>` : ""}${swap}`,
  };
}

/** The work, and the oven for itself: "20 min + 45 min i ovn". */
function timeText(r) {
  const oven = Number(r.oven_minutes) || 0;
  const long = oven >= 120 ? `${(oven / 60).toLocaleString("da-DK", { maximumFractionDigits: 1 })} timer` : `${oven} min`;
  return `${Number(r.minutes)} min${oven ? ` + ${long} i ovn` : ""}`;
}

/** Cooking what is bought: what each step uses and the products that came home. Null until the
    server has answered, and then the recipe is shown as before. */
let cooking = null;
async function findCooking(recipe) {
  const { plan } = state;
  if (!plan?.purchase || state.offline) return;
  const key = `${plan.id}:${recipe}`;
  if (cooking?.key !== key) cooking = { key, data: null, open: new Set(), done: new Set() };
  const mine = cooking;
  try {
    const data = await api(`/plans/${plan.id}/cooking/${encodeURIComponent(recipe)}`);
    if (cooking !== mine) return;
    mine.data = data;
    drawRecipe();
  } catch { /* the recipe can be read without it */ }
}

/** The steps, each with its ingredients folded under it. */
function cookingHtml(recipe, { amount, rest, freeze }) {
  const { lines, store } = cooking.data;
  const byName = new Map(recipe.ingredients.map((i) => [i.name, i]));
  // The recipe on this phone may be older than the answer.
  const steps = cooking.data.steps.map((names) => names.filter((name) => byName.has(name)));
  const firstIn = new Map(); // so an amount is not read as "once more" in a later step
  steps.forEach((names, n) => names.forEach((name) => firstIn.has(name) || firstIn.set(name, n)));
  const info = (i) => {
    const line = isBasis(i) ? null : lines.find((l) => lineName(l.item) === (i.shop_as || i.name));
    const out = (recipe.left_out || []).includes(i.name);
    const checked = line?.status === "tjek" && line.product && isApproved(store, line.product);
    let warning = line && !checked ? glutenChip(i, line) : "";
    if (!line && !out && lines.length && !isBasis(i) && !rest.includes(i.name)) warning = ` <span class="chip yellow">ikke købt</span>`;
    return { line, out, warning };
  };
  const row = (name, n) => {
    const i = byName.get(name);
    const { line, out, warning } = info(i);
    const p = line?.product;
    const icon = goodsIcon(i.name, "", "s");
    const again = firstIn.has(name) && firstIn.get(name) !== n;
    const marks = `${warning}${rest.includes(name) ? ` <span class="chip green">Rest</span>` : ""}${freeze.includes(name) ? ` <span class="chip">❄️ Frys</span>` : ""}`;
    return `<li class="${out ? "without" : ""}">${p ? productPic(store, p, goodsIcon(i.name), "s") : icon}
      <span class="what"><b>${esc(capital(name))}</b>${p ? `<small>${esc(calm(p.name))}</small>` : ""}${marks}</span>
      <span class="qty">${out ? "udelades" : esc(amount(i))}${again ? `<small>i alt · også trin ${firstIn.get(name) + 1}</small>` : ""}</span></li>`;
  };
  const loose = recipe.ingredients.filter((i) => !firstIn.has(i.name));
  const others = loose.length ? `<h3>${steps.length ? "Øvrige ingredienser" : "Ingredienser"}</h3><ul class="cook-ing">${loose.map((i) => row(i.name, -1)).join("")}</ul>` : "";
  // The others stand under the steps, so a warning on one of them is also said up here.
  const check = steps.length ? loose.filter((i) => info(i).warning && !/chip green/.test(info(i).warning)).map((i) => i.name) : [];
  return `
    ${steps.length ? "" : others}
    ${check.length ? `<div class="note">⚠️ Tjek <b>${esc(listed(check))}</b> under Øvrige ingredienser nedenfor.</div>` : ""}
    <h3>Sådan gør du</h3>
    <ol class="steps cook">${recipe.steps.map((text, n) => {
      const names = steps[n] || [];
      const open = cooking.open.has(n);
      const done = cooking.done.has(n);
      const g = recipe.guides?.[n];
      const warn = names.some((name) => info(byName.get(name)).warning);
      const body = `${names.length ? `<ul class="cook-ing">${names.map((name) => row(name, n)).join("")}</ul>` : ""}
        ${g ? `<button type="button" class="more" data-action="more" aria-expanded="false">💡 Mere vejledning ▾</button>
        <div class="guide" data-action="more" hidden>${guideHtml(g)}</div>` : ""}
        <button type="button" class="btn small step-done" data-action="cook-done" data-n="${n}" aria-pressed="${done}">${done ? "↺ Ikke færdig" : "✓ Færdig"}</button>`;
      return `<li class="${done ? "done" : ""}">
        <button type="button" class="step-head" data-action="cook-step" data-n="${n}" aria-expanded="${open}">${esc(text)}
          <span class="step-more">${names.length ? `${names.length} ${names.length === 1 ? "ingrediens" : "ingredienser"}` : "Vis"} ${open ? "▴" : "▾"}${warn ? ` <span class="chip yellow">⚠️ tjek</span>` : ""}</span></button>
        <div class="step-body" ${open ? "" : "hidden"}>${body}</div></li>`;
    }).join("")}</ol>
    ${steps.length ? others : ""}`;
}

function cookTap(el) {
  const n = Number(el.dataset.n);
  const { action } = el.dataset;
  if (action === "cook-step") {
    if (!cooking.open.delete(n)) cooking.open.add(n);
  } else {
    if (!cooking.done.delete(n)) { cooking.done.add(n); cooking.open.delete(n); }
  }
  drawRecipe();
  $(`#recipe-body [data-action="cook-step"][data-n="${n}"]`)?.focus({ preventScroll: true });
}

/** Ingredients and steps for so many portions. ``bought``: it is in the plan, so we know the products.
    ``offers``, ``rest`` and ``freeze`` are the plan's notes on the ingredients. ``pick``: the
    attributes of the plus and minus that change the number, when it can be changed. */
function recipeHtml(recipe, portions, { bought = true, offers = [], rest = [], freeze = [], pick = "", note = "", change = false } = {}) {
  const scale = portions / recipe.servings;
  const without = (i) => (recipe.left_out || []).includes(i.name);
  const amount = (i) => {
    // Our own dinners say "efter smag" for spices. A cake needs the right amount of sugar.
    if (i.to_taste || (i.group === "smag" && !recipe.own && !recipe.country && !recipe.source && recipe.kind === "aftensmad")) return "efter smag";
    const n = i.amount * scale;
    if (i.unit === "stk") return `${Math.max(0.5, Math.round(n * 2) / 2).toLocaleString("da-DK")} stk`;
    const spoon = spoons(i.name, n, i.unit);
    if (spoon) return spoon;
    const v = n < 20 ? Math.round(n) || 1 : Math.round(n / 5) * 5;
    return `${v.toLocaleString("da-DK")} ${i.unit}`;
  };
  const chips = (i) => [
    rest.includes(i.name) ? ` <span class="chip green">Rest</span>` : "",
    freeze.includes(i.name) ? ` <span class="chip">❄️ Frys</span>` : "",
    isBasis(i) && !i.side ? ` <span class="chip">Basisvare</span>` : "",
  ].join("");
  const eating = bought && !!state.plan?.purchase; // bought: no prices and nothing else to choose
  const row = (i) => {
    if (without(i)) return `<li class="without"><span>${goodsIcon(i.name, "", "s")}<s>${esc(i.name)}</s> <span class="chip yellow">udelades</span></span><span class="muted ing-side">købes ikke</span></li>`;
    if (!bought) return `<li data-action="tick"><span>${goodsIcon(i.name, "", "s")}${esc(i.name)}${chips(i)}</span><span class="muted ing-side">${esc(amount(i))}${ingredientKcal(recipe.nutrition, i.name)}</span></li>`;
    const b = buyRow(i, offers, recipe.id, change);
    if (eating) { b.text = b.pricefree; b.side = ""; }
    const off = !isBasis(i) && isOff(recipe.id, i);
    return `<li class="buy ${change ? "" : "fixed"} ${off ? "off" : ""}" data-action="tick">${change ? buyBox(recipe.id, i) : ""}${b.pic}
      <span class="what"><b>${esc(capital(i.name))}</b> <span class="muted">${i.side ? "" : esc(amount(i))}</span> <span class="muted">${i.side ? "" : ingredientKcal(recipe.nutrition, i.name)}</span>${chips(i)}${off ? "" : b.text}</span>
      <span class="ing-side">${off ? "" : b.side}</span></li>`;
  };
  const step = (d, text) => `<button data-action="portions" data-d="${d}" ${pick} aria-label="${text}">${d < 0 ? "−" : "+"}</button>`;
  const ingredients = [...recipe.ingredients].sort((a, b) => rest.includes(b.name) - rest.includes(a.name));
  const tail = `
    ${freeze.length ? `<p class="muted small ing-note">❄️ Frys ved levering, og tø op i køleskabet dagen før. Bruges pakken til flere retter, så del den først. Datoen på pakken gælder.</p>` : ""}
    ${recipe.left_out?.length ? `<div class="note">🌿 Lav retten uden <b>${esc(listed(recipe.left_out))}</b>, også når trinnene nævner det.</div>` : ""}`;
  const baby = babies().length ? `<div class="note">👶 <b>Til ${esc(babyNames())}:</b> ${BABY_FOOD}</div>` : "";
  if (bought && state.plan?.purchase && cooking?.data && cooking.key === `${state.plan.id}:${recipe.id}` && recipe.steps?.length) {
    return `
      ${pick ? `<div class="stepper portions"><h3>Portioner</h3><div class="ctl">${step(-1, "Færre portioner")}<b aria-live="polite">${portionsText(portions)}</b>${step(1, "Flere portioner")}</div></div>`
        : `<p class="muted">${portionsText(portions)}</p>`}
      ${note ? `<p class="muted small ing-note">${note}</p>` : ""}
      ${tail}
      ${cookingHtml(recipe, { amount, rest, freeze })}
      ${baby}`;
  }
  return `
    ${optionsHtml(eating ? { ...recipe, options: [] } : recipe)}
    ${pick ? `<div class="stepper portions"><h3>Ingredienser</h3><div class="ctl">${step(-1, "Færre portioner")}<b aria-live="polite">${portionsText(portions)}</b>${step(1, "Flere portioner")}</div></div>`
      : `<h3>Ingredienser · ${portionsText(portions)}</h3>`}
    ${note ? `<p class="muted small ing-note">${note}</p>` : ""}
    ${nutritionHtml(recipe.nutrition)}
    <ul class="ing">${ingredients.map(row).join("")}</ul>
    ${change && recipe.sides?.length ? `<h3>Forslag til tilbehør</h3>
      ${recipe.ready?.needs ? `<p class="muted small ing-note">Der er ikke ${esc(recipe.ready.needs)} i pakken.</p>` : ""}
      <ul class="ing">${recipe.sides.map((name) => row({ name, side: true, pantry: true })).join("")}</ul>` : ""}
    ${tail}
    ${recipe.steps?.length ? `<h3>Sådan gør du</h3>
      <ol class="steps">${recipe.steps.map((step, n) => {
      const g = recipe.guides?.[n];
      return `<li data-action="tick">${esc(step)}${g ? `
        <button type="button" class="more" data-action="more" aria-expanded="false">💡 Mere vejledning ▾</button>
        <div class="guide" data-action="more" hidden>${guideHtml(g)}</div>` : ""}</li>`;
    }).join("")}</ol>` : ""}
    ${baby}`;
}

/** Changed at once on the screen. The plan is saved when they stop tapping. */
let portionSave = null;
function changePortions(el) {
  const { day, extra } = el.dataset;
  const { plan } = state;
  const what = extra ? plan.extras.find((e) => e.id === extra) : plan.dinners[Number(day)];
  if (!what) return;
  const portions = Math.min(50, Math.max(1, what.portions + Number(el.dataset.d)));
  if (portions === what.portions) return;
  if (!extra) what.cook_portions += portions - what.portions;
  what.portions = portions;
  const box = el.closest("#recipe-body");
  const at = el.dataset.d;
  box.innerHTML = box.madeFrom();
  box.querySelector(`[data-action=portions][data-d="${at}"]`)?.focus({ preventScroll: true });
  if (portionSave) clearTimeout(portionSave.timer);
  const path = extra ? `extras/${encodeURIComponent(extra)}` : `dinners/${day}`;
  // Another dish was changed a moment ago: that one is saved now.
  if (portionSave && portionSave.path !== path) portionSave.run();
  else if (portionSave) household.writes--; // this one takes its place
  household.writes++; // what the other phones did is not fetched over it before it is saved
  const save = { path, run: async () => {
    if (portionSave === save) portionSave = null;
    try {
      const fresh = await api(`/plans/${plan.id}/${path}/portions`, { method: "PUT", body: extra ? { portions } : { portions, was: what.recipe_id } });
      if (portionSave) return; // they tapped again meanwhile, and that is saved in a moment
      if (state.plan?.id !== plan.id) return replacePlan(fresh);
      await planChanged(fresh);
      if (fresh.purchase) toast("Husk, at varerne allerede er købt");
    } catch (err) {
      if (err?.status === 401) return;
      const kept = await api(`/plans/${plan.id}`).catch(() => null); // show what is really saved
      if (kept) { replacePlan(kept); if (state.plan?.id === kept.id) state.plan = kept; }
      toast(err?.message || "Antallet blev ikke gemt", true);
      closeSheet();
    } finally { household.writes--; }
    if (["uge", "indkob"].includes(state.tab)) render();
  } };
  save.timer = setTimeout(save.run, 700);
  portionSave = save;
}

/** After "Skift" from a dish: back to it, with the new product. ``open``: opens the dish again. */
let dishOpen = null;

/** The recipe in an open sheet. It is drawn again when the number of portions changes. */
function putRecipe(html) {
  const box = $("#recipe-body");
  box.madeFrom = html;
  findDishGoods();
  drawRecipe();
  keepScreenOn(); // the steps are here now
}

/** The day after eats what is cooked today. */
const eatsLeftovers = (d) => !!d?.leftover && (!d.skipped || !!d.had);
/** Rye bread with pålæg. The server makes the dish from what is in its id (rye.py). */
const isRye = (d) => !!d?.recipe_id?.startsWith("rygbroed.");
/** A ready meal from the store (ready.py). */
const isReady = (d) => !!d?.recipe_id?.startsWith("faerdig.");

/** Leave a day out, or take it in again. The server puts leftovers right and says what changed. */
async function skipDay(day) {
  const skipped = !state.plan.dinners[day].skipped;
  const { id } = state.plan;
  document.querySelectorAll(".day-check").forEach((b) => (b.disabled = true)); // one at a time
  try {
    const { plan, notes } = await api(`/plans/${id}/dinners/${day}/skipped`, { method: "PUT", body: { skipped, was: state.plan.dinners[day].recipe_id } });
    if (state.plan?.id !== id) return replacePlan(plan); // they went to another week meanwhile
    await planChanged(plan);
    // The cart is theirs to change: we only say that it no longer fits.
    if (!plan.purchase && savedCheckout()?.outdated) notes.push("Kurven i butikken er ikke ændret. Tryk på Fyld igen, så den passer.");
    state.dayNote = notes.length ? { plan, day, text: notes.join(" ") } : null;
    toast(`${plan.dinners[day].weekday} er ${skipped ? "fravalgt" : "med igen"}`.replace(/^./, (c) => c.toUpperCase()));
  } finally {
    if (state.tab === "uge") {
      render();
      $(`.day-check[data-day="${day}"]`)?.focus({ preventScroll: true });
    }
  }
}

async function openDinner(day) {
  const d = state.plan.dinners[day];
  if (isGone(d)) return;
  if (d.skipped && !d.had) {
    return openSheet(`
      <h2>${esc(d.name)}</h2>
      <p class="muted" style="margin-top:0"><span style="text-transform:capitalize">${esc(d.weekday)}</span> ${esc(fmtDate(d.date))} · fravalgt</p>
      <p>Der købes ikke ind til aftensmaden den dag. Madpakken er stadig med.</p>
      ${state.offline || weekOver(state.plan) ? "" : `<button class="btn primary" data-action="skip-day" data-day="${day}">✓ Vælg dagen til igen</button>`}`);
  }
  let recipe = null;
  try { recipe = await planRecipe(d.recipe_id); } catch { /* offline */ }
  if (!state.offline) {
    await Promise.all([loadComparison(), ensureList(state.plan)].map((p) => p.catch(() => {})));
  }
  const mp = (state.plan.madpakker || []).find((m) => m.leftovers_from === d.recipe_id);
  const next = state.plan.dinners[day + 1];
  const doubled = eatsLeftovers(next);
  const reheat = recipe?.leftovers_guide ? `<h3>Gem og varm resterne</h3><div class="guide plain">${guideHtml(recipe.leftovers_guide)}</div>` : "";
  const when = `<span style="text-transform:capitalize">${esc(d.weekday)}</span> ${esc(fmtDate(d.date))}`;
  if (d.leftover) {
    return openSheet(`
      <h2>${esc(d.name)}</h2>
      <p class="muted" style="margin-top:0">${when} · ingen madlavning</p>
      ${tasteHtml(day)}
      <h3>Ingredienser</h3>
      <ul class="ing"><li data-action="tick"><span>🍲 ${esc(d.name)} <span class="chip green">Rest</span></span><span class="muted">${portionsText(d.portions)}</span></li></ul>
      ${reheat}
      ${state.offline || d.had || state.plan.purchase ? "" : `<div class="spacer"></div>
        <button class="btn" data-action="leftovers" data-day="${day - 1}" data-on="0">🔀 Lav en ny ret i stedet</button>`}`);
  }
  const canChange = !state.offline && !d.had && !weekOver(state.plan) && !state.plan.purchase;
  const boughtIt = !!state.plan.purchase; // then the food comes first, and changing it is folded away
  openSheet(`
    <h2>${esc(d.name)}</h2>
    <p class="muted" style="margin-top:0">${when} · ${timeText(d)}</p>
    ${/^Har /.test(d.reason || "") ? `<div class="note">${esc(d.reason)}</div>` : ""}
    ${boughtIt ? "" : tasteHtml(day)}
    ${recipe ? `<div id="recipe-body"></div>${doubled ? reheat : ""}` : `<p class="muted">Opskriften kan ikke hentes lige nu.</p>`}
    ${boughtIt ? tasteHtml(day) : ""}
    ${canChange ? `<h3>Skift retten</h3>
    <div class="sheet-actions">
      ${isRye(d) ? `<button class="btn" data-action="swap" data-day="${day}">🔀 Andet pålæg</button>` : ""}
      <button class="btn" data-action="choose" data-day="${day}">${isRye(d) ? "📖 Vælg ret" : "🔀 Byt"}</button>
    </div>
    <div class="sheet-actions">
      <button class="btn" data-action="swap" data-day="${day}" data-rye="${isRye(d) ? "0" : "1"}">${isRye(d) ? "🍲 Varm mad i stedet" : "🍞 Rugbrød i stedet"}</button>
      <button class="btn" data-action="ready" data-day="${day}">${isReady(d) ? "🍕 Anden færdigret" : "🍕 Færdigret i stedet"}</button>
    </div>` : ""}
    ${next && !next.skipped && !d.had && !state.offline && !boughtIt && !isRye(d) && !isReady(d) ? `<label class="toggle"><span>🍲 Lav dobbelt til i morgen${!doubled && !recipeKeeps(recipe) ? "<small>Retten er bedst frisk</small>" : ""}</span>
      <input type="checkbox" data-action="leftovers" data-day="${day}" data-on="${doubled ? "0" : "1"}" ${doubled ? "checked" : ""}></label>` : ""}`);
  if (!recipe) return;
  dishOpen = () => openDinner(day);
  putRecipe(() => {
    const now = state.plan.dinners[day];
    const more = now.cook_portions - now.portions;
    const to = [doubled && "aftensmad i morgen", mp && `madpakke ${mp.weekday}`].filter(Boolean).join(" og ");
    return recipeHtml(recipe, now.cook_portions, {
      offers: now.offers || [], rest: now.uses_leftovers || [], freeze: now.freeze || [],
      change: canChange, pick: !state.offline && !d.had && !weekOver(state.plan) ? `data-day="${day}"` : "", note: more > 0 && to ? `Heraf ${portionsText(more)} til ${esc(to)}` : "",
    });
  });
  findCooking(recipe.id);
}

function recipeKeeps(recipe) {
  return Boolean(recipe?.leftovers_ok);
}

async function setLeftovers(day, on) {
  closeSheet();
  await busy(on ? "Laver dobbelt, så der er rester i morgen…" : "Finder en ny ret til dagen efter…", async () => {
    await planChanged(await api(`/plans/${state.plan.id}/dinners/${day}/leftovers`, { method: "PUT", body: { on, was: state.plan.dinners[day].recipe_id } }));
  });
  toast(on ? "🍲 I morgen er der rester" : "Ny ret i morgen");
  renderWeek();
  openDinner(on ? day : day + 1);
}

/** The line in the latest price comparison for an ingredient we buy. */
const chosenLine = (i) => isBasis(i) || dishGoods.plan !== state.plan?.id ? null : dishGoods.lines.find((l) => lineName(l.item) === (i.shop_as || i.name));

/** REMA writes names in capitals: "HØNSEBOUILLON" is shown as "Hønsebouillon". */
const calm = (name) => name && name === name.toUpperCase() ? name.charAt(0) + name.slice(1).toLowerCase() : name || "";

/** The product chosen for a line, in small text: "Knorr · Hønsebouillon". The name is left out
    when it only repeats the line. */
function productLine(l) {
  if (!l?.product || !["ok", "tjek"].includes(l.status)) return "";
  const { brand, name } = l.product;
  const text = [brand, name.toLowerCase() === lineName(l.item).toLowerCase() ? "" : calm(name)].filter(Boolean).join(" · ");
  return text ? `<small class="made">${esc(text)}</small>` : "";
}

/** What the store writes is in the product, folded together. Fetched when it is opened, if the
    prices did not come with it. */
const declared = new Map(); // "store:id": the text, or "" when the store has none
const declText = (text) => (text ? `<p>${esc(text)}</p><p>Fra butikkens hjemmeside. Pakken gælder, hvis den siger noget andet.</p>`
  : `<p>Butikken viser ingen varedeklaration. Se på pakken.</p>`);
function declarationHtml(p, store = p?.store) {
  if (!p?.id) return "";
  const key = `${store}:${p.id}`;
  if (p.declaration) declared.set(key, p.declaration);
  return `<details class="decl" data-decl="${esc(key)}"><summary>Varedeklaration</summary><div>${declared.has(key) ? declText(declared.get(key)) : ""}</div></details>`;
}
document.addEventListener("toggle", async (e) => { // does not bubble, so it is caught on the way down
  const key = e.target.open && e.target.dataset?.decl;
  if (!key || declared.has(key)) return;
  const show = (html) => { e.target.querySelector("div").innerHTML = html; };
  show(`<p>Henter…</p>`);
  const [store, ...id] = key.split(":");
  try {
    declared.set(key, (await api(`/products/${encodeURIComponent(store)}/${encodeURIComponent(id.join(":"))}/declaration`)).declaration || "");
    show(declText(declared.get(key)));
  } catch (err) {
    if (err.status !== 401) show(`<p>${esc(err.message)}</p>`);
  }
}, true);

// What the gluten check found for an ingredient, from the latest price comparison. Says
// "glutenfri" only when the chosen product passed the check (labelled or approved by you).
function glutenChip(i, line = chosenLine(i)) {
  if (!line) return "";
  if (line.anyway) return ` ${anywayChip(line)}`;
  if (line.status === "ok" && /mærket glutenfri|godkendt af jer/i.test(line.gluten?.reason || "")) {
    return ` <span class="chip green" title="${esc(line.gluten.reason)}">✓ glutenfri</span>`;
  }
  if (line.status === "tjek") return ` ${lineCheck(line)}`;
  if (line.status === "ikke_glutenfri") return ` <span class="chip red">${line.gluten?.allergens?.length ? `kun med ${esc(listed(line.gluten.allergens))}` : "ingen glutenfri fundet"}</span>`;
  if (line.status === "mangler") return ` <span class="chip red">ikke fundet</span>`;
  return "";
}

async function ensureList(plan) {
  if (!plan || (state.list?.plan_id === plan.id && state.listFor === plan)) return state.list;
  state.list = await fetchList(plan);
  state.listFor = plan;
  return state.list;
}

function pantryNote() {
  const check = state.list?.plan_id === state.plan?.id ? state.list.pantry_allergy_check || [] : [];
  const out = state.list?.plan_id === state.plan?.id ? state.list.left_out || [] : [];
  return conflictNote() + (out.length ? `<div class="note green">🌿 <b>Købes ikke, fordi I undgår det:</b> ${out.map((o) => `${esc(o.name)} (${esc(listed(o.dishes))})`).join(", ")}.</div>` : "") + (check.length ? `<div class="note">⚠️ <b>Basisvarer, læs etiketten:</b> ${esc(check.join(", "))}.</div>` : "");
}

/** 👍 and 👎 on a dish: the same lists as chosen and left out under Opskrifter. Taste only:
 *  gluten and allergies are checked as for every other dish. */
const TASTE = [
  ["favourite_recipes", "👍 God", "👍 Gemt. Den kommer oftere."],
  ["excluded_recipes", "👎 Ikke igen", "👎 Gemt. Den foreslås ikke igen."],
];
/** ``row``: the two small ones on the dish itself, in a bought week. */
function tasteHtml(day, row = false) {
  const d = state.plan.dinners[day];
  if (state.offline || !state.profile || isRye(d) || isReady(d)) return "";
  return `<div class="${row ? "row-taste" : "sheet-actions taste"}" role="group" aria-label="Hvad synes I om ${row ? esc(d.name) : "retten"}?">${TASTE.map(([key, label]) => {
    const on = (state.profile[key] || []).includes(d.recipe_id);
    return `<button class="btn ${on ? "on" : ""}" data-action="taste" data-day="${day}" data-list="${key}" aria-pressed="${on}"${row ? ` aria-label="${label.slice(3)}"` : ""}>${row ? label.split(" ")[0] : label}</button>`;
  }).join("")}</div>`;
}

async function rateDinner(day, key) {
  const id = state.plan.dinners[day].recipe_id;
  const p = state.profile;
  const [, , message] = TASTE.find(([k]) => k === key);
  const [other] = TASTE.find(([k]) => k !== key);
  const on = !(p[key] || []).includes(id);
  p[key] = (p[key] || []).filter((x) => x !== id).concat(on ? [id] : []);
  if (on) p[other] = (p[other] || []).filter((x) => x !== id);
  const row = $(".sheet-actions.taste");
  if (row) row.outerHTML = tasteHtml(day); // at once, and the recipe stays where it was scrolled to
  if (state.tab === "uge") renderWeek();
  await saveProfile(on ? message : "Fortrudt");
}

/** ``rye``: "1" for rye bread with pålæg that day, "0" for hot food again. ``ready``: this ready
 * meal, as {store, id}. */
async function swapDinner(day, recipeId, rye, ready) {
  const next = state.plan.dinners[day + 1];
  closeSheet();
  await busy(rye === "1" ? "Finder pålæg…" : "Finder en anden ret…", async () => {
    state.plan = await api(`/plans/${state.plan.id}/dinners/${day}/swap`, {
      method: "POST", body: { was: state.plan.dinners[day].recipe_id, ...(ready ? { ready } : recipeId ? { recipe_id: recipeId } : rye ? { rye: rye === "1" } : {}) },
    });
    await planChanged(state.plan);
  });
  const after = state.plan.dinners[day + 1];
  // Bread leaves nothing for tomorrow, so the server found a dish for that day too.
  const also = (ready || rye === "1") && next?.leftover && !after.leftover ? `. ${after.weekday}: ${after.name}` : "";
  toast(`${state.plan.dinners[day].weekday}: ${state.plan.dinners[day].name}${also}`);
  render();
}
