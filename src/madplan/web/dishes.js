// Finding a dish, and the household's own recipes.
"use strict";

// Find a dish -------------------------------------------------------------------------------
// One place to search all recipes: to change a dinner, or to add a dish or dessert beside it.

const KIND_NAMES = { aftensmad: "Aftensmad", dessert: "Dessert", tilbehør: "Tilbehør" };
const OWN_KINDS = ["aftensmad", "dessert"];
const KIND_FILTERS = { alle: "Alle", aftensmad: "🍽️ Aftensmad", dessert: "🍰 Dessert", tilbehør: "🥗 Tilbehør", egne: "📝 Mine" };
const dishPill = (r) => (r.kind === "tilbehør" ? `<div class="pill">🥗</div>` : r.kind === "dessert" ? `<div class="pill">🍰</div>` : pill(r.protein));
const extraEmoji = (e) => (e.kind === "dessert" ? "🍰" : "➕");

async function chooseDinner(day) {
  return findDish({ day, instead: true, filter: "aftensmad" });
}

/** Which dishes their words about taste are about. Fetched again when the settings change. */
async function loadTaste() {
  await saving;
  try { state.taste ||= await api("/profile/taste"); } catch { state.taste = null; }
  return state.taste;
}

function newFind(start) {
  const first = state.plan.dinners.findIndex((d) => d.date >= todayIso() && !d.skipped);
  state.find = { q: "", filter: "alle", day: Math.max(0, first), instead: false, portions: Math.max(1, Math.round(state.plan.portions)), ...start };
}

async function findDish(start) {
  newFind(start);
  const f = state.find;
  const suggest = async () => { // without them all dishes are still there to search in
    try { f.suggested = await api(`/plans/${state.plan.id}/dinners/${f.day}/suggestions`); } catch (err) { if (err.status === 401) throw err; }
  };
  await busy(f.instead ? "Finder forslag…" : "Henter opskrifter…", () => Promise.all([loadRecipes(), loadTaste(), f.instead && suggest()]));
  findSheet();
}

function findSheet() {
  const f = state.find;
  const kinds = f.instead ? ["aftensmad", "egne"] : Object.keys(KIND_FILTERS);
  openSheet(`
    <h2>${f.instead ? `Vælg en ret til ${esc(state.plan.dinners[f.day].weekday)}` : "Tilføj ret eller dessert"}</h2>
    <input type="search" id="find-q" aria-label="Søg i opskrifter" placeholder="Søg: laks, chokolade, italiensk…" maxlength="60" value="${esc(f.q)}">
    <div class="spacer" style="height:8px"></div>
    <div class="filters">${kinds.map((k) => `<button data-action="find-filter" data-kind="${k}" class="${f.filter === k ? "on" : ""}" aria-pressed="${f.filter === k}">${KIND_FILTERS[k]}</button>`).join("")}</div>
    <button class="btn" data-action="own-new">📝 Skriv jeres egen opskrift</button>
    ${aiButton()}
    <div class="spacer" style="height:10px"></div>
    <div id="find-list">${findList()}</div>`);
  $("#find-q").addEventListener("input", (e) => {
    f.q = e.target.value;
    $("#find-list").innerHTML = findList();
  });
}

