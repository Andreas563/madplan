// The administrator page: households, people and open links. The server checks on every call that it
// is the administrator who asks (src/madplan/admin.py). Hiding the button here protects nothing.
"use strict";

const admin = { data: null };

const adminDay = (iso) => new Date(iso).toLocaleDateString("da-DK", { day: "numeric", month: "short", year: "numeric" });
const adminUntil = (iso) => new Date(iso).toLocaleString("da-DK", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const counted = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const adminHome = (id) => admin.data?.households.find((h) => h.id === id);

const adminButton = () => (state.me?.admin ? `<h3>Administrator</h3>
  <button class="btn" data-action="admin-open" ${state.offline ? "disabled" : ""}>🛡️ Husstande, brugere og invitationer ›</button>` : "");

async function renderAdmin() {
  if (!admin.data) $("#main").innerHTML = `<div class="center muted">Henter…</div>`;
  const data = await api("/admin/overview");
  if (state.tab !== "admin") return;
  admin.data = data;
  const others = data.households.filter((h) => !h.own);
  const people = data.households.reduce((n, h) => n + h.users.length, 0);
  $("#main").innerHTML = `
    <button class="btn small" data-action="admin-close" style="margin:6px 0 10px">‹ Indstillinger</button>
    <p class="muted small" style="margin-top:0">${counted(data.households.length, "husstand", "husstande")} og ${counted(people, "bruger", "brugere")}.
      Du ser kun navne og adgang, aldrig hvad andre har skrevet i deres madplan.</p>
    ${data.can_invite ? `<button class="btn primary" data-action="admin-new">🏠 Opret husstand, og invitér</button>`
      : `<div class="note">Serveren er ikke sat op til andre husstande.</div>`}
    ${adminNight(data.stores)}
    <h3>Åbne invitationer</h3>
    <div class="card" id="admin-invites">${data.invites.length ? data.invites.map((i) => `<div class="line"><div>🔗 ${esc(adminHome(i.household)?.name)}
        <div class="p">${i.first ? "Ny husstand" : "En person mere til husstanden"} · virker til ${esc(adminUntil(i.expires))}</div></div>
        <button class="btn small danger" data-action="admin-withdraw" data-id="${esc(i.id)}">Træk tilbage</button></div>`).join("")
      : `<p class="muted small" style="margin:0">Ingen links venter på at blive brugt.</p>`}</div>
    <h3>Husstande</h3>
    ${data.households.map(adminCard).join("")}
    ${others.length ? "" : `<p class="muted small">Der er ingen andre husstande endnu.</p>`}`;
}

const NIGHT_CHIPS = { ok: ["green", "✓ I orden"], running: ["", "Henter nu"], warn: ["yellow", "Ikke i orden"] };
const adminNumber = (n) => n.toLocaleString("da-DK");

/** Did last night's work succeed? The gluten answers build on it. */
function adminNight(stores) {
  if (!stores.length) return "";
  return `<h3>Nattens hentning</h3>
    <div class="card" id="admin-night">${stores.map((s) => {
      const [colour, word] = NIGHT_CHIPS[s.state];
      const goods = s.products_at ? `${adminNumber(s.products)} varer, hentet ${adminUntil(s.products_at)}` : "Varerne er ikke hentet endnu";
      const lists = s.missing ? `Gluten: ${adminNumber(s.missing)} madvarer mangler at blive læst`
        : `Gluten: alle madvarer er læst${s.lists_at ? `, færdig ${adminUntil(s.lists_at)}` : ""}`;
      return `<div class="line"><div>${esc(storeName(s.store))}
        <div class="p">${esc(goods)}${s.products_ok || !s.products_at ? "" : ". Seneste forsøg mislykkedes"}</div>
        ${s.products ? `<div class="p">${esc(lists)}${s.lists_ok || s.state === "running" ? "" : ". Læsningen blev ikke færdig"}</div>` : ""}
        ${s.empty ? `<div class="p">${adminNumber(s.empty)} madvarer har ingen varedeklaration hos butikken</div>` : ""}</div>
        <span class="chip ${colour}">${word}</span></div>`;
    }).join("")}
    ${stores.some((s) => s.state === "warn") ? `<p class="muted small" style="margin:10px 0 0">Appen prøver igen i nat fra kl. 1.30. Imens bruger den det, den har. Er den i tvivl om gluten, beder den jer tjekke etiketten.</p>` : ""}</div>`;
}

function adminCard(h) {
  const link = admin.data.invites.some((i) => i.household === h.id);
  return `<div class="card" data-household="${esc(h.id)}">
    <b>🏠 ${esc(h.name)}</b>${h.users.length ? "" : ` <span class="chip yellow">${link ? "venter på første login" : "ingen åben invitation"}</span>`}
    ${h.created ? `<p class="muted small" style="margin:4px 0 0">Oprettet ${esc(adminDay(h.created))}</p>` : ""}
    ${h.users.map((u) => `<div class="line"><div>👤 ${esc(u.name)}${u.you ? ` <span class="chip green">dig</span>` : ""}
      <div class="p">Med siden ${esc(adminDay(u.created))}</div></div>
      ${!h.own && h.users.length > 1 ? `<button class="btn small danger" data-action="admin-del-user" data-home="${esc(h.id)}" data-id="${esc(u.id)}">Slet</button>` : ""}</div>`).join("")}
    <div class="stepper"><span>Plads til brugere<br><small class="muted">${h.users.length > h.limit ? "Alle bliver, men ingen nye kan komme med" : `${h.users.length} af ${h.limit} er brugt`}</small></span><div class="ctl">
      <button data-action="admin-limit" data-id="${esc(h.id)}" data-to="${h.limit - 1}" aria-label="Færre pladser" ${h.limit <= 1 ? "disabled" : ""}>−</button><b>${h.limit}</b>
      <button data-action="admin-limit" data-id="${esc(h.id)}" data-to="${h.limit + 1}" aria-label="Flere pladser" ${h.limit >= 20 ? "disabled" : ""}>+</button></div></div>
    ${h.own ? `<p class="muted small" style="margin:8px 0 0">Din egen husstand kan ikke slettes her. Brugerne styrer du under Indstillinger → Login.</p>`
      : `<div class="sheet-actions" style="margin-top:10px">
        ${h.users.length || !admin.data.can_invite ? "" : `<button class="btn" data-action="admin-link" data-id="${esc(h.id)}">🔗 Nyt link</button>`}
        <button class="btn danger" data-action="admin-del-home" data-id="${esc(h.id)}">Slet husstand</button></div>`}
  </div>`;
}

function adminNewSheet() {
  openSheet(`<h2>Opret en husstand</h2>
    <p style="margin-top:0">De får deres egen madplan og kan ikke se jeres. Bagefter får du et link, som du sender til dem.</p>
    <form id="admin-form"><label class="field"><span>Husstandens navn</span>
      <input type="text" name="name" required maxlength="60" autocomplete="off" placeholder="fx Familien Hansen"></label>
      <button class="btn primary" type="submit">Opret, og lav link</button></form>
    <p class="muted small">Navnet vises kun for dig.</p>`);
  $("#admin-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = e.target.name.value.trim();
    try {
      adminLinkSheet(await busy("Opretter…", () => api("/admin/households", { method: "POST", body: { name } })));
    } catch { return; } // busy showed the error
    await renderAdmin();
  });
}

