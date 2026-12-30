// Passkeys, logging in and starting the app.
"use strict";

// Passkeys ----------------------------------------------------------------------------------

const b64ToBuf = (s) => {
  const b = atob(s.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(s.length / 4) * 4, "="));
  return Uint8Array.from(b, (c) => c.charCodeAt(0)).buffer;
};
const bufToB64 = (buf) =>
  btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const passkeySupported = () => !!(window.PublicKeyCredential && navigator.credentials);

function credentialJson(cred) {
  const r = cred.response;
  const response = { clientDataJSON: bufToB64(r.clientDataJSON) };
  if (r.attestationObject) {
    response.attestationObject = bufToB64(r.attestationObject);
    if (r.getTransports) response.transports = r.getTransports();
  } else {
    response.authenticatorData = bufToB64(r.authenticatorData);
    response.signature = bufToB64(r.signature);
    if (r.userHandle) response.userHandle = bufToB64(r.userHandle);
  }
  // No extension results: they could hold the secret that locks the store logins.
  return {
    id: cred.id, rawId: bufToB64(cred.rawId), type: cred.type, response, clientExtensionResults: {},
    authenticatorAttachment: cred.authenticatorAttachment || undefined,
  };
}

function passkeyError(err) {
  if (err && err.name === "NotAllowedError") return "Passkeyen blev afbrudt. Prøv igen.";
  if (err && err.name === "InvalidStateError") return "Denne telefon har allerede en passkey til Madplan.";
  return err?.message || String(err);
}

/** Create a passkey on this phone and save the session. ``how``: {} when logged in, or
 *  {invite}, {setup: true} or {recovery}. Returns a new recovery code when one is made. */
async function createPasskey(name, how = {}) {
  const start = await api("/auth/register/options", { method: "POST", body: { name, ...how } });
  const o = start.options;
  const publicKey = {
    ...o,
    challenge: b64ToBuf(o.challenge),
    user: { ...o.user, id: b64ToBuf(o.user.id) },
    extensions: { prf: {} }, // so the passkey can also lock store logins
    excludeCredentials: (o.excludeCredentials || []).map((c) => ({ ...c, id: b64ToBuf(c.id) })),
  };
  let cred;
  try {
    cred = await navigator.credentials.create({ publicKey });
  } catch (err) {
    throw new Error(passkeyError(err));
  }
  const res = await api("/auth/register", {
    method: "POST",
    body: { challenge_id: start.challenge_id, credential: credentialJson(cred), name, ...how },
  });
  localStorage.setItem(TOKEN_KEY, res.session);
  return res.recovery_code || null;
}

/** Show a recovery code once. It is the only way back in if every phone is lost. */
function showRecoveryCode(code, first = false) {
  openSheet(`
    <h2>${first ? "Gem jeres genoprettelseskode" : "Ny genoprettelseskode"}</h2>
    <p style="margin-top:0">Mister I alle telefonerne, kan I komme ind igen med denne kode.
      Den vises kun nu. Gem den fx i Noter, i jeres adgangskode-app, eller skriv den ned.</p>
    <div class="card" style="background:var(--bg);box-shadow:none;text-align:center">
      <code id="rc" style="font-size:21px;font-weight:700;letter-spacing:.04em;word-break:break-all">${esc(code)}</code></div>
    <div class="stack">
      <button class="btn" data-action="rc-copy">Kopiér koden</button>
      <label class="toggle"><span>Jeg har gemt koden</span><input type="checkbox" id="rc-ok"></label>
      <button class="btn primary" data-action="close-sheet" id="rc-done" disabled>Færdig</button>
    </div>
    ${first ? "" : `<p class="muted small center">Den gamle kode virker ikke længere.</p>`}`);
  $("#rc-ok").addEventListener("change", (e) => ($("#rc-done").disabled = !e.target.checked));
}

