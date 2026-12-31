// The recipes tab: every dish by area and country, to choose for the next plan or never see again.
// Loaded before app.js, whose helpers (state, api, esc, openSheet ...) are used here only after
// both are loaded. A dish's ingredients and steps are fetched when it is opened.
"use strict";

const RET_FILTERS = { alle: "Alle", valgt: "❤️ Tilvalgt", fravalgt: "🚫 Fravalgt", plan: "🌾 Glutenfri", dessert: "🍰 Dessert" };
const ALLERGEN_ICONS = {
  gluten: "🌾", krebsdyr: "🦐", æg: "🥚", fisk: "🐟", jordnødder: "🥜", soja: "🫛", mælk: "🥛", nødder: "🌰",
  selleri: "🥬", sennep: "🌭", sesam: "🫓", sulfitter: "🍷", lupin: "🌼", bløddyr: "🐚",
};
const SHOWN = 60; // a long list makes a phone slow
const recipeTab = { q: "", filter: "alle", without: "", areas: new Set(), open: new Set(), undo: null, dish: null };

const retList = (key) => state.profile?.[key] || [];
const isChosen = (id) => retList("favourite_recipes").includes(id);
// The household's allergies, for everyone together. The server decides; this only shows it.
// A diet is checked like an allergy (see diet.py). This is what the app says is in the food.
const DIET_CALLED = { pescetar: "kød", vegetar: "kød eller fisk", vegansk: "noget fra dyr" };
const listed = (words) => {
  const said = words.map((w) => DIET_CALLED[w] || w);
  return said.length > 1 ? `${said.slice(0, -1).join(", ")} og ${said.at(-1)}` : said[0] || "";
};
/** The strictest diet in the household counts for everyone, as gluten does. */
const diet = () => ["vegansk", "vegetar", "pescetar"].find((d) => (state.profile?.members || []).some((m) => m.diet === d)) || null;
const allergensOnly = (list) => list.filter((a) => a in ALLERGEN_ICONS);
const allergies = () => [...Object.keys(ALLERGEN_ICONS).filter((a) => (state.profile?.members || []).some((m) => (m.allergies || []).includes(a))), ...(diet() ? [diet()] : [])];
// Nobody avoids gluten, and they said so. Anything else, also what is missing, is gluten-free.
const ordinary = () => state.profile?.ordinary_goods === true && !state.profile.members.some(hasGluten);
const clash = (r) => allergies().filter((a) => r.allergens?.has.includes(a));
// What they would rather avoid. An allergy to the same goes before it.
const avoids = () => Object.keys(ALLERGEN_ICONS).filter((a) => !allergies().includes(a) && (state.profile?.members || []).some((m) => (m.avoids || []).includes(a)));
const unwanted = (r) => avoids().filter((a) => r.allergens?.has.includes(a));
const unwantedChip = (r) => (unwanted(r).length ? `<span class="chip yellow">Har ${esc(listed(unwanted(r)))}</span>` : "");

function dietPicker(m, i) {
  return `${choices(`diet-${i}`, "Kost", [[null, "Alt"], ["pescetar", "🐟 Pescetar"], ["vegetar", "🥕 Vegetar"], ["vegansk", "🌱 Vegansk"]], m.diet || null, { attrs: `data-member="${i}" data-field="diet"` })}`;
}

/** ``open``: in the guide, where it is what the step is about. */
function allergyPicker(m, i, open = false) {
  return `<details class="allergies" ${open ? "open" : ""}><summary><span>Allergier</span><small data-allergy-text="${i}">${esc(allergyText(m))}</small></summary>
    ${open ? "" : `<p class="muted small" style="margin:0 0 8px">Tryk på det, maden skal undgå. Det gælder hele husstanden, fordi køkken og gryder deles.</p>`}
    <div data-allergy-pick="${i}">${allergyChoices(m, i)}</div></details>`;
}
const picked = (m, field) => Object.keys(ALLERGEN_ICONS).filter((a) => (m[field] || []).includes(a));

// Gluten is on for a person with coeliac disease, with "gluten" among the allergies, or both. The
// two are saved apart because they differ in one thing: "gluten" also asks about traces. So
// coeliac disease from before it was moved in here shows as gluten too, and is checked as before.
const hasGluten = (m) => m.celiac || (m.allergies || []).includes("gluten");
const isOn = (m, a) => (a === "gluten" ? hasGluten(m) : [...(m.allergies || []), ...(m.avoids || [])].includes(a));
const allergyText = (m) => [hasGluten(m) ? (m.celiac ? "gluten (cøliaki)" : "gluten") : "", listed(picked(m, "allergies").filter((a) => a !== "gluten")), picked(m, "avoids").length ? `helst ikke ${listed(picked(m, "avoids"))}` : ""].filter(Boolean).join(", ") || "ingen";

