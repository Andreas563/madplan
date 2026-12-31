// The settings tab.
"use strict";

// Indstillinger ------------------------------------------------------------------------------

// Edits go straight into state.profile. Only what changed since state.savedProfile is sent, and
// the server puts it into the newest settings, so two phones never overwrite each other.
const clone = (v) => JSON.parse(JSON.stringify(v));
const sameJson = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const profileDirty = () => !!state.profile && !!state.savedProfile && !sameJson(state.profile, state.savedProfile);

function setProfile(fresh) {
  const food = () => [allergies(), avoids(), state.profile.never_buy];
  const before = state.profile && food();
  state.profile = fresh;
  state.savedProfile = clone(fresh);
  state.taste = null;
  if (before && !sameJson(before, food())) forgetFood(); // the other phone changed them
}

let saveTimer;
let saving = Promise.resolve(true);
function saveSoon() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveProfile, 700);
}
/** Save what changed, one save at a time. False: it could not be saved (it is tried again with
 *  the next change). */
function saveProfile(message = "Gemt ✓") {
  clearTimeout(saveTimer);
  saving = saving.then(async () => {
    if (!profileDirty()) return true;
    const after = clone(state.profile);
    try {
      const fresh = await api("/profile", { method: "PATCH", body: { before: state.savedProfile, after } });
      if (sameJson(state.profile, after)) {
        setProfile(fresh);
        if (!sameJson(fresh, after)) redrawSettings(); // the other phone changed something too
      } else state.savedProfile = after; // edited again while saving: the next save sends the rest
      if (!guide.kind) toast(message);
      return true;
    } catch (err) {
      if (err.status !== 401) toast("Kunne ikke gemme: " + err.message, true);
      return false;
    }
  });
  return saving;
}

/** Get what the other phone changed. Never touches edits that are not saved yet. */
async function refreshProfile() {
  if (!state.profile || state.offline) return;
  await saving;
  if (profileDirty()) return;
  try {
    const fresh = await api("/profile");
    if (profileDirty() || sameJson(fresh, state.profile)) return;
    setProfile(fresh);
    redrawSettings();
  } catch { /* no connection: keep what we have */ }
}
function redrawSettings() {
  if (state.tab === "retter" && state.recipes) return void (($("#ret-top").innerHTML = chosenCard()), drawRecipes());
  if (state.tab !== "os" && !guide.kind) return;
  if ($("#main").contains(document.activeElement) && document.activeElement.matches("input, select")) return; // typing
  renderSettings();
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") { if (profileDirty()) saveProfile(); } else refreshProfile();
});

/** The list a chip editor changes: "likes", or "members.1.dislikes" for one person's own. */
const chipOwner = (key) => key.split(".").slice(0, -1).reduce((o, k) => o[k], state.profile);
const chipField = (key) => key.split(".").at(-1);
const chipList = (key) => (chipOwner(key)[chipField(key)] ||= []);

/** ``fixed``: words that can be seen but not removed here. ``options``: id of a datalist. */
function chipEditor(key, label, placeholder, { bad = false, note = "", fixed = [], options = "" } = {}) {
  return `<div class="card"><b>${label}</b>${note ? `<p class="muted small" style="margin:4px 0 0">${note}</p>` : ""}
    <div class="chips ${bad ? "bad" : ""}" style="margin-top:8px">${chipList(key).map((w, i) => `<span class="tag ${fixed.includes(w) ? "fixed" : ""}">${esc(w)}
      ${fixed.includes(w) ? "" : `<button data-action="chip-del" data-key="${key}" data-i="${i}" aria-label="Fjern ${esc(w)}">✕</button>`}</span>`).join("")
      || `<span class="muted small">Ingen endnu</span>`}</div>
    <form class="addrow" data-chip-add="${key}"><input type="text" placeholder="${esc(placeholder)}" maxlength="80" enterkeyhint="done" aria-label="${esc(label)}" ${options ? `list="${options}"` : ""}>
      <button class="btn small" type="submit">Tilføj</button></form></div>`;
}

/** Put what is typed in a chip form on its list. False: nothing was typed. */
function takeChips(form) {
  const words = form.querySelector("input").value.split(",").map((w) => w.trim()).filter(Boolean);
  if (!words.length) return false;
  const key = form.dataset.chipAdd;
  chipOwner(key)[chipField(key)] = [...new Set([...chipList(key), ...words])];
  return true;
}

/** Saved. The list, the prices and the recipes were made with the old words. */
function chipsChanged(key) {
  const saved = saveProfile();
  if (key === "never_buy") { forgetFood(); saved.then(forgetFood); }
  return saved;
}

