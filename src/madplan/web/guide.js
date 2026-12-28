// The guide a new household goes through the first time, and the short one for a partner who joins.
// Loaded before app.js, whose helpers (state, api, esc, settingsPart ...) are used here only after
// both are loaded. The answers are ordinary settings, saved after each step, so the guide can be
// left and taken up again, also on another phone, and everything can be changed later.
"use strict";

const guide = {
  kind: null, // "household", "own" (a partner tells about themselves), or null: it is not open
  step: 0,
  person: null, // own: which member they are
  added: false, // own: they were not on the list, so the guide added them
  fixed: {}, // own: the household's words, which they can see but not remove here
};

const GUIDE_STEPS = {
  household: [
    { title: "Hvem spiser med?", text: "Så passer portionerne. Alt kan ændres senere.", must: true,
      html: () => settingsPart.people({ food: false }) },
    { title: "Allergier", text: "Tryk på det, maden skal undgå. Det gælder alle, fordi køkken og gryder deles. Cøliaki ligger under gluten.", must: true,
      html: () => `${settingsPart.people({ about: false })}<div id="allergy-box">${allergyNote()}</div>${settingsPart.glutenFree()}` },
    { title: "Hvad kan I lide?", text: "Skriv gerne flere med komma imellem.",
      html: () => `${settingsPart.taste()}${chipEditor("wishes", "Ønsker 💡", "fx tacos fredag eller noget med laks", { note: "Kommer mindst hver 14. dag" })}` },
    { title: "Noget, I aldrig vil købe?", text: "Til smag, ikke til allergi.",
      html: () => settingsPart.neverBuy() },
    { title: "Jeres uge", text: "Fisk, kød og grønt følger kostrådene, til I ændrer det.",
      html: () => settingsPart.week() },
    { title: "Hvis opskrifter?", text: "Vælg, hvis I helst vil lave mad efter.",
      html: () => settingsPart.recipeSource() },
    { title: "Hvor handler I?", text: "Login er kun til at fylde kurven og kan vente. Hos REMA 1000 lægger I selv varerne i kurven.",
      html: () => settingsPart.stores() },
    { title: "Basisvarer og favoritter", text: "Salt, olie og krydderier købes kun, når I trykker + ved dem. Tryk ♡ ved en vare, I vil have hver gang. Vil I undgå impulskøb, så slå \"Sødt og salt\" fra.",
      html: () => favouritesHtml(true) },
    { title: "I er klar 🎉", done: true, html: guideSummary },
  ],
  own: [
    { title: "Hvem er du?", text: "Vælg dig selv, så spørger vi kun om dig.", must: true, choose: true,
      html: () => `<div class="who">${state.profile.members.map((m, i) => `<button class="btn" data-action="guide-me" data-i="${i}">👤 ${esc(m.name)}</button>`).join("")}
        <button class="btn" data-action="guide-me" data-i="new">＋ Jeg er ikke på listen</button></div>
        <div class="spacer"></div><button class="btn ghost" data-action="guide-skip">Det er bare min egen ekstra telefon</button>` },
    { title: "Om dig", text: "Tryk på det, du ikke tåler. De andres svar bliver ikke ændret.", must: true,
      html: () => `<div class="card">${memberCard(state.profile.members[guide.person], guide.person, { remove: false })}</div>
        <div id="allergy-box">${allergyNote()}</div>` },
    { title: "Din smag", text: "Det, de andre har skrevet, bliver stående.",
      html: () => `${chipEditor(`members.${guide.person}.dislikes`, "Det kan jeg ikke lide 🙅", "fx rosenkål, lever", { bad: true, note: "Retter med det kommer ikke i madplanen." })}
        ${chipEditor("likes", "Det kan vi lide 😋", "fx laks, mexicansk", { fixed: guide.fixed.likes })}<div id="taste-hits"></div>
        ${chipEditor("never_buy", "Undgå: købes aldrig 🌿", "fx koriander", { bad: true, options: "never-known", fixed: guide.fixed.never_buy,
          note: "Retten kan stadig komme, men laves uden." })}
        <datalist id="never-known"></datalist><div id="never-hits"></div>` },
    { title: "Du er med 🎉", done: true, html: () => `<div class="card"><p style="margin:0">I er fælles om madplan og kurv. Det, én retter, ser de andre med det samme. Dine svar kan ændres under <b>Indstillinger</b>.</p></div>` },
  ],
};