/** The 14 to tap, and below them how strict each chosen one is. */
function allergyChoices(m, i) {
  const [strict, soft] = [picked(m, "allergies"), picked(m, "avoids")];
  const level = (a, how, text) => `<button data-action="member-allergy" data-i="${i}" data-a="${a}" data-how="${how}" aria-pressed="${(how === "avoids" ? soft : strict).includes(a)}">${text}</button>`;
  const rows = Object.keys(ALLERGEN_ICONS).filter((a) => a !== "gluten" && (strict.includes(a) || soft.includes(a)));
  return `<div class="alg-pick">${Object.keys(ALLERGEN_ICONS).map((a) => `<button data-action="member-allergy" data-i="${i}" data-a="${a}" data-how="" ${soft.includes(a) ? `class="soft"` : ""} aria-pressed="${isOn(m, a)}">${ALLERGEN_ICONS[a]} ${a}</button>`).join("")}</div>
    ${glutenChoices(m, i)}
    ${rows.length ? `<div class="alg-levels">${rows.map((a) => `<div role="group" aria-label="Hvor strengt: ${a}"><span>${ALLERGEN_ICONS[a]} ${a}</span><span class="alg-level">${level(a, "allergies", "Allergi")}${level(a, "avoids", "Helst undgå")}</span></div>`).join("")}</div>
    <p class="muted small" style="margin:8px 0 0"><b>Allergi:</b> kommer aldrig i madplanen eller kurven. <b>Helst undgå:</b> kan komme med, når der er for få andre retter, eller I selv vælger retten. Appen beder ikke om at læse etiketten.</p>` : ""}`;
}

/** Below a chosen gluten. Traces can only be let through with coeliac disease. */
function glutenChoices(m, i) {
  if (!hasGluten(m)) return "";
  const traces = (m.allergies || []).includes("gluten");
  return `<div class="alg-gluten">
    <label class="toggle"><span>Cøliaki<small>Maden er lige glutenfri. Ved cøliaki kan I selv vælge, om spor skal tjekkes.</small></span>
      <input type="checkbox" data-action="member-gluten" data-i="${i}" data-what="celiac" ${m.celiac ? "checked" : ""}></label>
    <label class="toggle"><span>Tjek også for spor<small>${m.celiac && !traces ? `"Kan indeholde spor af gluten" er i orden. Det siger Sundhedsstyrelsen om cøliaki.` : m.celiac ? `Appen beder jer tjekke varer med "kan indeholde spor af gluten".` : "Altid slået til, når cøliaki ikke er valgt."}</small></span>
      <input type="checkbox" data-action="member-gluten" data-i="${i}" data-what="traces" ${traces ? "checked" : ""} ${m.celiac ? "" : "disabled"}></label></div>`;
}

/** Coeliac disease or traces, on or off. Gluten itself always stays on. */
function pickGluten(el) {
  const m = state.profile.members[Number(el.dataset.i)];
  const rest = (m.allergies || []).filter((a) => a !== "gluten");
  if (el.dataset.what === "celiac") m.celiac = el.checked;
  const traces = el.dataset.what === "traces" ? el.checked : (m.allergies || []).includes("gluten");
  m.allergies = traces || !m.celiac ? [...rest, "gluten"] : rest;
  return allergyChanged(el.dataset.i, `[data-what="${el.dataset.what}"]`);
}

function allergyNote() {
  const soft = avoids().length ? `<div class="note">Madplanen undgår helst <b>${esc(listed(avoids()))}</b>. Kommer en ret med det alligevel med, står det på planen.</div>` : "";
  return (allergies().length ? `<div class="note" id="allergy-note">Nye madplaner undgår <b>${esc(listed(allergies()))}</b> i aftensmad, madpakker og ekstra retter, og varer med det kommer ikke i kurven.
    Er butikken ikke tydelig, beder appen jer læse etiketten. <b>Etiketten på varen gælder altid.</b> Appen er en hjælp og ingen garanti, især ved svær allergi.</div>` : "") + soft;
}

/** A tap on an allergen (on as an allergy, or off) or on how strict it is. Changed in place, so
    the list does not close or jump. */
function pickAllergy(el) {
  const m = state.profile.members[Number(el.dataset.i)];
  const { a, how, i } = el.dataset;
  const on = isOn(m, a);
  if (a === "gluten" && m.celiac) {
    if (!confirm(`${m.name || "Personen"} har cøliaki. Slå både gluten og cøliaki fra?`)) return;
    m.celiac = false;
  }
  if (a === "gluten" && !on) state.profile.ordinary_goods = false;
  const to = how || (on ? "" : "allergies");
  for (const field of ["allergies", "avoids"]) m[field] = (m[field] || []).filter((x) => x !== a).concat(to === field ? [a] : []);
  return allergyChanged(i, `[data-a="${a}"][data-how="${how}"]`);
}

function allergyChanged(i, focus) {
  const m = state.profile.members[Number(i)];
  const box = document.querySelector(`[data-allergy-pick="${i}"]`);
  box.innerHTML = allergyChoices(m, Number(i));
  box.querySelector(focus)?.focus({ preventScroll: true });
  document.querySelector(`[data-allergy-text="${i}"]`).textContent = allergyText(m);
  $("#allergy-box").innerHTML = allergyNote();
  showGlutenFree();
  guideLabel();
  forgetFood();
  return saveProfile().then(forgetFood); // again: something may have been fetched while it saved
}