/** How many dishes each word about taste is about, so they can see that it is understood. */
async function showTasteHits() {
  if (!$("#taste-hits") || state.offline) return;
  const res = await loadTaste();
  if (!res || !$("#taste-hits")) return;
  const words = [...new Map([...res.likes, ...res.dislikes].map((w) => [w.word.toLowerCase(), w])).values()];
  const hits = words.filter((w) => w.dishes), none = words.filter((w) => !w.dishes);
  $("#taste-hits").innerHTML = (hits.length ? `<details class="card"><summary><b>Det finder jeres ord</b></summary>
      <p class="muted small" style="margin:6px 0">Ental, flertal og sammensatte ord tæller med.</p>
      ${hits.map((w) => `<p class="small" style="margin:6px 0"><b>${esc(w.word)}</b>: ${dishCount(w.dishes)}, fx ${esc(w.examples.map((n) => `"${n}"`).join(" og "))}</p>`).join("")}</details>` : "")
    + (none.length ? `<div class="note">Ingen af appens retter har ${esc(listed(none.map((w) => `"${w.word}"`)))}. Tjek stavningen. Er den rigtig, gælder ordet stadig for nye retter.</div>` : "");
}

/** What each word under "Undgå" leaves out, so a misspelled one is seen. */
async function showNeverHits() {
  if (!$("#never-hits") || state.offline) return;
  await saving;
  let res;
  try { res = await api("/profile/never-buy"); } catch { return; }
  if (!$("#never-hits")) return;
  $("#never-known").innerHTML = res.known.map((n) => `<option value="${esc(n)}">`).join("");
  const none = res.words.filter((w) => !w.hits.length);
  const more = res.words.filter((w) => w.hits.some((h) => h.toLowerCase() !== w.word.toLowerCase()));
  const serious = res.words.filter((w) => ALLERGEN_ICONS[w.word.trim().toLowerCase()]);
  $("#never-hits").innerHTML = (serious.length ? `<div class="note red">⚠️ Er det en allergi? Så vælg ${esc(listed(serious.map((w) => w.word)))} under <b>Allergier</b>. Her bliver kun selve ingrediensen udeladt. Færdige varer bliver ikke tjekket for den.</div>` : "")
    + (more.length ? `<div class="note green">${more.map((w) => `<b>${esc(w.word)}</b> udelader ${esc(listed(w.hits))}.`).join("<br>")}</div>` : "")
    + (none.length ? `<div class="note">Ingen af appens opskrifter har ${esc(listed(none.map((w) => `"${w.word}"`)))}. Tjek stavningen.</div>` : "");
}

/** One answer of a few, all in sight: one tap chooses. Use a menu (<select>) only for long lists.
 *  ``options``: [[value, text]]. ``attrs`` goes on every input, so bindSettingsInputs finds it.
 *  ``other`` names a saved value that is not on the list, so it is seen and not lost. */
function choices(name, label, options, value, { attrs = "", other = null } = {}) {
  const now = String(value ?? "");
  const all = other && !options.some(([v]) => String(v ?? "") === now) ? [...options, [value, other(value)]] : options;
  return `<fieldset class="choices"><legend>${label}</legend><div>${all.map(([v, t]) =>
    `<label><input type="radio" name="${esc(name)}" value="${esc(v ?? "")}" ${attrs} ${String(v ?? "") === now ? "checked" : ""}><span>${esc(t)}</span></label>`).join("")}</div></fieldset>`;
}

function stepper(key, label, max = 7) {
  const v = state.profile.rules[key];
  return `<div class="stepper"><span>${label}</span><div class="ctl">
    <button data-action="step" data-key="${key}" data-d="-1" aria-label="Færre">−</button><b>${v}</b>
    <button data-action="step" data-key="${key}" data-d="1" data-max="${max}" aria-label="Flere">+</button></div></div>`;
}

// The Danish advice for children under 1, and for tuna under 3. Shown where the food is made.
const BABY_FOOD = "Tag barnets mad fra, før I salter, og mos eller hak den. Ingen honning, hele nødder, tun eller andre store rovfisk.";
const babies = () => (state.profile?.members || []).filter((m) => m.age_group === "baby");
/** By name when they have written one. "Person 3" is only what the app called them. */
const isNamed = (m) => !!m.name.trim() && !/^(person|voksen|barn|baby)\s*\d*$/i.test(m.name.trim());
const babyNames = () => (babies().every(isNamed) ? listed(babies().map((m) => m.name)) : babies().length > 1 ? "børnene" : "barnet");

/** Half a year after they chose "baby", and then every third month. The app knows no birth date. */
function babyCard() {
  const m = babies().find((b) => b.age_checked && addDays(b.age_checked, 182) <= todayIso());
  if (!m || state.offline) return "";
  const i = state.profile.members.indexOf(m);
  return `<div class="note" id="baby-ask">👶 Er <b>${isNamed(m) ? esc(m.name) : "barnet"}</b> fyldt 1 år? Så skal portionen være lidt større.
    <div class="btn-row" style="margin-top:8px"><button class="btn small" data-action="baby-older" data-i="${i}">Ja, 1 år eller mere</button>
    <button class="btn small" data-action="baby-still" data-i="${i}">Ikke endnu</button></div></div>`;
}

const consented = () => state.me?.consent !== false;