const guideSteps = () => GUIDE_STEPS[guide.kind];
const guideUnfinished = () => Number.isInteger(state.profile?.guide_step);

/** Called when the app opens. True: the guide took over the screen. */
function guideAtStart() {
  if (state.offline || !state.profile) return false;
  if (state.me?.guide === "own") return openGuide("own");
  if (guideUnfinished() && !state.me?.guide) return openGuide("household", state.profile.guide_step);
  return false;
}

/** For the partner of someone who has not finished: offered, never forced. */
function guideCard() {
  return guideUnfinished() && !state.offline ? `<div class="card"><b>🧭 Opstartsguiden er ikke færdig</b>
    <p class="muted small" style="margin:4px 0 10px">Et par spørgsmål om ugen og indkøbet, så planen passer til jer.</p>
    <button class="btn primary" data-action="guide-open">Fortsæt</button></div>` : "";
}

function openGuide(kind, step = guideUnfinished() ? state.profile.guide_step : 0) {
  const p = state.profile;
  Object.assign(guide, { kind, step: kind === "own" ? 0 : Math.min(step, GUIDE_STEPS.household.length - 2), person: null, added: false,
    fixed: { likes: [...p.likes], never_buy: [...p.never_buy] } });
  state.tab = "guide";
  closeSheet();
  window.scrollTo(0, 0);
  renderGuide();
  return true;
}

function renderGuide() {
  const steps = guideSteps();
  const s = steps[guide.step];
  $("#tabs").hidden = true;
  $("#cta").hidden = true;
  $("#title").textContent = "Kom godt i gang";
  // Only when nothing is missing: a new household must say who has an allergy first.
  $("#top-action").innerHTML = guideCanClose() && !s.done
    ? `<button class="icon-btn" data-action="guide-close">Luk</button>` : "";
  $("#main").innerHTML = `
    <div class="guide-bar" role="img" aria-label="Trin ${guide.step + 1} af ${steps.length}">${steps.map((_, i) => `<i class="${i <= guide.step ? "on" : ""}"></i>`).join("")}</div>
    <h2>${esc(s.title)}</h2>
    ${s.text ? `<p class="sub">${esc(s.text)}</p>` : ""}
    ${s.html()}
    ${s.choose ? "" : s.done ? `<button class="btn primary" data-action="${guide.kind === "own" ? "guide-close" : state.plan ? "guide-close" : "guide-plan"}">${guide.kind === "own" || state.plan ? "Se madplanen" : "Lav den første madplan"}</button>
        ${guide.kind === "own" || state.plan ? "" : `<div class="spacer"></div><button class="btn ghost" data-action="guide-close">Se appen først</button>`}`
      : `<div class="guide-nav">${guide.step ? `<button class="btn back" data-action="guide-back">Tilbage</button>` : ""}
        <button class="btn primary" data-action="guide-next" id="guide-next"></button></div>
        ${s.must || guideCanClose() ? "" : `<button class="btn ghost" data-action="guide-skip">Spring resten over</button>`}`}`;
  guideLabel();
  bindSettingsInputs();
  if ($("[data-login-row]")) renderStoreLogins();
  showNeverHits();
  showTasteHits();
  syncBack();
}

const guideCanClose = () => guide.kind === "household" && !guideUnfinished();

/** Steps for the phone's back button (back.js): the step before, and never past what must be answered. */
const guideDepth = () => (guideSteps()[guide.step].done ? 1 : guide.step + (guideCanClose() ? 1 : 0));

function guidePhoneBack() {
  if (!$("#busy").hidden) return; // it is saving, and goes on by itself
  if (guideSteps()[guide.step].done || !guide.step && guideCanClose()) return guideClose();
  if (guide.step) guideBack();
}

/** Going on without an allergy is an answer, so the button says it. */
function guideLabel() {
  const el = $("#guide-next");
  if (!el) return;
  const none = !state.profile.members.some((m) => m.celiac || m.diet || m.allergies?.length || m.avoids?.length);
  el.textContent = guide.kind === "household" && guide.step === 1 && none ? "Ingen har allergier. Videre" : "Videre";
}