/** Prices, offers and the shopping list were made for other allergies. */
function forgetFood() {
  forgetOffers();
  resetShop();
  state.list = state.listFor = null;
  forgetRecipes();
}

/** Which recipe a dish gets follows the allergies, what is left out and the preferred source. */
function forgetRecipes() {
  kcalKnown.clear();
  state.recipes = state.taste = null;
  state.fullRecipes = {};
  if (state.tab === "retter") renderRecipes();
}

/** Dishes in the plan from before the allergy was set. */
function dislikedNote() {
  const found = state.list?.plan_id === state.plan?.id ? state.list?.disliked || [] : [];
  return found.length ? `<div class="note">🙅 <b>Har noget, I ikke kan lide:</b>
    ${found.map((c) => `${esc(c.name)} (${esc(listed(c.allergens))})`).join(", ")}. Byt retten, hvis I vil af med den.</div>` : "";
}

function conflictNote() {
  const found = state.list?.plan_id === state.plan?.id ? state.list?.conflicts || [] : [];
  return (found.length ? `<div class="note red">⚠️ <b>Planen har retter, der ikke passer til jeres valg:</b>
    ${found.map((c) => `${esc(c.name)} (${esc(listed(c.allergens))})`).join(", ")}. ${state.plan.purchase ? "Lav dem ikke. Vil I bytte, så tryk Nulstil uge." : "Byt dem, eller lav planen om. Varer med det kommer ikke i kurven."}</div>` : "") + dislikedNote();
}

/** Dishes with something they would rather avoid: said clearly, but theirs to decide. */
function avoidedNote() {
  const found = state.list?.plan_id === state.plan?.id ? state.list?.avoided || [] : [];
  return found.length ? `<div class="note"><b>Har noget, I helst undgår:</b>
    ${found.map((c) => `${esc(c.name)} (${esc(listed(c.allergens))})`).join(", ")}. Det er helt op til jer, om I vil bytte.</div>` : "";
}

const isExcluded = (id) => retList("excluded_recipes").includes(id);

async function renderRecipes() {
  if (!state.recipes) {
    $("#main").innerHTML = `<div class="center muted">Henter opskrifter…</div>`;
    try { await loadRecipes(); } catch (err) {
      if (state.tab === "retter") $("#main").innerHTML = `<div class="center"><p>${esc(err.message)}</p><button class="btn primary" data-action="ret-retry">Prøv igen</button></div>`;
      return;
    }
    if (state.tab !== "retter") return;
  }
  const allergens = Object.keys(ALLERGEN_ICONS).filter((a) => a !== "gluten");
  $("#main").innerHTML = `
    <div id="ret-top">${chosenCard()}</div>
    <input type="search" id="ret-q" aria-label="Søg i opskrifter" placeholder="Søg: ret, land, område eller ingrediens" maxlength="60" value="${esc(recipeTab.q)}">
    <div class="filters" style="margin-top:8px">${Object.entries(RET_FILTERS).map(([k, t]) =>
      `<button data-action="ret-filter" data-kind="${k}" class="${recipeTab.filter === k ? "on" : ""}" aria-pressed="${recipeTab.filter === k}">${t}</button>`).join("")}</div>
    <label class="ret-without"><span>Skjul retter med</span><select id="ret-without">
      <option value="">ingen valgt</option>${allergens.map((a) => `<option value="${a}" ${recipeTab.without === a ? "selected" : ""}>${ALLERGEN_ICONS[a]} ${a}</option>`).join("")}</select></label>
    <div id="ret-list">${retListHtml()}</div>
    <p class="muted small center" style="padding:6px 0 0">De mest kendte retter står øverst i hvert land, efter vores egen vurdering.
      Allergener er en hjælp ud fra ingredienserne. Etiketten på varen gælder.</p>`;
  $("#ret-q").addEventListener("input", (e) => { recipeTab.q = e.target.value; drawRecipes(); });
  $("#ret-without").addEventListener("change", (e) => { recipeTab.without = e.target.value; drawRecipes(); });
}

function drawRecipes() {
  if ($("#ret-list")) $("#ret-list").innerHTML = retListHtml();
}

function chosenCard() {
  const dinners = state.recipes.filter((r) => r.kind === "aftensmad" && r.gluten !== "only_view" && !clash(r).length && isChosen(r.id) && !isExcluded(r.id)).length;
  return dinners ? `<div class="card"><b>❤️ ${dinners} ${dinners === 1 ? "ret" : "retter"} tilvalgt til aftensmad</b>
      <p class="muted small" style="margin:4px 0 10px">De kommer først i en ny madplan, også uden tilbud. Fisk, kødfri dage og højst så meget rødt kød gælder stadig.</p>
      <button class="btn primary" data-action="new-plan" ${state.offline ? "disabled" : ""}>Lav ny madplan</button></div>`
    : "";
}