/** Shown instead of the pickers to another family, until they have said yes. */
const consentCard = () => consented() ? "" : `<div class="card" id="consent"><b>🔒 Før I skriver allergier eller kost</b>
  <ul class="muted small">
    <li><b>Gemmes:</b> navne, aldersgruppe, allergier, kost, smag, madplaner, indkøb, passkeys og butikslogin (låst).</li>
    <li><b>Hvor:</b> på en privat server hos den, der driver appen. Den person kan teknisk set læse det.</li>
    <li><b>Deles:</b> butikkerne får varenumre og det, I selv lægger i kurven. Open Food Facts får kun stregkoder.</li>
    <li><b>Slet:</b> Indstillinger → Slet alt. Sikkerhedskopier forsvinder inden 30 dage.</li>
  </ul>
  <button class="btn primary" data-action="consent">Ja, gem vores allergier og kost</button>
  <p class="muted small" style="margin:8px 0 0">Uden ja kan appen ikke tage hensyn til allergier.</p></div>`;

/** One person: who they are (``about``), and what they cannot or will not eat (``food``). */
function memberCard(m, i, { about = true, food = true, remove = true } = {}) {
  return `<div class="member">
    ${about ? `<div class="row"><input type="text" value="${esc(m.name)}" data-member="${i}" data-field="name" maxlength="60" placeholder="Navn" aria-label="Navn">
      ${remove ? `<button class="btn small danger" style="flex:none" data-action="member-del" data-i="${i}" aria-label="Fjern ${esc(m.name)}">✕</button>` : ""}</div>
    ${choices(`age-${i}`, "Alder", AGE_GROUPS, m.age_group, { attrs: `data-member="${i}" data-field="age_group"` })}
    ${m.age_group === "baby" ? `<p class="muted small" style="margin:6px 0 0">Spiser med: en lille portion. ${BABY_FOOD} Vælg <b>Småbarn</b>, når barnet fylder 1 år.</p>` : ""}
    ${m.age_group !== "baby" ? `<label class="toggle"><span>Madpakke på hverdage</span><input type="checkbox" data-member="${i}" data-field="madpakke" ${m.madpakke ? "checked" : ""}></label>` : ""}`
    : `<b>${esc(m.name)}</b>`}
    ${food && consented() ? dietPicker(m, i) + allergyPicker(m, i, !!guide.kind) : ""}
  </div>`;
}

const glutenWhy = (needed) => (needed ? "Altid glutenfri, fordi én i familien ikke tåler gluten. Køkken og gryder deles."
  : ordinary() ? "Madplanen bruger almindelig pasta, brød, mel og sovs. Varerne bliver ikke tjekket for gluten."
    : "Alle retter og varer er glutenfri. Tåler alle hos jer gluten, kan I vælge almindelige varer. De er ofte billigere.");

/** After a tap on gluten, without drawing the page again: the allergies would fold together. */
function showGlutenFree() {
  if ($("#gluten-choice")) $("#gluten-choice").outerHTML = settingsPart.glutenFree();
}