function adminLinkSheet(res) {
  const until = new Date(res.expires).toLocaleString("da-DK", { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
  const text = `Hej\n\nDu er inviteret til Madplan. Åbn linket på din telefon (Safari på iPhone, Chrome på Android), og opret en passkey:\n\n${res.url}\n\nLinket er kun til dig. Det virker én gang og til ${until}.`;
  openSheet(`<h2>Invitation til ${esc(res.name)}</h2>
    <div class="note">Linket virker én gang og til ${esc(until)}. Den, der åbner det først, får husstanden, så send det kun til dem.</div>
    <input type="text" readonly value="${esc(res.url)}" id="invite-url" aria-label="Invitationslink">
    <div class="spacer" style="height:10px"></div>
    <div class="stack">
      <button class="btn primary" data-action="invite-copy">Kopiér linket</button>
      <a class="btn" id="admin-mail" href="mailto:?subject=${encodeURIComponent("Invitation til Madplan")}&body=${encodeURIComponent(text)}">✉️ Skriv en mail med linket</a>
      ${navigator.share ? `<button class="btn" data-action="invite-share">Del linket</button>` : ""}
    </div>
    <p class="muted small">Linket vises kun nu. Mister du det, kan du lave et nyt. Mailen åbner i dit eget mailprogram, og Madplan gemmer ikke adressen.</p>`);
}

/** Ask for the passkey again. The answer can only be used to delete this one. */
async function adminConfirm(what, id) {
  const start = await api("/admin/confirm", { method: "POST", body: { what, id } });
  const o = start.options;
  let cred;
  try {
    cred = await navigator.credentials.get({ publicKey: {
      ...o, challenge: b64ToBuf(o.challenge), allowCredentials: o.allowCredentials.map((c) => ({ ...c, id: b64ToBuf(c.id) })),
    } });
  } catch (err) { throw new Error(passkeyError(err)); }
  return { challenge_id: start.challenge_id, credential: credentialJson(cred) };
}

const sameName = (a, b) => a.trim().replace(/\s+/g, " ").toLowerCase() === b.toLowerCase();

function adminDeleteHome(id) {
  const h = adminHome(id);
  if (!h) return;
  openSheet(`<h2>Slet ${esc(h.name)}?</h2>
    <p style="margin-top:0">Det sker med det samme og kan ikke fortrydes. Det her bliver slettet på serveren:</p>
    <ul>
      <li>${counted(h.users.length, "bruger", "brugere")}${h.users.length ? `: ${h.users.map((u) => esc(u.name)).join(", ")}` : ""}. Alle deres telefoner bliver logget ud</li>
      <li>Madplaner, indkøbslister, køb og egne opskrifter</li>
      <li>Alt om familien: navne, allergier, smag og ønsker</li>
      <li>Butikslogin, genoprettelseskode og åbne links</li>
    </ul>
    <p class="muted small">Er der taget en sikkerhedskopi af serveren, ligger de gamle data stadig i den.</p>
    <form id="admin-del"><label class="field"><span>Skriv <b>${esc(h.name)}</b> for at fortsætte</span>
      <input type="text" name="name" required autocomplete="off" autocapitalize="off" spellcheck="false"></label>
      <button class="btn danger" type="submit" disabled>🔑 Bekræft med passkey, og slet</button></form>`);
  const form = $("#admin-del");
  form.name.addEventListener("input", () => (form.querySelector("button").disabled = !sameName(form.name.value, h.name)));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const name = form.name.value;
    adminDelete("household", id, `/admin/households/${encodeURIComponent(id)}/delete`, { name }, `${h.name} er slettet`);
  });
}

