// Optional AI suggestions for a free wish. Loaded before app.js, whose helpers (state, api, esc,
// openSheet ...) are used here only after both are loaded. Everything from the AI goes through
// esc(): it is text from outside.
"use strict";

const AI_EXAMPLES = ["Noget hurtigt, børnene kan lide", "Billigt og mættende", "Nyt med fisk", "Festlig dessert"];
const aiHelp = { wish: "", found: null, used: null };

const aiButton = () => (state.me?.ai && !state.offline
  ? `<button class="btn" data-action="ai" style="margin-top:8px">✨ Få forslag med AI</button>` : "");

function aiSheet() {
  openSheet(`
    <h2>✨ Få forslag med AI</h2>
    <label class="field"><span>Hvad har I lyst til?</span>
      <textarea id="ai-wish" rows="2" maxlength="300" placeholder="Fx noget hurtigt, børnene kan lide">${esc(aiHelp.wish)}</textarea></label>
    <div class="filters">${AI_EXAMPLES.map((t) => `<button data-action="ai-example">${t}</button>`).join("")}</div>
    <button class="btn primary" data-action="ai-ask">Find forslag</button>
    <p class="muted small" style="margin:8px 0 0">Kun ønsket og navnene på appens egne retter sendes til AI-tjenesten (Claude fra Anthropic). Skriv ikke navne eller helbred.
      <span id="ai-used">${aiUsed()}</span></p>
    <div id="ai-result">${aiResult()}</div>`);
  if (aiHelp.used === null) {
    api("/ai").then((a) => { aiHelp.used = a.used_percent; if ($("#ai-used")) $("#ai-used").textContent = aiUsed(); }).catch(() => {});
  }
}

const aiUsed = () => (aiHelp.used === null ? "" : `Brugt denne måned: ${aiHelp.used} % af loftet.`);

function aiResult() {
  const f = aiHelp.found;
  if (!f) return "";
  const row = (r, kind, i) => `<button class="pick" data-action="ai-open" data-kind="${kind}" data-i="${i}">
    ${dishPill(r)}<span><b>${esc(r.name)}</b><br><small>${Number(r.minutes)} min · ${kind === "new" ? "Ny opskrift fra AI" : "Fra appen"}</small>${f.avoided?.[r.name] ? ` <span class="chip yellow">Har ${esc(listed(f.avoided[r.name]))}</span>` : ""}</span></button>`;
  const left = [
    f.dropped ? `${f.dropped} forslag kom ikke gennem glutentjekket` : "",
    f.allergic ? `${f.allergic} havde noget, I undgår på grund af allergi` : "",
    f.disliked ? `${f.disliked} havde noget, I ikke kan lide` : "",
  ].filter(Boolean).join(", og ");
  return `
    ${f.known.length ? `<h3>Fra appen</h3>${f.known.map((r, i) => row(r, "known", i)).join("")}` : ""}
    ${f.new.length ? `<h3>Nye opskrifter</h3>${f.new.map((s, i) => row(s.checked.recipe, "new", i)).join("")}` : ""}
    ${f.known.length || f.new.length ? "" : `<div class="note">Ingen forslag passede. Prøv at skrive ønsket anderledes.</div>`}
    ${left ? `<p class="muted small">Sorteret fra: ${left}.</p>` : ""}`;
}

async function askAi() {
  aiHelp.wish = $("#ai-wish").value.trim();
  if (aiHelp.wish.length < 3) return toast("Skriv, hvad I har lyst til.", true);
  aiHelp.found = await busy("Finder forslag. Det tager op til et minut…", () => api("/ai/suggestions", { method: "POST", body: { wish: aiHelp.wish } }));
  aiHelp.used = aiHelp.found.used_percent;
  aiSheet();
  $("#ai-result").scrollIntoView({ behavior: "smooth", block: "start" });
}

const aiDish = (kind, i) => (kind === "new" ? aiHelp.found.new[i].checked.recipe : aiHelp.found.known[i]);

async function openAi(kind, i) {
  const r = aiDish(kind, i);
  const fresh = kind === "new";
  const data = `data-kind="${kind}" data-i="${i}"`;
  openSheet(`
    <button class="btn small" data-action="ai">‹ Tilbage</button>
    <h2 style="margin-top:10px">${esc(r.name)}</h2>
    <p class="muted" style="margin-top:0">${KIND_NAMES[r.kind]} · ${Number(r.minutes)} min · ${fresh ? "ny opskrift fra AI" : "fra appen"}</p>
    ${fresh ? `<div class="note">AI kan tage fejl, og ingen har prøvet retten. Læs den igennem, før I gemmer.</div>` : ""}
    <div class="stack">
      ${state.plan && !weekOver(state.plan) ? `<button class="btn primary" data-action="ai-use" data-how="plan" ${data}>📅 ${fresh ? "Gem, og læg" : "Læg"} i madplanen</button>` : ""}
      ${r.kind === "aftensmad" ? `<button class="btn ${state.plan && !weekOver(state.plan) ? "" : "primary"}" data-action="ai-use" data-how="wish" ${data}>💡 ${fresh ? "Gem, og ønsk" : "Ønsk"} den i næste madplan</button>` : ""}
      ${fresh ? `<button class="btn" data-action="ai-use" data-how="save" ${data}>✓ Gem kun opskriften</button>` : ""}
    </div>
    ${fresh ? `<h3>Glutentjek med appens faste regler</h3>${checkedHtml(aiHelp.found.new[i].checked)}` : ""}
    ${recipeHtml(r, r.servings, { bought: false })}
    ${fresh && state.plan ? `<div class="spacer"></div><button class="btn" data-action="ai-edit" data-i="${i}">✏️ Ret opskriften først</button>` : ""}`);
}

const aiFind = () => { if (!state.find) newFind(); };

function editAi(i) {
  aiFind();
  state.draft = { ...aiHelp.found.new[i].draft };
  ownSheet();
}

async function useAi(kind, i, how) {
  let r = aiDish(kind, i);
  if (kind === "new") {
    r = await busy("Gemmer opskriften…", () => api("/recipes/own", { method: "POST", body: aiHelp.found.new[i].draft }));
    aiHelp.found.new.splice(i, 1);
    aiHelp.found.known.unshift(r); // saved now, so it cannot be saved twice
    state.recipes = state.taste = null;
  }
  if (how === "plan") {
    aiFind();
    if (r.kind !== "aftensmad") state.find.instead = false;
    await busy("Henter opskrifter…", loadRecipes);
    return dishSheet(r.id);
  }
  if (how === "wish") {
    const wishes = state.profile.wishes;
    if (!wishes.includes(r.name)) wishes.push(r.name);
    if (!(await saveProfile("💡 Ønsket til næste madplan"))) return;
  } else toast("Opskriften er gemt");
  aiSheet();
  if (state.tab === "os") renderSettings();
}