function findList() {
  const f = state.find;
  const words = f.q.toLowerCase().split(/\s+/).filter(Boolean);
  const favs = new Set(state.profile?.favourite_recipes || []);
  const inPlan = new Set(state.plan.dinners.filter((d) => !isGone(d)).map((d) => d.recipe_id));
  const inName = (r) => words.some((w) => hasWord(r.name.toLowerCase(), w));
  const list = state.recipes
    .filter((r) => r.gluten !== "only_view" && !clash(r).length && (!f.instead || (r.kind === "aftensmad" && !inPlan.has(r.id))))
    .filter((r) => f.filter === "alle" || (f.filter === "egne" ? r.own : r.kind === f.filter))
    // Without a search we leave out what they do not like, and the big collection has its own tab.
    // A search shows everything.
    .filter((r) => { const t = cardText(r); return words.length ? words.every((w) => hasWord(t, w))
      : !state.taste?.hidden.includes(r.id) && !isExcluded(r.id) && (!r.world || favs.has(r.id)); })
    .sort((a, b) => (words.length ? inName(b) - inName(a) : 0) || !!unwanted(a).length - !!unwanted(b).length || favs.has(b.id) - favs.has(a.id) || a.name.localeCompare(b.name, "da"));
  if (!list.length) {
    return `<p class="muted center">${words.length ? `Ingen opskrifter passer på "${esc(f.q.trim())}". Skriv den selv ovenfor.`
      : f.filter === "egne" ? "I har ingen egne opskrifter endnu." : "Ingen opskrifter her."}</p>`;
  }
  const row = (r, offer = null) => `<button class="pick" data-action="find-open" data-recipe="${esc(r.id)}">
    ${dishPill(r)}<span><b>${favs.has(r.id) ? "❤️ " : ""}${esc(r.name)}</b><br><small>${timeText(r)} · ${
      r.own ? `Jeres egen · ${KIND_NAMES[r.kind]}` : esc(r.about || r.tags.filter((t) => t !== r.kind).join(", "))}</small>
      ${offer ? `<span class="chip green">Tilbud: ${esc(offer.ingredient)} ${kr(offer.price)}</span>` : ""} ${unwantedChip(r)}</span></button>`;
  const suggested = words.length || f.filter !== "aftensmad" ? []
    : (f.suggested || []).map((s) => [list.find((r) => r.id === s.recipe_id), s.offers[0]]).filter(([r]) => r);
  const first = new Set(suggested.map(([r]) => r.id));
  return (suggested.length ? `<h3>Forslag</h3>${suggested.map(([r, o]) => row(r, o)).join("")}<h3>Alle retter</h3>` : "")
    + list.filter((r) => !first.has(r.id)).slice(0, SHOWN).map((r) => row(r)).join("")
    + (list.length > SHOWN ? `<p class="muted center">Viser ${SHOWN} af ${list.length}. Skriv et ord mere.</p>` : "");
}

async function dishSheet(id) {
  const f = state.find;
  const card = state.recipes.find((x) => x.id === id);
  if (!card || card.gluten === "only_view" || clash(card).length) return findSheet();
  const r = state.fullRecipes[id] || await busy("Henter opskriften…", () => loadRecipe(id));
  const today = todayIso();
  const days = state.plan.dinners.map((d, i) => ({ d, i })).filter(({ d }) => d.date >= today && !d.skipped);
  const readOnly = weekOver(state.plan) || state.offline || !days.length;
  const day = days.some(({ i }) => i === f.day) ? f.day : days[0]?.i;
  openSheet(`
    <button class="btn small" data-action="find-back">‹ Tilbage</button>
    <h2 style="margin-top:10px">${esc(r.name)}</h2>
    <p class="muted" style="margin-top:0">${KIND_NAMES[r.kind]} · ${timeText(r)}${r.own ? " · jeres egen opskrift" : ""}</p>
    ${unwanted(card).length ? `<div class="note">Retten har ${esc(listed(unwanted(card)))}, som I helst undgår.</div>` : ""}
    ${readOnly ? "" : `<div class="stack">
      <div id="dish-day">${choices("dish-day", "Hvilken dag?", days.map(({ d, i }) =>
        [i, `${capital(d.weekday.slice(0, 3))} ${fmtDate(d.date)}`]), day)}
        <p class="muted small" aria-live="polite"></p></div>
      ${f.instead ? "" : `<div class="stepper"><span>Portioner</span><div class="ctl">
        <button data-action="dish-portions" data-id="${esc(r.id)}" data-d="-1" aria-label="Færre portioner">−</button><b id="dish-n">${f.portions}</b>
        <button data-action="dish-portions" data-id="${esc(r.id)}" data-d="1" aria-label="Flere portioner">+</button></div></div>`}
      ${f.instead ? "" : `<button class="btn primary" data-action="dish-add" data-recipe="${esc(r.id)}">＋ Læg ved siden af aftensmaden</button>`}
      ${r.kind === "aftensmad" ? `<button class="btn ${f.instead ? "primary" : ""}" data-action="dish-swap" data-recipe="${esc(r.id)}">🔀 Brug i stedet for aftensmaden</button>` : ""}
    </div>`}
    ${state.plan.purchase && !readOnly ? `<div class="note">I har allerede købt ind til planen. Varerne til denne ret skal I selv købe.</div>` : ""}
    <div id="dish-body">${recipeHtml(r, f.instead ? state.plan.portions : f.portions, { bought: false })}</div>
    ${r.own ? `<div class="sheet-actions"><button class="btn" data-action="own-edit" data-recipe="${esc(r.id)}">✏️ Ret opskriften</button>
      <button class="btn danger" data-action="own-delete" data-recipe="${esc(r.id)}">🗑️ Slet</button></div>` : ""}`);
  $("#dish-day")?.addEventListener("change", showDishDay);
  if (!readOnly) showDishDay();
}