function retMatches() {
  const words = recipeTab.q.toLowerCase().split(/\s+/).filter(Boolean);
  const f = recipeTab.filter;
  return state.recipes.filter((r) => {
    if (f === "valgt" && !isChosen(r.id)) return false;
    if (f === "fravalgt" && !isExcluded(r.id)) return false;
    if (f === "plan" && (r.gluten === "only_view" || clash(r).length)) return false;
    if (f === "dessert" && r.kind !== "dessert") return false;
    if (recipeTab.without && [...r.allergens.has, ...r.allergens.often].includes(recipeTab.without)) return false;
    return words.every((w) => hasWord(cardText(r), w));
  });
}

const retNarrow = () => !!recipeTab.q.trim() || ["valgt", "fravalgt"].includes(recipeTab.filter);
const dishCount = (n) => `${n} ${n === 1 ? "ret" : "retter"}`;
const heartCount = (ids) => { const n = ids.filter(isChosen).length; return n ? ` · ❤️ ${n}` : ""; };

/** One country. ``n`` is its place in state.countries. ``shown``: its dishes when it is open. */
function landHtml(n, dishes, open, shown, narrow) {
  const c = state.countries[n];
  return `<section class="card land">
      <button class="land-head" data-action="ret-land" data-n="${n}" aria-expanded="${open}" ${narrow ? "disabled" : ""}>
        <span class="flag" aria-hidden="true">${c.name === "Jeres egne" ? "📝" : flagIcon(c.code)}</span>
        <span><b>${esc(c.name)}</b><small>${dishCount(dishes.length)}<span data-chosen="${n}">${heartCount(dishes.map((r) => r.id))}</span></small></span>
        ${narrow ? "" : `<span class="chev" aria-hidden="true">›</span>`}</button>
      <div class="land-body">${shown.map(retRow).join("")}</div></section>`;
}

/** The countries of an area, for when it is open and nothing is searched for. */
const areaLands = (lands) => lands.map(({ n, dishes }) => {
  const open = recipeTab.open.has(state.countries[n].name);
  return landHtml(n, dishes, open, open ? dishes : [], false);
}).join("");

const areaBody = (area, lands) => `<div class="area-all" data-area-all="${esc(area)}">${areaAll(area, lands)}</div>${areaLands(lands)}`;

/** Choose or exclude a whole area: only the dishes shown, and never one they decided on before. */
function areaAll(area, lands) {
  const { can, hearts, offs, open } = areaPicks(lands);
  const undo = recipeTab.undo?.area === area ? recipeTab.undo : null;
  const button = (how, text) => `<button class="btn small" data-action="ret-all" data-area="${esc(area)}" data-how="${how}" ${state.offline ? "disabled" : ""}>${text}</button>`;
  const some = recipeTab.filter !== "alle" || recipeTab.without;
  return `${undo ? `<div class="note green" role="status"><span>${esc(undo.text)}</span><button class="btn small" data-action="ret-undo">↩️ Fortryd</button></div>` : ""}
    <div class="area-buttons">${open.length ? button("favourite_recipes", "❤️ Tilvælg alle") + button("excluded_recipes", "🚫 Fravælg alle") : ""}
      ${hearts.length + offs.length ? button("clear", "Ryd valg") : ""}</div>
    <p class="muted small">${open.length ? `Gælder ${some ? "de viste retter, " : ""}${dishCount(open.length)}, I ikke har valgt til eller fra.` : can.length ? "I har valgt til eller fra på alle retterne." : "Ingen af retterne her kan komme i madplanen."}</p>`;
}

/** The area's dishes that may be in a plan (never gluten or an allergy), by what they chose. */
function areaPicks(lands) {
  const [chosen, excluded] = [new Set(retList("favourite_recipes")), new Set(retList("excluded_recipes"))];
  const can = lands.flatMap(({ dishes }) => dishes).filter((r) => r.gluten !== "only_view" && !clash(r).length).map((r) => r.id);
  return {
    can, hearts: can.filter((id) => chosen.has(id)), offs: can.filter((id) => excluded.has(id)),
    open: can.filter((id) => !chosen.has(id) && !excluded.has(id)),
  };
}

function areaHtml(area, lands) {
  const open = recipeTab.areas.has(area);
  // The two with the most dishes say best what is in there.
  const names = [...lands].sort((a, b) => b.dishes.length - a.dishes.length).map(({ n }) => state.countries[n].name);
  const about = names.length > 3 ? `${names.slice(0, 2).join(", ")} og ${names.length - 2} andre` : listed(names);
  const ids = lands.flatMap(({ dishes }) => dishes.map((r) => r.id));
  return `<section class="area">
      <button class="card land-head area-head" data-action="ret-area" data-area="${esc(area)}" aria-expanded="${open}">
        <span class="flag" aria-hidden="true">${areaIcon(area)}</span>
        <span><b>${esc(area)}</b><small>${esc(about)}</small><small>${dishCount(ids.length)}<span data-area-chosen="${esc(area)}">${heartCount(ids)}</span></small></span>
        <span class="chev" aria-hidden="true">›</span></button>
      <div class="area-body">${open ? areaBody(area, lands) : ""}</div></section>`;
}

