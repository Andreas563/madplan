"use strict";
// The budget and what they have spent. Kept away from Indkøb, where the store's price is enough.

const budgetNow = () => Number(state.profile.rules.budget_per_week);
const budgetText = () => `${kr(budgetNow())} om ugen`;
const BUDGET_STEP = 50;

const budgetPicker = () => `<div class="card"><div class="stepper"><span>Madbudget om ugen</span><div class="ctl">
  <button data-action="budget" data-d="-1" aria-label="Lavere budget">−</button><b id="budget" style="min-width:76px">${kr(budgetNow())}</b>
  <button data-action="budget" data-d="1" aria-label="Højere budget">+</button></div></div></div>`;

let budgetTimer;
function changeBudget(d) {
  const rules = state.profile.rules;
  rules.budget_per_week = String(Math.max(0, (Math.round(budgetNow() / BUDGET_STEP) + d) * BUDGET_STEP));
  $("#budget").textContent = kr(budgetNow());
  $("[data-row=spend] > summary small").textContent = budgetText();
  saveSoon();
  clearTimeout(budgetTimer); // the bars follow, once they stop tapping
  budgetTimer = setTimeout(() => saveProfile().then(renderSpending).catch(() => {}), 900);
}

const monthName = (iso) => {
  const text = new Date(`${iso}-15T12:00`).toLocaleDateString("da-DK", { month: "long", year: "numeric" });
  return text.charAt(0).toUpperCase() + text.slice(1);
};

async function renderSpending() {
  if (!$("#spending")) return;
  let months;
  try { months = await api("/spending"); } catch { return; }
  const el = $("#spending");
  if (!el) return;
  if (!months.length) {
    el.innerHTML = `<p class="muted small">Her kan I følge forbruget måned for måned. Det kommer, når appen har set jeres bestilling, eller I har bekræftet et køb.</p>`;
    return;
  }
  const most = Math.max(1, ...months.flatMap((m) => [Number(m.spent), Number(m.budget)]));
  const part = (n) => `${Math.min(100, (Number(n) / most) * 100).toFixed(1)}%`;
  el.innerHTML = months.map((m) => {
    const left = Number(m.budget) - Number(m.spent);
    return `<div class="spend"><div class="sum"><b>${esc(monthName(m.month))}</b><b>${kr(m.spent)}</b></div>
      <div class="track" aria-hidden="true"><div class="fill ${left < 0 ? "over" : ""}" style="width:${part(m.spent)}"></div><div class="limit" style="left:${part(m.budget)}"></div></div>
      <div class="muted small">${left < 0 ? `⚠️ ${kr(-left)} over` : `${kr(left)} under`} budgettet på ${kr(m.budget)} for ${m.days} dage</div>
      <details class="decl"><summary>${m.shops.length} indkøb</summary>
        ${m.shops.map((s) => `<div class="line"><div>${esc(fmtDate(s.week_start))} · ${esc(storeName(s.store))}</div><div class="price">${s.estimated ? "ca. " : ""}${kr(s.total)}</div></div>`).join("")}</details></div>`;
  }).join("") + `<p class="muted small">Tæller de madplaner, I har markeret som købt, med levering. "Ca." er appens pris, når butikkens ordre ikke kan ses. Stregen viser budgettet.</p>`;
}