const dishDay = () => Number($("#dish-day input:checked").value);
/** What they already eat on the chosen day. */
function showDishDay() {
  $("#dish-day p").textContent = `Aftensmad den dag: ${state.plan.dinners[dishDay()].name}`;
}

function dishPortions(id, step) {
  const f = state.find;
  f.portions = Math.min(50, Math.max(1, Math.round(f.portions + step)));
  $("#dish-n").textContent = f.portions;
  $("#dish-body").innerHTML = recipeHtml(state.fullRecipes[id], f.portions, { bought: false });
}

/** The plan came back changed: old prices and the filled cart no longer fit. */
async function planChanged(plan) {
  state.plan = plan;
  replacePlan(plan);
  resetShop();
  await loadOrder();
  if ($("#recipe-body")) await findDishGoods(); // the amounts are new, and "Skift" names the line
}

async function addDish(id) {
  const day = dishDay();
  await busy("Lægger retten i planen…", async () => planChanged(await api(`/plans/${state.plan.id}/extras`, {
    method: "POST", body: { recipe_id: id, day, portions: state.find.portions },
  })));
  closeSheet();
  toast(state.plan.purchase ? "Lagt i planen. Husk selv at købe varerne." : state.plan.emptied ? "Lagt i planen. Kurven er tømt, så varerne købes ikke." : "Lagt i planen og på indkøbslisten");
  render();
}

async function openExtra(id) {
  const e = (state.plan.extras || []).find((x) => x.id === id);
  if (!e) return;
  let recipe = null;
  try { recipe = await planRecipe(e.recipe_id); } catch { /* offline */ }
  if (!state.offline) await Promise.all([loadComparison(), ensureList(state.plan)].map((p) => p.catch(() => {})));
  const d = state.plan.dinners.find((x) => x.date === e.date);
  openSheet(`
    <h2>${extraEmoji(e)} ${esc(e.name)}</h2>
    <p class="muted" style="margin-top:0"><span style="text-transform:capitalize">${esc(d?.weekday || "")}</span> ${esc(fmtDate(e.date))} · ${timeText(e)} · ved siden af aftensmaden</p>
    ${recipe ? `<div id="recipe-body"></div>` : `<p class="muted">Opskriften kan ikke hentes lige nu.</p>`}
    ${state.offline || weekOver(state.plan) ? "" : `<div class="spacer"></div><button class="btn danger" data-action="extra-remove" data-id="${esc(e.id)}">Fjern fra planen</button>`}`);
  if (!recipe) return;
  dishOpen = () => openExtra(id);
  putRecipe(() => recipeHtml(recipe, state.plan.extras.find((x) => x.id === id).portions, {
    change: !state.offline && !weekOver(state.plan) && !state.plan.purchase,
    pick: state.offline || weekOver(state.plan) ? "" : `data-extra="${esc(id)}"`,
  }));
  findCooking(recipe.id);
}

async function removeExtra(id) {
  await busy("Fjerner retten…", async () => planChanged(await api(`/plans/${state.plan.id}/extras/${encodeURIComponent(id)}`, { method: "DELETE" })));
  closeSheet();
  toast("Fjernet fra planen og indkøbslisten");
  render();
}

// The household's own recipes ------------------------------------------------------------------

/** ``state.draft`` keeps what is written when the sheet is closed by mistake. */
function ownSheet(recipe = null) {
  if (recipe) state.draft = { ...recipe.own, id: recipe.id };
  else if (!state.draft || state.draft.id) state.draft = { name: state.find.q.trim(), kind: state.find.filter === "dessert" ? "dessert" : "aftensmad", minutes: 30, servings: 4, ingredients: "", steps: "" };
  const d = state.draft;
  openSheet(`
    <button class="btn small" data-action="find-back">‹ Tilbage</button>
    <h2 style="margin-top:10px">${d.id ? "Ret opskriften" : "Jeres egen opskrift"}</h2>
    <form id="own-form">
      <label class="field"><span>Navn</span><input type="text" name="name" maxlength="100" value="${esc(d.name)}" placeholder="Fx Mormors gryderet"></label>
      ${choices("kind", "Type", OWN_KINDS.map((k) => [k, KIND_NAMES[k]]), d.kind)}
      <div class="two"><label class="field"><span>Portioner</span><input type="number" name="servings" min="1" max="50" inputmode="numeric" value="${esc(d.servings)}"></label>
        <label class="field"><span>Minutter</span><input type="number" name="minutes" min="1" max="1440" inputmode="numeric" value="${esc(d.minutes)}"></label></div>
      <label class="field"><span>Ingredienser, én på hver linje. I kan indsætte fra en hjemmeside.</span>
        <textarea name="ingredients" rows="8" maxlength="6000" placeholder="500 g hakket oksekød&#10;2 dl fløde&#10;1 løg">${esc(d.ingredients)}</textarea></label>
      <label class="field"><span>Sådan gør I, ét trin på hver linje (kan udelades)</span>
        <textarea name="steps" rows="6" maxlength="12000" placeholder="Brun kødet&#10;Tilsæt fløde, og lad det simre">${esc(d.steps)}</textarea></label>
    </form>
    <div id="own-result"></div>
    <button class="btn primary" data-action="own-check" id="own-go">${ordinary() ? "Tjek opskriften" : "🌾 Tjek for gluten"}</button>
    ${ordinary() ? "" : `<p class="muted small center" style="padding:6px 0 0">Appen bytter fx hvedemel og soja til glutenfri varer og viser jer det, før I gemmer.</p>`}`);
  $("#own-form").addEventListener("submit", (e) => e.preventDefault());
  $("#own-form").addEventListener("input", () => {
    readDraft();
    $("#own-result").innerHTML = ""; // changed after the check: check again before saving
    $("#own-go").hidden = false;
  });
}