function adminDeleteUser(home, id) {
  const h = adminHome(home);
  const u = h?.users.find((x) => x.id === id);
  if (!u) return;
  openSheet(`<h2>Slet ${esc(u.name)}?</h2>
    <p style="margin-top:0">Brugeren bliver logget ud med det samme og kan ikke komme ind igen. Resten af ${esc(h.name)} beholder madplanen.</p>
    <p>Husstandens åbne links og genoprettelseskode holder også op med at virke, for brugeren kan kende dem. Bed de andre lave en ny kode under <b>Indstillinger → Login</b>.</p>
    <button class="btn danger" id="admin-del-user">🔑 Bekræft med passkey, og slet</button>`);
  $("#admin-del-user").addEventListener("click", () =>
    adminDelete("user", id, `/admin/users/${encodeURIComponent(id)}/delete`, {}, `${u.name} er slettet`));
}

async function adminDelete(what, id, path, body, done) {
  try {
    await busy("Sletter…", async () => api(path, { method: "POST", body: { ...body, ...(await adminConfirm(what, id)) } }));
  } catch { return; } // busy showed the error
  closeSheet();
  toast(done);
  await renderAdmin();
}

// Trouble on the server, shown to administrators on every screen until it is gone or closed. A
// closed one is shown again the next day, if it still is wrong.
const ALARM_SEEN = "madplan.alarm-seen";

async function lookForAlarms() {
  if (!state.me?.admin || state.offline || document.visibilityState !== "visible") return;
  let found;
  try { found = await api("/admin/alarms"); } catch { return; } // asked again later
  const seen = `${todayIso()} ${found.join(" ")}`;
  const box = $("#alarm");
  box.hidden = !found.length || localStorage.getItem(ALARM_SEEN) === seen;
  if (box.hidden) return;
  box.innerHTML = `<div class="note red"><span><b>⚠️ Fejl på serveren</b><br>${found.map(esc).join("<br>")}</span>
    <button class="btn small" data-action="admin-open">Se</button>
    <button class="sheet-x" data-action="alarm-seen" aria-label="Luk">✕</button></div>`;
  box.dataset.seen = seen;
}

document.addEventListener("visibilitychange", lookForAlarms);
setInterval(lookForAlarms, 15 * 60 * 1000);

/** The buttons on the page. False: it was another button. */
async function adminAction(el) {
  switch (el.dataset.action) {
    case "admin-open": show("admin"); return true;
    case "alarm-seen": localStorage.setItem(ALARM_SEEN, $("#alarm").dataset.seen); $("#alarm").hidden = true; return true;
    case "admin-close": show("os"); return true;
    case "admin-new": adminNewSheet(); return true;
    case "admin-link":
      adminLinkSheet(await busy("Laver link…", () => api(`/admin/households/${encodeURIComponent(el.dataset.id)}/link`, { method: "POST" })));
      await renderAdmin();
      return true;
    case "admin-limit":
      await busy("Gemmer…", () => api(`/admin/households/${encodeURIComponent(el.dataset.id)}/limit`, { method: "PUT", body: { limit: Number(el.dataset.to) } }));
      await renderAdmin();
      return true;
    case "admin-withdraw":
      await busy("Trækker tilbage…", () => api(`/admin/invites/${encodeURIComponent(el.dataset.id)}`, { method: "DELETE" }));
      toast("Linket virker ikke længere");
      await renderAdmin();
      return true;
    case "admin-del-home": adminDeleteHome(el.dataset.id); return true;
    case "admin-del-user": adminDeleteUser(el.dataset.home, el.dataset.id); return true;
  }
  return false;
}