/** The parts of the settings. The guide (guide.js) shows the same ones, a few at a time. */
const settingsPart = {
  people: (show) => `${show?.food === false ? "" : consentCard()}<div class="card">
      ${state.profile.members.map((m, i) => memberCard(m, i, show)).join("")}
      ${show?.about === false ? "" : `<button class="btn" data-action="member-add">+ Tilføj person</button>`}
    </div>`,

  glutenFree() {
    const needed = state.profile.members.some(hasGluten);
    const pick = (how, text, on) => `<button class="btn small" data-action="gluten-goods" data-how="${how}" aria-pressed="${on}" ${needed ? "disabled" : ""}>${text}</button>`;
    return `<div class="card" id="gluten-choice"><b>Hvilke varer skal madplanen bruge?</b>
      <div class="goods-pick" role="group" aria-label="Hvilke varer skal madplanen bruge?">${pick("free", "🌾 Glutenfri", !ordinary())}${pick("ordinary", "Almindelige", ordinary())}</div>
      <p class="muted small" style="margin:8px 0 0">${glutenWhy(needed)}</p></div>`;
  },

  taste: () => `${chipEditor("likes", "Kan lide 😋", "fx laks, tacos")}
    ${chipEditor("dislikes", "Kan ikke lide 🙅", "fx rosenkål, lever", { bad: true, note: "Retter med det kommer ikke i madplanen." })}<div id="taste-hits"></div>`,

  neverBuy: () => `${chipEditor("never_buy", "Undgå: købes aldrig 🌿", "fx koriander", { bad: true, options: "never-known",
      note: "Retten laves uden. Er det hovedingrediensen, kommer retten ikke." })}
    <datalist id="never-known"></datalist><div id="never-hits"></div>`,

  week() {
    const r = state.profile.rules;
    const timeOpts = [[null, "Ingen grænse"], [20, "20 min"], [30, "30 min"], [45, "45 min"], [60, "1 time"]];
    const time = (key, label) => choices(key, label, timeOpts, r[key], { attrs: `data-rule="${key}"`, other: (v) => `${v} min` });
    return `<div class="card">
      ${time("max_cook_minutes", "Arbejde i køkkenet på hverdage, højst (uden ovntid)")}
      ${time("weekend_max_cook_minutes", "Arbejde i køkkenet i weekenden, højst (uden ovntid)")}
      <label class="toggle"><span>Nem mad<small>${r.own_recipes ? "Mere købes færdigt eller skåret." : "Hurtige, kendte retter."}</small></span>
        <input type="checkbox" data-rule="easy" ${r.easy ? "checked" : ""}></label>
      <label class="toggle"><span>Appens egne retter<small>Må foreslås. Ellers kun opskrifter fra kendte sider.</small></span>
        <input type="checkbox" data-rule="own_recipes" ${r.own_recipes ? "checked" : ""}></label>
      <label class="toggle"><span>Aldrig suppe<small>Appen foreslår ikke supper.</small></span>
        <input type="checkbox" data-rule="no_soup" ${r.no_soup ? "checked" : ""}></label>
      ${stepper("plan_days", "📅 Dage i madplanen", 14)}
      ${stepper("ready_dinners", "🍕 Dage med færdigret")}
      ${diet() && diet() !== "pescetar" ? "" : stepper("fish_dinners", "🐟 Fiskeaftener om ugen")}
      ${diet() ? "" : `<details class="allergies" data-row="advice" ${openRows.has("advice") ? "open" : ""}><summary><span>Kostråd</span><small>🫘 ${r.vegetarian_dinners} · 🥩 højst ${r.max_red_meat_dinners}</small></summary>
        ${stepper("vegetarian_dinners", "🫘 Kødfri aftener, mindst")}
        ${stepper("max_red_meat_dinners", "🥩 Rødt kød, højst")}
      </details>`}
      <label class="toggle"><span>Kun retter med tilbud<small>Kød, fisk eller bælgfrugter skal være på tilbud.</small></span>
        <input type="checkbox" data-rule="offers_only" ${r.offers_only ? "checked" : ""}></label>
      <label class="toggle"><span>Rester til madpakken<small>Lav ekstra af aftensmaden.</small></span>
        <input type="checkbox" data-rule="leftovers_for_madpakke" ${r.leftovers_for_madpakke ? "checked" : ""}></label>
      ${choices("repeat_after_days", "Samme ret igen, tidligst efter (når den er købt)",
        [[0, "Ingen grænse"], [14, "2 uger"], [30, "1 måned"], [60, "2 måneder"]], r.repeat_after_days ?? 30,
        { attrs: `data-rule="repeat_after_days"`, other: (v) => `${v} dage` })}
    </div>`;
  },

  // Filled in by sourcePicker, because the list of sources is fetched.
  recipeSource: () => `<div class="card" id="source-pick"><p class="muted small" style="margin:0">Henter kilder…</p></div>`,

  stores() {
    const p = state.profile;
    const all = Object.keys(STORE_NAMES).filter((s) => !isGuest() || sealed() || GUEST_STORES[s]);
    return `<div class="card">
      ${choices("home_store", "Foretrukken butik", all.map((s) => [s, STORE_NAMES[s]]), p.home_store, { attrs: `data-root="home_store"` })}
      <p class="muted small">Varer og færdigretter vises herfra. Butikkerne herunder får I priser fra.</p>
      ${all.map((s) => `<label class="toggle"><span>${STORE_NAMES[s]}<small>${STORE_NOTES[s]}</small></span>
        <input type="checkbox" data-store-toggle="${s}" ${p.stores.includes(s) ? "checked" : ""}></label>
        <div data-login-row="${s}"></div>`).join("")}
    </div>`;
  },

};

/** One row under Indstillinger. What is open stays open when the page is drawn again. */
const openRows = new Set();
const settingsRow = (id, title, now, html) => `<details class="card fold" data-row="${id}" ${openRows.has(id) ? "open" : ""}>
  <summary><span>${title}<small>${esc(now)}</small></span></summary>${html}</details>`;
document.addEventListener("toggle", (e) => {
  const id = e.target.dataset?.row;
  if (id) openRows[e.target.open ? "add" : "delete"](id);
}, true);

/** What is chosen now, so nobody has to open a row to see it. */
const settingsNow = {
  family() {
    const { members } = state.profile;
    const babies = members.filter((m) => m.age_group === "baby").length;
    const people = members.length - babies;
    return [`${people} ${people === 1 ? "person" : "personer"}${babies ? ` og ${babies} baby` : ""}`, ordinary() ? "almindelige varer" : "glutenfri varer"].join(" · ");
  },
  taste() {
    const n = (key) => chipList(key).length;
    return `${n("likes")} kan lide · ${n("dislikes")} kan ikke lide · ${n("never_buy")} undgås`;
  },
  week() {
    const r = state.profile.rules;
    return [`${r.plan_days} dage`, r.max_cook_minutes && `højst ${r.max_cook_minutes} min på hverdage`, r.easy && "nem mad", r.offers_only && "kun tilbud"].filter(Boolean).join(" · ");
  },
  stores: () => state.profile.stores.map(storeName).join(", "),
  goods() {
    const p = state.profile;
    return `${favourites().length} ${favourites().length === 1 ? "favorit" : "favoritter"} · ${p.approved_products.length} godkendte`;
  },
};