/** The countries that have dishes to show, in groups: [area or null, [{n, dishes}]]. */
function retGroups(fits) {
  const groups = [];
  state.countries.forEach((c, n) => {
    const dishes = c.dishes.map((id) => fits.get(id)).filter(Boolean);
    if (!dishes.length) return;
    if (!c.area || groups.at(-1)?.[0] !== c.area) groups.push([c.area, []]);
    groups.at(-1)[1].push({ n, dishes });
  });
  return groups;
}

function retListHtml() {
  const fits = new Map(retMatches().map((r) => [r.id, r]));
  const narrow = retNarrow();
  let left = SHOWN;
  const html = retGroups(fits).map(([area, lands]) => {
    if (!narrow) return area ? areaHtml(area, lands) : areaLands(lands);
    // A search or "Tilvalgt" shows the dishes at once, under the name of the area.
    return (area ? `<h3>${esc(area)}</h3>` : "") + lands.map(({ n, dishes }) => {
      const shown = dishes.slice(0, left);
      left -= shown.length;
      return landHtml(n, dishes, shown.length > 0, shown, true);
    }).join("");
  }).join("");
  if (!html) {
    const empty = { valgt: "I har ikke tilvalgt nogen retter endnu.", fravalgt: "I har ikke fravalgt nogen retter." }[recipeTab.filter];
    return `<p class="muted center">${(!recipeTab.q.trim() && !recipeTab.without && empty) || "Ingen retter passer. Prøv et andet ord, eller fjern et filter."}</p>${aiButton()}`;
  }
  return html + (narrow && fits.size > SHOWN ? `<p class="muted center">Viser de første ${SHOWN} af ${fits.size}. Skriv et ord mere for at finde den rigtige.</p>` : "");
}

function glutenMark(r) {
  if (r.gluten === "ordinary") return "";
  if (r.gluten === "only_view") return `<span class="chip red">🌾 Gluten · kun til at se</span>`;
  if (r.gluten === "swapped") return `<span class="chip yellow">🌾 Byttet til glutenfri</span>`;
  return `<span class="chip green">Uden gluten</span>`;
}
const allergenIcons = (r) => allergensOnly(r.allergens.has).filter((a) => a !== "gluten" && !clash(r).includes(a) && !unwanted(r).includes(a)).map((a) => `<span class="alg">${ALLERGEN_ICONS[a]} ${esc(a)}</span>`).join("");

function retRow(r) {
  const can = r.gluten !== "only_view" && !clash(r).length;
  const [on, off] = [isChosen(r.id), isExcluded(r.id)];
  const open = recipeTab.dish === r.id;
  return `<article class="ret ${off ? "off" : ""}" data-ret="${esc(r.id)}">
    <div class="ret-row">
      <button class="ret-name" data-action="ret-open" data-id="${esc(r.id)}" aria-expanded="${open}">
        <b>${esc(r.name)}</b>${r.about ? `<small>${esc(r.about)}</small>` : ""}
        <span class="ret-facts">${clash(r).length ? `<span class="chip red">⚠️ ${esc(listed(clash(r)))}</span>` : ""}${unwantedChip(r)}${glutenMark(r)}<span class="alg">⏱️ ${timeText(r)}</span>${r.options > 1 ? `<span class="alg">📖 ${Number(r.options)} opskrifter</span>` : ""}${allergenIcons(r)}</span></button>
      ${can ? `<button class="ret-pick" data-action="ret-choose" data-id="${esc(r.id)}" aria-pressed="${on}" aria-label="Tilvælg ${esc(r.name)}">${on ? "❤️" : "🤍"}</button>
      <button class="ret-pick" data-action="ret-exclude" data-id="${esc(r.id)}" aria-pressed="${off}" aria-label="Fravælg ${esc(r.name)}">🚫</button>` : ""}
    </div>
    <div class="ret-body" ${open ? "" : "hidden"}>${open ? retBody(r) : ""}</div></article>`;
}

function retBody(r) {
  const full = state.fullRecipes[r.id];
  if (!full) return `<p class="muted">Henter opskriften…</p>`;
  const can = r.gluten !== "only_view" && !clash(r).length;
  const [has, often] = [allergensOnly(r.allergens.has), allergensOnly(r.allergens.often)];
  const names = (list) => list.map((a) => `${ALLERGEN_ICONS[a]} ${esc(a)}`).join(", ");
  const plan = can && state.plan && !state.offline && !weekOver(state.plan);
  return `
    ${clash(r).length ? `<div class="note red">⚠️ Retten har ${esc(listed(clash(r)))}, som I undgår. Den kan ikke komme i madplanen.</div>` : ""}
    ${unwanted(r).length && !clash(r).length ? `<div class="note">Retten har ${esc(listed(unwanted(r)))}, som I helst undgår. Den kommer med, hvis I tilvælger den, eller hvis der er for få andre.</div>` : ""}
    ${r.gluten !== "only_view" ? "" : `<div class="note red">🌾 Retten har gluten, og vi kender ikke et godt glutenfrit bytte. Den kan ikke komme i madplanen, på indkøbslisten eller i kurven.</div>`}
    ${r.gluten === "swapped" ? `<div class="note">🌾 Retten laves normalt med gluten. Opskriften her er byttet til glutenfri varer.</div>` : ""}
    <p class="small" style="margin:4px 0"><b>Allergener:</b> ${has.length ? names(has) : "ingen af de 14 ud fra ingredienserne"}.
      ${often.length ? `<br><b>Tit i den slags varer:</b> ${names(often)}. Læs etiketten.` : ""}</p>
    ${recipeHtml(full, full.servings, { bought: false })}
    ${can && r.kind !== "aftensmad" ? `<p class="muted small">${KIND_NAMES[r.kind]} kommer ikke af sig selv i en madplan. Læg retten i planen herunder.</p>` : ""}
    ${plan ? `<button class="btn" data-action="ret-plan" data-id="${esc(r.id)}">📅 Læg i den nuværende madplan</button>` : ""}`;
}