async function loginWithPasskey() {
  const start = await api("/auth/login/options", { method: "POST" });
  const o = start.options;
  const publicKey = {
    ...o,
    challenge: b64ToBuf(o.challenge),
    allowCredentials: (o.allowCredentials || []).map((c) => ({ ...c, id: b64ToBuf(c.id) })),
  };
  let cred;
  try {
    cred = await navigator.credentials.get({ publicKey });
  } catch (err) {
    throw new Error(passkeyError(err));
  }
  const res = await api("/auth/login", {
    method: "POST", body: { challenge_id: start.challenge_id, credential: credentialJson(cred) },
  });
  localStorage.setItem(TOKEN_KEY, res.session);
}

const defaultDeviceName = () => {
  const ua = navigator.userAgent;
  if (/iphone/i.test(ua)) return "iPhone";
  if (/ipad/i.test(ua)) return "iPad";
  if (/android/i.test(ua)) return "Android";
  return "Computer";
};

// Login -------------------------------------------------------------------------------------

// The loading bar from index.html, kept to show again while a login fetches the household.
const loader = document.querySelector("#main .loader")?.outerHTML || "";
const showLoader = () => {
  $("#main").innerHTML = loader;
  window.scrollTo(0, 0);
};

async function showLogin(message) {
  $("#toast").hidden = true;
  guide.kind = null;
  $("#tabs").hidden = true;
  $("#cta").hidden = true;
  $("#top-action").innerHTML = "";
  $("#title").textContent = "Madplan";
  let status = { passkeys: true, setup: false };
  try { status = await api("/auth/status"); } catch { /* offline */ }
  const supported = passkeySupported();
  const nameField = (id, ph) => `<label class="field"><span>Navn på denne passkey</span>
    <input type="text" id="${id}" required value="${esc(defaultDeviceName())}" placeholder="${ph}"></label>`;
  const noPasskeys = `<div class="note red">Denne browser kan ikke bruge passkeys. Brug Safari på iPhone eller Chrome på Android.</div>`;

  if (status.setup) {
    $("#main").innerHTML = `
      <div class="hero"><div class="emo">🥗</div><h2>Velkommen til Madplan</h2>
        <p class="sub">Madplan med ugens tilbud. Start med at oprette en passkey, så I kan logge
          ind med Face ID, fingeraftryk eller telefonens kode. Ingen kodeord.</p></div>
      ${message ? `<div class="note red">${esc(message)}</div>` : ""}
      ${supported ? `<div class="card">${nameField("setup-name", "fx Andreas' iPhone")}
        <button class="btn primary" data-action="setup">🔑 Opret passkey og kom i gang</button>
        <p class="muted small" style="margin-bottom:0">Den første passkey låser madplanen til jer. Den næste telefon
          tilføjer I bagefter med et link fra <b>Indstillinger</b>.</p></div>` : noPasskeys}`;
    return;
  }

  $("#main").innerHTML = `
    <div class="hero"><div class="emo">🥗</div><h2>Velkommen</h2>
      <p class="sub">Madplan med ugens tilbud.</p></div>
    ${message ? `<div class="note red">${esc(message)}</div>` : ""}
    ${supported ? `<button class="btn primary" data-action="passkey-login">🔑 Log ind med passkey</button>
      <p class="muted small center" style="padding:8px 0 16px">Face ID, fingeraftryk eller telefonens kode.</p>` : noPasskeys}
    <details class="card"><summary>Skal du med på din partners madplan?</summary>
      <p class="muted small" style="margin:0">Bed din partner om at trykke på <b>Indstillinger → Del madplanen med din partner</b>
        og sende dig linket. Åbn det her, så ser I den samme plan.</p></details>
    <details class="card"><summary>Mistet adgang?</summary>
      <p class="muted small" style="margin-top:0">Brug den genoprettelseskode, I gemte, da madplanen blev sat op.
        Så opretter denne telefon en ny passkey.</p>
      <form id="recover">
        <label class="field"><span>Genoprettelseskode</span>
          <input type="text" id="rc-input" required autocapitalize="characters" autocomplete="off" spellcheck="false"
            placeholder="XXXXX-XXXXX-XXXXX-XXXXX-XXXXX"></label>
        ${nameField("rc-name", "fx Andreas' iPhone")}
        <button class="btn" type="submit">Opret ny passkey</button>
      </form></details>`;
  $("#recover").addEventListener("submit", async (e) => {
    e.preventDefault();
    const recovery = $("#rc-input").value.trim();
    const name = $("#rc-name").value.trim() || defaultDeviceName();
    try {
      const code = await busy("Opretter passkey…", () => createPasskey(name, { recovery }));
      await start();
      if (code) showRecoveryCode(code);
    } catch { /* busy showed the error */ }
  });
}