function renderSettings() {
  if (guide.kind) return renderGuide();
  const p = state.profile;
  if (!p) {
    $("#main").innerHTML = `<div class="center muted">Ingen forbindelse til serveren.</div>`;
    return;
  }

  $("#main").innerHTML = `
    <button class="btn" data-action="guide-open" style="margin-top:6px" ${state.offline ? "disabled" : ""}>🧭 Gå opstartsguiden igennem</button>
    <div class="spacer"></div>
    ${settingsRow("family", "👨‍👩‍👧 Familien og gluten", settingsNow.family(), `
      ${settingsPart.people()}
      <div id="allergy-box">${allergyNote()}</div>
      ${settingsPart.glutenFree()}`)}
    ${settingsRow("taste", "😋 Smag og ønsker", settingsNow.taste(), `
      <p class="muted small" style="margin-top:0">Gælder, næste gang I laver en madplan eller bytter en ret. Den plan, I har, beholder sine retter.</p>
      ${settingsPart.taste()}
      ${settingsPart.neverBuy()}
      <button class="btn" data-action="go-recipes" style="margin-bottom:10px">📖 ❤️ ${p.favourite_recipes.length} tilvalgte og 🚫 ${p.excluded_recipes.length} fravalgte retter ›</button>
      ${chipEditor("wishes", "Ønsker 💡", "fx tacos fredag", { note: "Kommer mindst hver 14. dag" })}
      ${aiButton()}`)}
    ${settingsRow("week", "📅 Ugen og opskrifter", settingsNow.week(), `
      ${settingsPart.week()}
      <h3>Opskrifter</h3>
      ${settingsPart.recipeSource()}`)}
    ${settingsRow("spend", "📊 Budget og forbrug", budgetText(), `${budgetPicker()}<div class="card" id="spending"></div>`)}
    ${settingsRow("stores", "🛒 Butikker", settingsNow.stores(), settingsPart.stores())}
    ${settingsRow("goods", "🧺 Varer", settingsNow.goods(), `
      ${favouritesHtml()}
      <h3>Tjekkede varer</h3>
    <div class="card">
      <b>Etiketter, I har godkendt</b>
      ${p.approved_products.length ? p.approved_products.map((a, i) => `<div class="line"><div>${goodsIcon(a.name, "", "s")}${esc(calm(a.name))}
        <div class="p">${esc([a.brand, storeName(a.store)].filter(Boolean).join(" · "))} · tjekket for ${esc(listed([...(a.gluten_checked === false ? [] : ["gluten"]), ...(a.checked_for || []).filter((x) => x !== "gluten")]))}</div></div>
        <button class="btn small" data-action="approved-del" data-i="${i}">Fjern</button></div>`).join("")
        : `<p class="muted small">Ingen endnu. Varer med "tjek" godkender I under Indkøb.</p>`}
      ${p.blocked_products.length ? `<div class="spacer"></div><b>Bruges aldrig</b>
        ${p.blocked_products.map((b, i) => `<div class="line"><div>${esc(b.split(":").slice(1).join(":"))}
          <div class="p">${esc(storeName(b.split(":")[0]))}</div></div>
          <button class="btn small" data-action="blocked-del" data-i="${i}">Fjern</button></div>`).join("")}` : ""}
    </div>`)}
    ${pushSupported() || needsInstall() ? settingsRow("push", "🔔 Påmindelser", "På denne telefon", `<div class="card" id="push"></div>`) : ""}
    ${settingsRow("ha", "🏠 Home Assistant", "Vis aftensmaden derhjemme", `<div class="card" id="read-key"></div>`)}
    ${settingsRow("login", "🔑 Login og deling", state.me?.recovery === false ? "⚠️ I mangler en genoprettelseskode" : "Passkeys, partner og genoprettelseskode", `
      <div class="card" id="passkeys"><p class="muted small">Henter…</p></div>`)}
    ${adminButton()}

    ${installHint(true)}
    <button class="btn" data-action="logout">Log ud på denne telefon</button>
    <p class="muted small center">Ændringer gemmes automatisk.</p>`;

  bindSettingsInputs();
  renderPasskeys();
  renderReadKey();
  renderPush();
  renderSpending();
  renderStoreLogins();
  showNeverHits();
  showTasteHits();
}