/** Where the recipe is from, and the others for the same dish. Links only go to https pages. */
function optionsHtml(recipe) {
  const { options = [], source } = recipe;
  const origin = recipe.origin ? `<p class="small muted">ℹ️ ${esc(recipe.origin)}</p>` : "";
  const link = source?.url?.startsWith("https://") ? `<a href="${esc(source.url)}" target="_blank" rel="noopener noreferrer">${esc(source.name)} ↗</a>` : "";
  if (options.length < 2) return origin + (link ? `<p class="small muted">Efter ${link}</p>` : "");
  const count = {};
  const label = (o) => { count[o.name] = (count[o.name] || 0) + 1; return count[o.name] > 1 ? `${o.name}, nr. ${count[o.name]}` : o.name; };
  const locked = state.offline;
  return `${origin}<div class="options">
    <div class="options-now"><span>${link ? `Efter ${link}` : recipe.easy ? "Nem udgave" : "Appens egen opskrift"}</span>
      <button class="btn small" data-action="ret-options" aria-expanded="false">🔄 Skift opskrift (${options.length})</button></div>
    ${source?.changes ? `<p class="small muted">🌾 ${esc(source.changes)}</p>` : ""}
    <div class="options-list" role="group" aria-label="Vælg opskrift" hidden>${options.map((o) => {
      const stop = o.allergens.length > 0;
      const facts = [timeText(o), stop ? `⚠️ har ${listed(o.allergens)}` : o.avoided.length ? `har ${listed(o.avoided)}` : ""].filter(Boolean).join(" · ");
      return `<button data-action="ret-option" data-id="${esc(recipe.id)}" data-key="${esc(o.key)}" aria-pressed="${o.chosen}" ${stop || locked ? "disabled" : ""}>
        <span><b>${esc(label(o))}</b><small>${esc(facts)}</small></span><span aria-hidden="true">${o.chosen ? "✓" : ""}</span></button>`;
    }).join("")}
    <p class="small muted">Valget huskes for hele husstanden. Fremgangsmåden er skrevet af os ud fra kildens ingredienser og mængder.</p></div></div>`;
}

/** Another recipe for the dish, from the plan, a sheet or the recipes tab. */
async function chooseOption(el) {
  const { id, key } = el.dataset;
  if (el.getAttribute("aria-pressed") === "true") return;
  const inSheet = !!el.closest("#sheet");
  const day = state.plan ? state.plan.dinners.findIndex((d) => d.recipe_id === id && !d.leftover && !isGone(d)) : -1;
  const extra = (state.plan?.extras || []).find((e) => e.recipe_id === id);
  const finding = inSheet && !!$("#dish-body");
  const planned = day >= 0 || !!extra;
  await saveProfile(); // what waits to be saved goes first
  const answer = await busy("Skifter opskrift…", () => api(`/recipes/${encodeURIComponent(id)}/choice`, {
    method: "PUT", body: { key, plan_id: planned ? state.plan.id : null },
  }));
  state.profile.recipe_choices = answer.recipe_choices;
  state.savedProfile.recipe_choices = clone(answer.recipe_choices);
  delete state.fullRecipes[id];
  if (state.recipes) {
    const full = state.fullRecipes; // the lists show minutes and allergens of the chosen one
    state.recipes = state.taste = null;
    try { await loadRecipes(); state.fullRecipes = full; } catch { /* fetched again when the tab opens */ }
  }
  if (answer.plan) await planChanged(answer.plan);
  toast(answer.plan ? "Opskriften er skiftet, også på indkøbslisten" : planned ? "Skiftet til næste gang. Planen her er købt ind eller slut." : "Opskriften er skiftet");
  if (state.tab === "retter") await renderRecipes(); else if (answer.plan) render();
  if (finding) return dishSheet(id);
  if (inSheet && day >= 0) return openDinner(day);
  if (inSheet && extra) return openExtra(extra.id);
  if (recipeTab.dish === id && state.tab === "retter") { await loadRecipe(id); redrawRow(id); }
}

function toggleOptions(el) {
  const list = el.closest(".options").querySelector(".options-list");
  list.hidden = !list.hidden;
  el.setAttribute("aria-expanded", String(!list.hidden));
}