function showInvite(code, fresh = false, key = null) {
  guide.kind = null;
  const inside = !!localStorage.getItem(TOKEN_KEY);
  $("#tabs").hidden = true;
  $("#cta").hidden = true;
  $("#top-action").innerHTML = "";
  $("#title").textContent = "Madplan";
  $("#main").innerHTML = `
    <div class="hero"><div class="emo">${fresh ? "🥗" : "👫"}</div><h2>${fresh ? "Lav jeres egen madplan" : "Du er inviteret med"}</h2>
      <p class="sub">${fresh ? "Opret en passkey, så får I jeres egen madplan. Ingen andre kan se den i appen, heller ikke den, der sendte linket."
        : "Opret en passkey, så ser du den samme madplan, de samme tilbud og den samme kurv."}
        Du logger ind med Face ID, fingeraftryk eller telefonens kode. Ingen kodeord.</p></div>
    ${inside ? `<div class="note">Denne telefon er allerede logget ind på en madplan. Linket er til en anden person. Fortsætter du, skifter telefonen til den madplan, linket er til.
      <a href="#" data-action="retry">Gå tilbage til min madplan</a></div>` : ""}
    ${passkeySupported() ? `<form id="invite" class="card">
      <label class="field"><span>Dit navn</span>
        <input type="text" name="name" required maxlength="40" autocomplete="given-name" placeholder="fx Marie"></label>
      <button class="btn primary" type="submit">🔑 Opret min passkey</button>
      <p class="muted small" style="margin-bottom:0">Passkeyen er din egen og bliver på din telefon. Navnet viser jeres husstand, hvem der er med.</p>
    </form>` : `<div class="note red">Denne browser kan ikke bruge passkeys. Åbn linket i Safari (iPhone) eller Chrome (Android).</div>`}`;
  $("#invite")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = `${new FormData(e.target).get("name").trim()} (${defaultDeviceName()})`;
    try {
      const rc = await busy("Opretter passkey…", () => createPasskey(name, { invite: code }));
      forgetHousehold(); // another one may have been used on this phone
      toast("Passkey oprettet ✓");
      await start();
      if (rc) showRecoveryCode(rc, true);
      else if (key) joinKeySheet(key);
    } catch { /* busy showed the error */ }
  });
}

/** Nothing from the household this phone was in before may be shown in, or used for, the next. */
function forgetHousehold() {
  for (const k of ["madplan.plan", TICKS_KEY, LIST_KEY, SENT_KEY]) localStorage.removeItem(k);
  Vault.lock();
  if (pushSupported()) thisPhone().then((p) => p?.unsubscribe()).catch(() => {}); // else they still get the old one's
  Object.assign(state, { profile: null, savedProfile: null, plan: null, periods: [], recipes: null, order: null });
  goods.list = null;
  goods.shown = undefined;
  forgetFood();
}