// Store logins: typed here, checked by the store, and never saved. Only the session is.
async function loadStoreLogins() {
  if (isGuest() && !sealed()) return null;
  try { state.storeLogins = await api("/store-logins"); } catch (err) { if (err.status === 401) throw err; return null; }
  return state.storeLogins;
}
async function renderStoreLogins() {
  const logins = await loadStoreLogins().catch(() => null);
  if (!logins) return;
  for (const [store, l] of Object.entries(logins)) {
    const el = document.querySelector(`[data-login-row="${store}"]`);
    if (!el) continue;
    if (guide.kind && store === "rema1000" && !l.logged_in) continue; // the step says it, and a try is for later
    if (l.blocked && !l.logged_in) { // no login button: it would only ask for a password in vain
      el.innerHTML = `<div class="login-row"><span class="muted">Login er spærret af REMA 1000<small>De lukker kun deres egen app og
        hjemmeside ind. Priser og tilbud virker, og fra Indkøb kan I åbne hver vare hos REMA 1000.</small></span></div>`;
      continue;
    }
    el.innerHTML = `<div class="login-row"><span class="${l.logged_in ? "ok" : "muted"}">${l.logged_in
        ? `✓ Logget ind${l.email ? `<small>${esc(l.email)}</small>` : ""}` : `Ikke logget ind${store === "rema1000" ? "<small>REMA 1000 plejer at spærre for login fra andre apps. Priser virker uden.</small>" : ""}`}</span>
      <button class="btn small ${l.logged_in || store === "rema1000" ? "" : "primary"}" data-action="store-login" data-store="${esc(store)}">${l.logged_in ? "Skift login" : store === "rema1000" ? "Prøv login" : "Log ind"}</button>
      ${l.logged_in ? `<button class="btn small danger" data-action="store-logout" data-store="${esc(store)}">Log ud</button>` : ""}
      ${store === "rema1000" && l.logged_in ? `<button class="btn small" data-action="rema-pick">${l.pickup_id ? "Skift butik" : "Vælg butik"}</button>` : ""}</div>`;
  }
}

function storeLoginSheet(store) {
  const name = storeName(store);
  openSheet(`
    <h2>Log ind på ${esc(name)}</h2>
    <p class="muted" style="margin-top:0">Brug den e-mail og det kodeord, I bruger på butikkens egen side.</p>
    <form id="store-login" autocomplete="off">
      <label class="field"><span>E-mail hos ${esc(name)}</span>
        <input type="email" name="email" required autocapitalize="none" autocomplete="off" spellcheck="false"
          value="${esc(state.storeLogins?.[store]?.email || "")}"></label>
      <label class="field"><span>Kodeord hos ${esc(name)}</span>
        <input type="password" name="password" required autocomplete="off"></label>
      <div id="store-login-error"></div>
      <button class="btn primary" type="submit">Log ind</button>
    </form>
    <p class="muted small">Kodeordet bruges kun til at logge ind nu og bliver ikke gemt. Appen kan fylde kurven,
      men aldrig bestille eller betale.</p>
    ${isGuest() ? `<p class="muted small">🔒 Loginet gemmes låst med jeres passkey, så det ikke kan læses på serveren. Den, der driver
      serveren, kan dog i princippet ændre appen, så log kun ind, hvis I stoler på vedkommende.</p>` : ""}`);
  $("#store-login").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.target;
    const body = { email: form.email.value.trim(), password: form.password.value };
    if (!(await unlockStores(true))) return;
    $("#store-login-error").innerHTML = "";
    $("#busy-text").textContent = `Logger ind hos ${name}. Det kan tage et halvt minut…`;
    $("#busy").hidden = false;
    try {
      await api(`/store-logins/${store}`, { method: "POST", body, unlocked: true });
      await loadSealed();
    } catch (err) {
      form.password.value = "";
      if (err.status !== 401) $("#store-login-error").innerHTML = `<div class="note red">${esc(err.message)}</div>`;
      if (err.status === 409) renderStoreLogins(); // blocked by the store: the button goes away
      return;
    } finally {
      $("#busy").hidden = true;
    }
    closeSheet();
    const p = state.profile;
    if (!p.stores.includes(store)) { p.stores.push(store); await saveProfile(); }
    forgetOffers();
    toast(`Logget ind på ${name} ✓`);
    if (state.tab === "os" || guide.kind) renderSettings();
    if (store === "rema1000") remaPickSheet();
  });
}

function remaPickSheet() {
  openSheet(`
    <h2>Hvor vil I hente hos REMA 1000?</h2>
    <p class="muted" style="margin-top:0">Kun butikker med Køb &amp; Hent bliver vist.</p>
    <form id="rema-search" class="addrow"><input type="search" name="q" required minlength="2" placeholder="Postnummer eller by">
      <button class="btn small primary" type="submit">Søg</button></form>
    <div id="rema-list"></div>`);
  $("#rema-search").addEventListener("submit", async (e) => {
    e.preventDefault();
    const q = e.target.q.value.trim();
    try {
      const list = await busy("Finder butikker…", () => api(`/rema-stores?q=${encodeURIComponent(q)}`));
      $("#rema-list").innerHTML = list.length ? list.map((s) => `
        <button class="pick" data-action="rema-choose" data-id="${s.id}"><span class="pill">🛒</span>
          <span><b>${esc(s.name)}</b><br><small>${esc(s.place)}</small></span></button>`).join("")
        : `<p class="muted center">Ingen butikker med Køb &amp; Hent dér. Prøv et andet postnummer.</p>`;
    } catch { /* busy showed the error */ }
  });
}