/** Take what is typed but not added, and save. False: it is not saved, so stay here. */
async function guideSave(step) {
  const typed = [...document.querySelectorAll("#main [data-chip-add]")].filter(takeChips).map((f) => f.dataset.chipAdd);
  if (guide.kind === "household" && guideUnfinished()) state.profile.guide_step = step;
  const ok = await saveProfile();
  if (ok && typed.includes("never_buy")) forgetFood();
  return ok;
}

function guideTo(step) {
  guide.step = step;
  document.activeElement?.blur();
  window.scrollTo(0, 0);
  renderGuide();
}

async function guideNext() {
  const named = guide.kind === "own" ? [state.profile.members[guide.person]] : state.profile.members;
  if (named.some((m) => !m.name.trim())) return toast("Skriv et navn", true);
  const next = guide.step + 1;
  const last = !!guideSteps()[next].done;
  if (!(await guideSave(last ? null : next))) return;
  if (last && guide.kind === "own") await ownGuideDone();
  guideTo(next);
}

function guideBack() {
  if (guide.kind === "own" && guide.step === 1 && guide.added) { // they chose wrong: not one more to cook for
    state.profile.members.splice(guide.person, 1);
    guide.added = false;
    saveProfile();
  }
  guideTo(guide.step - 1);
}

async function ownGuideDone() {
  await busy("Gemmer…", () => api("/me/guide-done", { method: "POST" }));
  state.me.guide = "done";
}

async function guideSkip() {
  if (!(await guideSave(null))) return;
  if (guide.kind === "own") { await ownGuideDone(); return show("uge"); }
  guideTo(guideSteps().length - 1);
}

async function guideClose() {
  if (!guideSteps()[guide.step].done && !(await guideSave(null))) return;
  show("uge");
}

/** Own guide: they are this person, or a new one. */
function guideMe(i) {
  const { members } = state.profile;
  const name = (state.myName || "").replace(/ \([^)]*\)$/, "");
  if (i === "new") {
    members.push({ name, age_group: "voksen", age_checked: null, celiac: false, allergies: [], avoids: [], madpakke: false, dislikes: [] });
    guide.person = members.length - 1;
    guide.added = true;
  } else {
    guide.person = Number(i);
    if (name && /^(Voksen|Person) \d+$/.test(members[guide.person].name)) members[guide.person].name = name;
  }
  guideTo(1);
}

const guideHealth = () => [state.profile.members.some((m) => m.celiac) ? "Cøliaki" : "",
  allergensOnly(allergies()).length ? `Allergi: ${listed(allergensOnly(allergies()))}` : "",
  diet() ? `Kost: ${diet()}` : "", avoids().length ? `Helst ikke ${listed(avoids())}` : ""]
  .filter(Boolean).join(". ") || "Ingen allergier valgt";

function guideSummary() {
  const p = state.profile;
  const home = p.home_store || p.stores[0];
  const others = p.stores.filter((s) => s !== home).map(storeName);
  const rows = [
    ["👪", `${listed(p.members.map((m) => m.name))}`],
    ["🌾", ordinary() ? "Madplanen bruger almindelige varer med gluten" : "Alle retter i madplanen er glutenfri"],
    ["⚠️", guideHealth()],
    p.never_buy.length ? ["🌿", `Købes aldrig: ${listed(p.never_buy)}`] : null,
    ["⏱️", p.rules.max_cook_minutes ? `Højst ${p.rules.max_cook_minutes} min på hverdage, uden ovntid` : "Ingen grænse for madlavningen på hverdage"],
    p.rules.easy || p.rules.ready_dinners ? ["🍕", [p.rules.easy && "Nem mad", p.rules.ready_dinners && `${p.rules.ready_dinners} ${p.rules.ready_dinners === 1 ? "dag" : "dage"} med færdigret`].filter(Boolean).join(" og ")] : null,
    ["🛒", `${storeName(home)}${others.length ? `. Priser også fra ${listed(others)}` : ""}`],
  ].filter(Boolean);
  return `<div class="card">${rows.map(([icon, text]) => `<div class="line" style="grid-template-columns:28px 1fr"><span aria-hidden="true">${icon}</span><span>${esc(text)}</span></div>`).join("")}</div>
    <p class="muted small">Alt er fælles i husstanden. Inviter din partner under <b>Indstillinger</b>, Login og deling.</p>`;
}