/** The key came in the link after #, which browsers never send to the server. */
function joinKeySheet(key) {
  openSheet(`<h2>Brug jeres butikslogin her?</h2>
    <p style="margin-top:0">Så kan denne telefon også fylde kurven. Bekræft med Face ID, fingeraftryk eller telefonens kode.</p>
    <button class="btn primary" id="join-key">🔓 Slå butikslogin til</button>
    <div class="spacer" style="height:8px"></div>
    <button class="btn" data-action="close-sheet">Ikke nu</button>`);
  $("#join-key").addEventListener("click", async () => {
    try { await busy("Låser op…", () => Vault.join(key)); } catch { return; }
    closeSheet();
    toast("Butikslogin er slået til ✓");
  });
}

/** Before anything that uses a household's own store login. False: it could not be opened. */
async function unlockStores(create = false) {
  if (!isGuest() || !sealed() || (!create && !state.sealedStores.length)) return true;
  try {
    await Vault.unlock({ create });
    return true;
  } catch (err) {
    if (err instanceof Vault.NoKey) {
      openSheet(`<h2>Denne telefon mangler nøglen</h2>
        <p style="margin-top:0">Jeres butikslogin er låst, og kun de telefoner, der har nøglen, kan åbne det.</p>
        <p>Har en anden af jeres telefoner adgang, så slet passkeyen til denne telefon dér under <b>Indstillinger</b>, og send et nyt link med
          <b>Del madplanen med din partner</b>. Ellers kan I begynde forfra og logge ind på butikkerne igen.</p>
        <button class="btn danger" data-action="vault-clear">Slet butikslogin, og begynd forfra</button>`);
    } else if (err.status !== 401) toast(err.message || String(err), true);
    return false;
  }
}
async function loadSealed() {
  state.sealedStores = sealed() ? (await api("/vault")).stores : [];
}

function offerPasskeySheet() {
  openSheet(`
    <h2>Log ind med passkey fremover?</h2>
    <p>Så skal du aldrig bruge koden igen på denne telefon. Du logger ind med Face ID, fingeraftryk
      eller telefonens kode.</p>
    <label class="field"><span>Navn på denne passkey</span>
      <input type="text" id="pk-name" value="${esc(defaultDeviceName())}" placeholder="fx Andreas' iPhone"></label>
    <button class="btn primary" data-action="passkey-create">🔑 Opret passkey</button>
    <div class="spacer" style="height:8px"></div>
    <button class="btn" data-action="close-sheet">Ikke nu</button>`);
}

async function loadPhones() {
  try {
    const all = await api("/auth/passkeys");
    state.passkeyCount = all.length;
    state.myName = all.find((k) => k.id === state.me.passkey_id)?.name || "";
  } catch { state.passkeyCount = null; }
}

// Start -------------------------------------------------------------------------------------