async function renderReadKey(key = "") {
  if (!$("#read-key")) return;
  const { exists } = await api("/households/me/read-key");
  const el = $("#read-key"); // the page may have been drawn again while we asked
  if (!el) return;
  el.innerHTML = `<p class="muted small" style="margin:0 0 8px">En nøgle, der kun kan læse, hvad der er til aftensmad. Ingen navne eller allergier.</p>
    ${key ? `<div class="note">Kopiér nu. Nøglen vises kun denne ene gang.</div>
      <p class="small">I <b>secrets.yaml</b>:</p><pre class="code">madplan_key: "Bearer ${esc(key)}"</pre>
      <p class="small">I <b>configuration.yaml</b>:</p><pre class="code">${esc(haSetup())}</pre>` : ""}
    <button class="btn" data-action="read-key-new">${exists ? "Lav ny nøgle (den gamle stopper)" : "Lav nøgle"}</button>
    ${exists ? `<div class="spacer"></div><button class="btn small danger" data-action="read-key-del">Slet nøglen</button>` : ""}`;
}

const haSetup = () => `rest:
  - resource: ${location.origin}/read/tonight
    headers:
      Authorization: !secret madplan_key
    scan_interval: 900
    sensor:
      - name: Aftensmad
        value_template: "{{ value_json.text }}"`;

async function renderPasskeys() {
  let list = [];
  let invites = [];
  try { [list, invites] = await Promise.all([api("/auth/passkeys"), api("/auth/invites")]); } catch { return; }
  state.passkeyCount = list.length;
  const el = $("#passkeys");
  if (!el) return;
  const usingCode = !(localStorage.getItem(TOKEN_KEY) || "").startsWith("s_");
  const day = (iso) => new Date(iso).toLocaleDateString("da-DK", { day: "numeric", month: "short", year: "numeric" });
  el.innerHTML = `
    <b>Hvem er med i husstanden</b>
    <p class="muted small" style="margin:4px 0 0">Hver person logger ind med sin egen passkey på sin egen telefon og ser den samme madplan.</p>
    ${list.length ? list.map((p) => `<div class="line"><div>🔑 ${esc(p.name)}${p.id === state.me?.passkey_id ? ` <span class="chip green">denne telefon</span>` : ""}
      <div class="p">Oprettet ${esc(day(p.created))}${p.last_used ? " · brugt " + esc(day(p.last_used)) : ""}</div></div>
      <button class="btn small danger" data-action="passkey-del" data-id="${esc(p.id)}" data-name="${esc(p.name)}">Fjern</button></div>`).join("")
      : `<p class="muted small">Ingen endnu.</p>`}
    ${waitingInvites(invites)}
    <div class="stack" style="margin-top:10px">
      ${usingCode && passkeySupported() ? `<button class="btn primary" data-action="passkey-offer">🔑 Opret passkey på denne telefon</button>` : ""}
      <button class="btn" data-action="invite">👫 Del madplanen med din partner</button>
    </div>
    <div class="spacer"></div>
    <b>Genoprettelseskode</b>
    <p class="muted small" style="margin:4px 0 8px">Kommer I ind igen med, hvis I mister alle telefonerne.
      Har I mistet koden, så lav en ny.</p>
    ${state.me?.recovery === false ? `<div class="note red" id="no-recovery">I har ingen kode, der virker. Lav en ny, og gem den.</div>` : ""}
    <button class="btn small" data-action="rc-new">Lav ny genoprettelseskode</button>
    <div id="households"></div>`;
  renderHouseholds();
}

const waitingInvites = (list) => list.map((i) => `<div class="line"><div>🔗 Link, der ikke er brugt endnu
  <div class="p">Virker til ${esc(new Date(i.expires).toLocaleString("da-DK", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }))}</div></div>
  <button class="btn small danger" data-action="invite-cancel" data-id="${esc(i.id)}">Fortryd</button></div>`).join("");

function renderHouseholds() {
  const el = $("#households");
  if (!el || !isGuest()) return; // the household that owns the server cannot be deleted
  el.innerHTML = `<div class="spacer"></div><b>Slet jeres madplan</b>
    <p class="muted small" style="margin:4px 0 8px">Sletter jeres planer, indstillinger og passkeys på serveren.</p>
    <button class="btn small danger" data-action="household-del">Slet alt</button>`;
}