/** Settings: where new dishes get their recipe from. */
async function sourcePicker() {
  const box = $("#source-pick");
  if (!box) return;
  let list;
  try { list = await api("/recipes/sources"); } catch {
    if ($("#source-pick")) $("#source-pick").innerHTML = `<p class="muted small" style="margin:0">Kilderne kan ikke hentes lige nu.</p>`;
    return;
  }
  if (!$("#source-pick")) return;
  const now = state.profile.recipe_source;
  $("#source-pick").innerHTML = `${choices("recipe-source", "Foretrukken opskrift", list.filter((s) => s.key !== "madplan" || state.profile.rules.own_recipes).map((s) => [s.key, s.name]), now, { attrs: state.offline ? "disabled" : "" })}
    <p class="muted small" style="margin:6px 0 0">Bruges, når en ret har flere opskrifter. Passer den ikke til jeres allergier, tager appen den næste. Under hver ret kan I vælge en anden.</p>`;
  $("#source-pick .choices").addEventListener("change", async (e) => {
    state.profile.recipe_source = e.target.value;
    await saveProfile();
    forgetRecipes();
  });
}

const retCard = (id) => state.recipes.find((r) => r.id === id);
function redrawRow(id) {
  const el = document.querySelector(`[data-ret="${CSS.escape(id)}"]`);
  if (el) el.outerHTML = retRow(retCard(id));
}