async function start() {
  // A link like https://madplan.example.dk/#kode=... saves the code, so nobody has to type it.
  const inv = location.hash.match(/(tilmeld|ny)=([^&]+)/);
  if (inv) {
    history.replaceState(history.state, "", location.pathname);
    const [code, key] = inv[2].split("~").map(decodeURIComponent);
    return showInvite(code, inv[1] === "ny", key);
  }
  const m = location.hash.match(/kode=([^&]+)/);
  if (m) {
    // Never in place of a login: a link from a stranger could then move this phone to their plan.
    if (!localStorage.getItem(TOKEN_KEY)) {
      state.offerPasskey = true;
      localStorage.setItem(TOKEN_KEY, decodeURIComponent(m[1]));
    }
    history.replaceState(history.state, "", location.pathname);
  }
  try {
    state.me = await api("/me");
    // Everything that does not wait for something else is asked for at once: on a phone each
    // round to the server is felt.
    const [profile] = await Promise.all([api("/profile"), loadPlans(), loadSealed()]);
    setProfile(profile);
    state.plan = defaultPlan();
    state.viewWeek = mondayOf(todayIso());
    const left = sentPlan(); // back from the store: show the plan they went to pay for
    if (left && !sentTo().back && left.id !== state.plan?.id) {
      state.plan = left;
      if (left.week_start > todayIso()) state.viewWeek = mondayOf(left.week_start);
    }
    state.offline = false;
    await Promise.all([loadStoreLogins(), loadOrder().then(loadComparison), loadPhones()]);
    checkCart();
    if (state.plan) localStorage.setItem("madplan.plan", JSON.stringify(state.plan));
  } catch (err) {
    if (err.status === 401) return;
    const cached = localStorage.getItem("madplan.plan");
    if (err.status === 0 && cached) {
      state.offline = true;
      state.plan = JSON.parse(cached);
      state.periods = [state.plan];
    } else {
      $("#main").innerHTML = `<div class="center"><p>${esc(err.message)}</p>
        <button class="btn primary" data-action="retry">Prøv igen</button></div>`;
      return;
    }
  }
  setStatus();
  $("#tabs").hidden = false;
  lookForAlarms();
  const usingCode = !(localStorage.getItem(TOKEN_KEY) || "").startsWith("s_");
  if (state.offerPasskey && usingCode && passkeySupported() && !state.offline) {
    state.offerPasskey = false;
    setTimeout(offerPasskeySheet, 300);
  }
  if (guideAtStart()) return;
  const tab = location.hash.replace("#", "");
  show(["uge", "tilbud", "indkob", "retter", "os", !state.offline && "varer", state.me?.admin && !state.offline && "admin"].includes(tab) ? tab : "uge", true);
  backFromStore();
}

/** `fresh`: the order and prices were read a moment ago. */
function show(tab, fresh = false) {
  guide.kind = null;
  if (tab !== state.tab) openRows.clear();
  if (tab === "indkob" && state.tab === "varer") setTimeout(backFromSearch);
  cartOrder = null;
  $("#tabs").hidden = false;
  state.tab = tab;
  if (!fresh && ["uge", "indkob"].includes(tab)) loadOrder().then(loadComparison).then(() => { renderCta(); if (!seenCart()) checkCart(); }).catch(() => {});
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === ({ admin: "os", varer: "indkob" }[tab] || tab)));
  syncBack();
  window.scrollTo(0, 0);
  render();
  if (tab === "os") refreshProfile();
  if (!offers.at) setTimeout(preloadOffers, 300); // the screen first
}

function render() {
  if (guide.kind) return renderGuide();
  const views = { uge: renderWeek, tilbud: renderOffers, indkob: renderShop, retter: renderRecipes, os: renderSettings, admin: renderAdmin, varer: renderProducts };
  const titles = { uge: "Madplan", tilbud: "Ugens tilbud", indkob: "Indkøb", retter: "Opskrifter", os: "Indstillinger", admin: "Administrator", varer: "Søg" };
  $("#title").textContent = titles[state.tab];
  $("#top-action").innerHTML = state.tab === "uge" && state.plan
    ? `<button class="icon-btn" data-action="weeks">📅 Uger</button>` : "";
  const { tab } = state;
  try {
    renderCta();
    Promise.resolve(views[tab]()).catch((err) => screenFailed(tab, err)); // some of them fetch first
  } catch (err) { screenFailed(tab, err); }
}

/** Say it when a screen cannot be drawn. Otherwise the old one stays, and the button looks dead. */
function screenFailed(tab, err) {
  console.error(err);
  if (state.tab !== tab || err?.status === 401) return; // they went on, or the login is shown
  $("#cta").hidden = true;
  $("#main").innerHTML = `<div class="hero"><div class="emo">🛠️</div><h2>Siden kunne ikke vises</h2>
    <p class="sub">Der er en fejl i appen. Jeres madplan og indkøb er gemt. Prøv at genindlæse. De andre faner kan stadig bruges.</p></div>
    <button class="btn primary" data-action="reload">Genindlæs appen</button>
    <p class="muted small center">Hjælper det ikke, så send denne besked videre: ${esc(tab)}: ${esc(String(err?.message || err).slice(0, 200))}</p>`;
}