async function invite() {
  let key = null; // our partner's phone needs it to use our store logins
  if (isGuest() && sealed()) {
    try { key = await Vault.unlock({ create: true }); } catch (err) { if (err.status === 401) return; }
  }
  const res = await busy("Laver link…", () => api("/auth/invites", { method: "POST", body: {} }));
  // After "#", so the key never reaches the server. The link is private and works once.
  if (key) res.url += "~" + encodeURIComponent(key);
  const until = new Date(res.expires).toLocaleTimeString("da-DK", { hour: "2-digit", minute: "2-digit" });
  if (state.tab === "os") renderPasskeys();
  openSheet(`
    <h2>Del madplanen</h2>
    <p style="margin-top:0">Send linket til din partner. Din partner åbner det på sin egen telefon, opretter sin egen passkey og er derefter med i jeres husstand: samme madplan, samme tilbud og samme kurv.</p>
    ${key || !isGuest() ? `<div class="note red">Linket giver også adgang til jeres butikslogin. Send det aldrig til andre end din partner.</div>` : ""}
    ${!key && isGuest() && sealed() ? `<div class="note">Linket giver ikke adgang til jeres butikslogin, fordi det ikke blev låst op.</div>` : ""}
    <div class="note">Linket virker én gang og kun til kl. ${esc(until)}. Send det kun til den, der skal med.</div>
    <input type="text" readonly value="${esc(res.url)}" id="invite-url">
    <div class="spacer" style="height:10px"></div>
    <div class="stack">
      ${navigator.share ? `<button class="btn primary" data-action="invite-share">Del linket</button>` : ""}
      <button class="btn ${navigator.share ? "" : "primary"}" data-action="invite-copy">Kopiér linket</button>
    </div>`);
}

const lunchBeforeBaby = new Map();

function bindSettingsInputs() {
  const main = $("#main");
  main.querySelectorAll("[data-member]").forEach((el) => {
    const ev = el.type === "text" ? "input" : "change";
    el.addEventListener(ev, () => {
      const m = state.profile.members[Number(el.dataset.member)];
      const f = el.dataset.field;
      m[f] = el.type === "checkbox" ? el.checked : el.value || null;
      if (f === "name") m.name = el.value;
      if (f === "age_group") { // a baby has no packed lunch. It comes back if "baby" was a slip.
        const who = `${el.dataset.member} ${m.name}`;
        if (m.age_group === "baby") { lunchBeforeBaby.set(who, m.madpakke); m.madpakke = false; }
        else if (lunchBeforeBaby.has(who)) { m.madpakke = lunchBeforeBaby.get(who); lunchBeforeBaby.delete(who); }
      }
      if (f === "age_group") m.age_checked = m.age_group === "baby" ? todayIso() : null;
      if (f === "diet") { // checked like an allergy: nothing made for the old answer may stay
        $("#allergy-box").innerHTML = allergyNote();
        guideLabel();
        forgetFood();
        saveProfile().then(forgetFood);
        return;
      }
      saveSoon();
      if (f === "age_group") {
        renderSettings();
        main.querySelector(`[data-member="${el.dataset.member}"][data-field=age_group]:checked`)?.focus({ preventScroll: true });
      }
    });
  });
  $("#show-treats")?.addEventListener("change", (e) => {
    state.profile.hide_treats = !e.target.checked;
    saveSoon();
  });
  $("#want-organic")?.addEventListener("change", (e) => {
    state.profile.organic = e.target.checked;
    state.comparisonLoaded = false; // the prices are found again
    saveSoon();
  });
  main.querySelectorAll("[data-rule]").forEach((el) => {
    el.addEventListener(el.type === "number" ? "input" : "change", () => {
      const k = el.dataset.rule;
      if (el.type === "checkbox") state.profile.rules[k] = el.checked;
      else if (el.type === "radio") state.profile.rules[k] = el.value === "" ? null : Number(el.value);
      else state.profile.rules[k] = String(Math.max(0, Number(el.value) || 0));
      saveSoon();
    });
  });
  sourcePicker();
  main.querySelectorAll("[data-root]").forEach((el) => {
    el.addEventListener("change", () => { state.profile[el.dataset.root] = el.value;
      saveSoon();
      if (el.dataset.root !== "home_store") return;
      pickStore(el.value);
      if (state.profile.stores.includes(el.value)) return;
      state.profile.stores = Object.keys(STORE_NAMES).filter((s) => s === el.value || state.profile.stores.includes(s));
      forgetOffers(); // the one they prefer is also one they get prices from
      resetShop();
      renderSettings();
    });
  });
  main.querySelectorAll("[data-store-toggle]").forEach((el) => {
    el.addEventListener("change", () => {
      const s = el.dataset.storeToggle;
      const set = new Set(state.profile.stores);
      el.checked ? set.add(s) : set.delete(s);
      if (!set.size) { el.checked = true; toast("Vælg mindst én butik", true); return; }
      state.profile.stores = Object.keys(STORE_NAMES).filter((x) => set.has(x));
      if (!state.profile.stores.includes(state.profile.home_store)) state.profile.home_store = state.profile.stores[0];
      forgetOffers();
      resetShop();
      saveSoon();
      renderSettings();
    });
  });
  main.querySelectorAll("[data-chip-add]").forEach((form) => {
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const key = form.dataset.chipAdd;
      if (!takeChips(form)) return;
      chipsChanged(key);
      renderSettings();
      main.querySelector(`[data-chip-add="${key}"] input`)?.focus();
    });
  });
}