function readDraft() {
  const data = Object.fromEntries(new FormData($("#own-form")));
  Object.assign(state.draft, data, { servings: Number(data.servings), minutes: Number(data.minutes) });
  const { id, ...body } = state.draft;
  return body;
}

/** What the gluten check says about each line. */
function checkedHtml(res) {
  const group = (status) => res.lines.filter((l) => l.status === status);
  const box = (color, title, lines, row) => (lines.length ? `<div class="note ${color}"><b>${title}</b><ul class="plain-list">${lines.map((l) => `<li>${row(l)}</li>`).join("")}</ul></div>` : "");
  const many = (l) => (l.to_taste ? "efter smag" : `${l.amount.toLocaleString("da-DK")} ${l.unit}`);
  return `
    ${box("red", "Skal ændres, før I kan gemme", group("refused"), (l) => `<b>${esc(l.text)}</b>: ${esc(l.note)}`)}
    ${res.lines.length ? "" : `<div class="note red">${esc(res.problems.join(" "))}</div>`}
    ${box("green", "Byttet til glutenfri", group("swapped"), (l) => `${esc(l.text)} → <b>${esc(l.name)}</b> (${esc(many(l))})`)}
    ${box("", `${checkWords()}, når I køber dem`, group("check"), (l) => `${esc(l.name)} (${esc(many(l))})${/nævner/.test(l.note) ? `: ${esc(l.note)}` : ""}`)}
    ${box("green", ordinary() ? "Ingredienser" : "Glutenfri råvarer", group("ok"), (l) => `${esc(l.name)} (${esc(many(l))})`)}`;
}

async function checkOwn() {
  const body = readDraft();
  if (body.name.trim().length < 2) return toast("Giv opskriften et navn.", true);
  if (!(body.servings >= 1 && body.servings <= 50)) return toast("Portioner skal være mellem 1 og 50.", true);
  if (!(body.minutes >= 1 && body.minutes <= 1440)) return toast("Skriv, hvor mange minutter retten tager.", true);
  const res = await busy("Tjekker ingredienserne…", () => api("/recipes/own/check", { method: "POST", body }));
  $("#own-result").innerHTML = `${checkedHtml(res)}
    ${res.recipe ? `<button class="btn primary" data-action="own-save">✓ Gem opskriften</button>` : res.lines.length && !res.lines.some((l) => l.status === "refused") ? `<div class="note red">${esc(res.problems.join(" "))}</div>` : ""}`;
  $("#own-go").hidden = !!res.recipe;
  $("#own-result").scrollIntoView({ behavior: "smooth", block: "start" });
}

async function saveOwn() {
  const body = readDraft();
  const { id } = state.draft;
  const saved = await busy("Gemmer opskriften…", () => api(id ? `/recipes/own/${encodeURIComponent(id)}` : "/recipes/own", { method: id ? "PUT" : "POST", body }));
  state.recipes = state.taste = null;
  state.draft = null;
  if (id) { resetShop(); state.listFor = null; await loadOrder(); }
  await loadRecipes();
  toast("Opskriften er gemt");
  if (saved.kind !== "aftensmad") state.find.instead = false;
  dishSheet(saved.id);
}

async function deleteOwn(id) {
  if (!confirm("Slette opskriften helt?")) return;
  await busy("Sletter…", () => api(`/recipes/own/${encodeURIComponent(id)}`, { method: "DELETE" }));
  state.recipes = state.taste = null;
  await loadRecipes();
  findSheet();
}