async function openRet(id) {
  const before = recipeTab.dish;
  recipeTab.dish = before === id ? null : id;
  if (before && before !== id) redrawRow(before);
  redrawRow(id);
  if (recipeTab.dish !== id) return;
  document.querySelector(`[data-ret="${CSS.escape(id)}"]`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  if (state.fullRecipes[id]) return;
  try { await loadRecipe(id); } catch (err) {
    if (recipeTab.dish === id) recipeTab.dish = null;
    redrawRow(id);
    throw err;
  }
  if (recipeTab.dish === id) redrawRow(id);
}

/** Choose or exclude. A dish is never both. */
function pickRet(id, key) {
  if (!state.profile || state.offline) return toast("Der er ingen forbindelse lige nu.", true);
  const other = key === "favourite_recipes" ? "excluded_recipes" : "favourite_recipes";
  const on = !retList(key).includes(id);
  state.profile[key] = retList(key).filter((x) => x !== id).concat(on ? [id] : []);
  if (on) state.profile[other] = retList(other).filter((x) => x !== id);
  saveSoon();
  if (recipeTab.undo?.ids.has(id)) recipeTab.undo.ids.delete(id); // decided by hand now
  redrawRow(id);
  $("#ret-top").innerHTML = chosenCard();
  const fits = new Map(retMatches().map((r) => [r.id, r]));
  for (const [area, lands] of retGroups(fits)) {
    const ids = lands.flatMap(({ dishes }) => dishes.map((r) => r.id));
    if (!ids.includes(id)) continue;
    const all = area && document.querySelector(`[data-area-chosen="${CSS.escape(area)}"]`);
    if (all) all.textContent = heartCount(ids);
    const picks = area && document.querySelector(`[data-area-all="${CSS.escape(area)}"]`);
    if (picks) picks.innerHTML = areaAll(area, lands);
    const land = lands.find(({ dishes }) => dishes.some((r) => r.id === id));
    const el = document.querySelector(`[data-chosen="${land.n}"]`);
    if (el) el.textContent = heartCount(land.dishes.map((r) => r.id));
  }
}

/** The whole area at once. ``how``: the list to add to, or "clear". */
function pickArea(area, how) {
  if (!state.profile || state.offline) return toast("Der er ingen forbindelse lige nu.", true);
  const group = retGroups(new Map(retMatches().map((r) => [r.id, r]))).find(([a]) => a === area);
  if (!group) return;
  const { hearts, offs, open } = areaPicks(group[1]);
  if (how === "clear") {
    const gone = new Set([...hearts, ...offs]);
    for (const key of ["favourite_recipes", "excluded_recipes"]) state.profile[key] = retList(key).filter((id) => !gone.has(id));
    recipeTab.undo = { area, how, ids: gone, hearts, offs, text: `Valgene er fjernet fra ${dishCount(gone.size)}.` };
  } else {
    const kept = how === "favourite_recipes" ? offs.length : hearts.length;
    const [did, other] = how === "favourite_recipes" ? ["tilvalgt", "fravalgt"] : ["fravalgt", "tilvalgt"];
    state.profile[how] = [...retList(how), ...open];
    recipeTab.undo = { area, how, ids: new Set(open), text: `${dishCount(open.length)} er ${did}.${kept ? ` ${dishCount(kept)}, der allerede var ${other}, er ikke ændret.` : ""}` };
  }
  afterMany();
}

/** Back to before the last area choice. Dishes they have changed by hand since are left alone. */
function undoArea() {
  const { how, ids, hearts, offs } = recipeTab.undo || {};
  if (!how || !state.profile || state.offline) return;
  if (how === "clear") {
    const back = (list) => list.filter((id) => ids.has(id) && !isChosen(id) && !isExcluded(id));
    const [on, off] = [back(hearts), back(offs)];
    state.profile.favourite_recipes = [...retList("favourite_recipes"), ...on];
    state.profile.excluded_recipes = [...retList("excluded_recipes"), ...off];
  } else state.profile[how] = retList(how).filter((id) => !ids.has(id));
  recipeTab.undo = null;
  afterMany();
}

function afterMany() {
  saveSoon();
  $("#ret-top").innerHTML = chosenCard();
  drawRecipes();
}

const toggle = (set, key) => (set.delete(key) ? false : !!set.add(key));

function toggleLand(head) {
  const c = state.countries[Number(head.dataset.n)];
  const open = toggle(recipeTab.open, c.name);
  const fits = new Map(retMatches().map((r) => [r.id, r]));
  head.setAttribute("aria-expanded", String(open));
  head.nextElementSibling.innerHTML = open ? c.dishes.map((id) => fits.get(id)).filter(Boolean).map(retRow).join("") : "";
}

function toggleArea(head) {
  const { area } = head.dataset;
  const open = toggle(recipeTab.areas, area);
  const group = retGroups(new Map(retMatches().map((r) => [r.id, r]))).find(([a]) => a === area);
  head.setAttribute("aria-expanded", String(open));
  head.nextElementSibling.innerHTML = open && group ? areaBody(area, group[1]) : "";
}

/** Clicks whose action starts with "ret-". */
async function recipeAction(el) {
  const { id } = el.dataset;
  switch (el.dataset.action) {
    case "ret-retry": await renderRecipes(); return;
    case "ret-filter": recipeTab.filter = el.dataset.kind; await renderRecipes(); return;
    case "ret-land": toggleLand(el); return;
    case "ret-area": toggleArea(el); return;
    case "ret-all": pickArea(el.dataset.area, el.dataset.how); return;
    case "ret-undo": undoArea(); return;
    case "ret-open": await openRet(id); return;
    case "ret-options": toggleOptions(el); return;
    case "ret-option": await chooseOption(el); return;
    case "ret-choose": pickRet(id, "favourite_recipes"); return;
    case "ret-exclude": pickRet(id, "excluded_recipes"); return;
    case "ret-plan": newFind(); await dishSheet(id); return;
  }
}

// Calories and nutrients. Unknown is said to be unknown, never shown as nothing. ------------------

const NUTRIENTS = [["fat", "Fedt"], ["sat", "heraf mættet"], ["carbs", "Kulhydrat"], ["sugar", "heraf sukker"],
  ["fibre", "Kostfibre"], ["protein", "Protein"], ["salt", "Salt"]];

function kcalText(n) {
  if (!n || n.kcal === null) return "kcal ukendt";
  return `${n.complete ? "ca." : "mindst"} ${n.kcal.toLocaleString("da-DK")} kcal`;
}

function nutritionHtml(n) {
  if (!n) return "";
  const grams = (v) => (v === null || v === undefined ? "ukendt" : `${v.toLocaleString("da-DK")} g`);
  return `<details class="card nutrition"><summary><span>🔥 ${kcalText(n)} pr. person</span></summary>
    <table><thead><tr><th></th><th>Pr. person</th><th>Pr. 100 g råvarer</th></tr></thead><tbody>
    ${NUTRIENTS.map(([key, name]) => `<tr><th scope="row">${name}</th><td>${grams(n.nutrients[key]?.person)}</td><td>${grams(n.nutrients[key]?.per_100g)}</td></tr>`).join("")}
    </tbody></table>
    ${n.unknown.length ? `<p class="small">Tal mangler for ${esc(listed(n.unknown))}.</p>` : ""}
    <p class="muted small">Beregnet ud fra butikkernes varer og Livsmedelsverkets tal for råvarer. Salt efter smag er ikke med.</p></details>`;
}

/** The calories of one ingredient, per person. Spices that do not count are left empty. */
function ingredientKcal(n, name) {
  if (!n || !(name in n.ingredients)) return "";
  const kcal = n.ingredients[name];
  return `<small class="kcal">${kcal === null ? "kcal ukendt" : `${kcal} kcal`}</small>`;
}

const kcalKnown = new Map(); // "plan:dish:recipe chosen" -> the dish's numbers
const kcalKey = (id) => `${state.plan?.id}:${id}:${state.plan?.variants?.[id] || ""}`;
const kcalSlot = (id) => `<span class="kcal" data-kcal="${esc(id)}">${kcalKnown.has(kcalKey(id)) ? `${kcalText(kcalKnown.get(kcalKey(id)))} pr. person` : ""}</span>`;

/** Put the calories on the dishes of the week, when they are fetched. */
async function fillKcal(plan) {
  const ids = [...new Set(plan.dinners.map((d) => d.recipe_id))].filter((id) => !kcalKnown.has(kcalKey(id)));
  if (!ids.length || state.offline) return;
  try {
    const found = await api(`/nutrition?plan_id=${encodeURIComponent(plan.id)}&ids=${encodeURIComponent(ids.join(","))}`);
    for (const id of ids) if (found[id]) kcalKnown.set(kcalKey(id), found[id]);
  } catch { return; } // the plan is shown without them
  for (const el of document.querySelectorAll("[data-kcal]")) {
    const n = kcalKnown.get(kcalKey(el.dataset.kcal));
    if (n) el.textContent = `${kcalText(n)} pr. person`;
  }
}
