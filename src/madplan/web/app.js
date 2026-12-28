/* Madplan: the app. Plain JavaScript, no build step. Talks to the API on the same address. */
"use strict";

const STORE_NAMES = { nemlig: "nemlig.com", bilkatogo: "BilkaToGo", rema1000: "REMA 1000" };
const STORE_NOTES = {
  nemlig: "Levering.",
  bilkatogo: "Levering. Kræver, at I er logget ind.",
  rema1000: "Kun Køb & Hent. Priser virker uden login.",
};
// Other households without a store login get the stores that work without one, and a list.
const GUEST_STORES = { nemlig: "https://www.nemlig.com", rema1000: "https://shop.rema1000.dk" };
const STORE_URLS = { ...GUEST_STORES, bilkatogo: "https://www.bilkatogo.dk" };
const PROTEIN_EMOJI = { fisk: "🐟", fjerkræ: "🐔", "rødt kød": "🥩", bælgfrugter: "🫘", "æg og mejeri": "🥚" };
const AGE_GROUPS = [
  ["voksen", "Voksen"], ["teenager", "Teenager"], ["barn", "Barn 4-12"],
  ["småbarn", "Småbarn 1-3"], ["baby", "Baby under 1 år"],
];
const TOKEN_KEY = "madplan.kode";

const state = {
  tab: "uge",
  profile: null, // with edits that are not saved yet
  savedProfile: null, // as the server last had it
  sealedStores: [], // another household's stores with a (locked) login
  me: null, // may this household log in to stores and fill a cart?
  plan: null,
  periods: [], // the newest plan for each period, oldest first
  olderPlans: false, // there are more periods before these on the server
  comparison: null,
  comparisonLoaded: false,
  offers: null,
  offersError: null,
  offerStore: null, // null: the store they shop in
  offerSearch: "",
  offersKey: "", // the plan the offers were sorted for
  offersOpen: new Set(), // sections shown in full
  homeOffers: null, // soap, toilet paper ...: fetched on their own
  homeOffersError: false,
  recipes: null, // short cards for every dish. The rest of a recipe is in fullRecipes once opened
  countries: [], // the dishes by country, best known first
  fullRecipes: {},
  storeLogins: null, // which stores we are logged in to. Null: unknown
  offline: false,
  order: null, // the cart filled for this week, from the server
  carts: {}, // {store: what we last saw in a cart the app has not filled for this plan}
};

const $ = (sel) => document.querySelector(sel);
const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const kr = (v) => {
  const n = Number(v);
  if (!isFinite(n)) return "";
  return n.toLocaleString("da-DK", { minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2 }) + " kr";
};
const storeName = (s) => STORE_NAMES[s] || s;
// The owner's logins are on the server. The other households' are locked with their passkeys.
const sealed = () => !!state.me?.sealed_login;
const isGuest = () => state.me?.main === false;
/** Can the app fill a cart? Otherwise they shop from the list. */
const hasStoreLogin = () => !isGuest() || (sealed() && state.sealedStores.length > 0);
const lineName = (item) => {
  const parts = item.split(" ");
  return parts.length >= 3 && ["g", "ml", "stk"].includes(parts[parts.length - 1]) ? parts.slice(0, -2).join(" ") : item;
};
const lineAmount = (item) => {
  const parts = item.split(" ");
  const unit = parts[parts.length - 1];
  if (parts.length < 3 || !["g", "ml", "stk"].includes(unit)) return "";
  const n = Number(parts[parts.length - 2]);
  if (unit === "g" && n >= 1000) return `${(n / 1000).toLocaleString("da-DK")} kg`;
  if (unit === "ml" && n >= 1000) return `${(n / 1000).toLocaleString("da-DK")} l`;
  return `${n.toLocaleString("da-DK")} ${unit}`;
};
/** The amount to show. One of something goes without saying. */
const shownAmount = (item) => { const a = lineAmount(item); return a === "1 stk" ? "" : a; };
const shownSize = (size) => (/^1\s*stk\.?$/i.test(size || "") ? "" : size);
/** What a product is bought for, unless its name says it already: "til babyspinat 200 g". */
const boughtFor = (item, product) => ((product?.name || "").toLowerCase().includes(lineName(item).toLowerCase()) ? ""
  : `til ${lineName(item)} ${shownAmount(item)}`.trim());
const fmtDate = (iso, opts = { day: "numeric", month: "short" }) =>
  new Date(iso + "T12:00:00").toLocaleDateString("da-DK", opts);
const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
function isoWeek(iso) {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() + 3 - ((d.getDay() + 6) % 7));
  const jan4 = new Date(d.getFullYear(), 0, 4);
  return 1 + Math.round(((d - jan4) / 864e5 - 3 + ((jan4.getDay() + 6) % 7)) / 7);
}

// API ---------------------------------------------------------------------------------------

class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

const RESTART_WAIT = 60e3; // an update of the app takes about 20 seconds
/** The proxy answers for us while the app is being updated. Our own errors are always JSON. */
const beingUpdated = (res) => [502, 503].includes(res.status) && !(res.headers.get("Content-Type") || "").includes("json");

/** Wait for the app to be back after an update. False when it takes too long. */
async function backAgain() {
  const text = "Appen opdateres. Et øjeblik…";
  const before = $("#busy-text").textContent;
  if ($("#busy").hidden) toast(text);
  else $("#busy-text").textContent = text;
  for (const end = Date.now() + RESTART_WAIT; Date.now() < end;) {
    await new Promise((done) => setTimeout(done, 1500));
    try {
      const res = await fetch("/health", { cache: "no-store", signal: AbortSignal.timeout(5000) });
      if (res.ok) {
        $("#busy-text").textContent = before;
        return true;
      }
    } catch { /* not yet */ }
  }
  return false;
}

/** `timeout` (ms): give up then, for the calls where a store may never answer. `again`: safe to send
 *  twice, so it is, when the app was being updated. Never for a cart: it could be filled twice. */
async function api(path, options = {}) {
  if (!options.method || options.method === "GET") return callApi(path, options);
  household.writes++;
  try {
    return await callApi(path, options);
  } catch (err) {
    if (err.status === 409) setTimeout(lookAtHousehold); // another phone was first: show what is there now
    throw err;
  } finally {
    household.writes--;
    household.writeNo++;
  }
}

async function callApi(path, { method = "GET", body, unlocked = false, timeout, keepalive = false, again = ["GET", "PUT"].includes(method) } = {}) {
  const headers = {};
  if (unlocked && Vault.current()) headers["X-Store-Key"] = Vault.current();
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let res;
  try {
    res = await fetch(path, { method, headers, keepalive, body: body === undefined ? undefined : JSON.stringify(body),
      signal: timeout ? AbortSignal.timeout(timeout) : undefined });
  } catch (err) {
    if (err.name === "TimeoutError") throw new ApiError(0, "Butikkerne svarer ikke lige nu. Prøv igen om lidt.");
    throw new ApiError(0, "Ingen forbindelse til serveren. Tjek internettet.");
  }
  if (beingUpdated(res)) {
    if (again && await backAgain()) return callApi(path, { method, body, unlocked, timeout, keepalive, again: false });
    throw new ApiError(res.status, again ? "Appen svarer ikke lige nu. Prøv igen om lidt."
      : "Appen blev opdateret imens. Se, om det kom med, og prøv ellers igen om lidt.");
  }
  if (res.status === 401) {
    // Without a code this is just the first visit (or a logged-out tab), not a wrong code.
    if (localStorage.getItem(TOKEN_KEY) === token) localStorage.removeItem(TOKEN_KEY);
    closeSheet();
    showLogin(!token ? "" : token.startsWith("s_")
      ? "Du er blevet logget ud. Log ind igen."
      : "Koden passer ikke. Hent den igen på serveren, og kopiér hele koden.");
    throw new ApiError(401, "Forkert kode.");
  }
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) {
    if (res.status === 423) Vault.lock(); // the wrong key, e.g. after another phone started over
    let msg = data && data.detail ? data.detail : `Fejl ${res.status}`;
    if (Array.isArray(msg)) msg = msg.map((d) => d.msg).join(", ");
    throw Object.assign(new ApiError(res.status, msg), { refused: data?.refused });
  }
  return data;
}

// UI helpers --------------------------------------------------------------------------------

let toastTimer;
/** `action`: {text, run}, a button such as "Fortryd". It stays longer, so there is time to press it. */
function toast(msg, isError = false, action = null) {
  const el = $("#toast");
  el.textContent = msg;
  if (action) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = action.text;
    button.addEventListener("click", () => { el.hidden = true; action.run(); }, { once: true });
    el.append(button);
  }
  el.className = "toast" + (isError ? " err" : "");
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), isError || action ? 6000 : 2500);
}

async function busy(text, fn) {
  $("#busy-text").textContent = text;
  $("#busy").hidden = false;
  try {
    return await fn();
  } catch (err) {
    if (err.status !== 401) toast(err.message || String(err), true);
    throw err;
  } finally {
    $("#busy").hidden = true;
  }
}

function openSheet(html) {
  $("#sheet-body").innerHTML = html;
  $("#sheet").hidden = false;
  $(".sheet-box").scrollTop = 0;
  keepScreenOn();
  syncBack();
}
function closeSheet() {
  $("#sheet").hidden = true;
  $("#sheet-body").innerHTML = "";
  keepScreenOn();
  syncBack();
}

function setStatus() {
  const el = $("#status");
  el.hidden = !state.offline;
  el.textContent = "Offline";
}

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

// Madplan -----------------------------------------------------------------------------------

const pillClass = (protein) => (protein || "").split(" ")[0];
const pill = (protein) => `<div class="pill ${esc(pillClass(protein))}">${PROTEIN_EMOJI[protein] || "🍽️"}</div>`;
const addDays = (iso, n) => {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() + n);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const lastDay = (plan) => addDays(plan.week_start, (plan.dinners?.length || 7) - 1);
/** Passed before anything was bought for it: nothing to show or do. ``had``: bought with an earlier plan, so eaten. */
const isGone = (d) => !!d?.passed && !d.had;
const weekOver = (plan) => plan && lastDay(plan) < todayIso();

/** What the week is made of. Only "glutenfrit" when nothing says otherwise. */
function goodsKind(plan) {
  if (ordinary() || (plan.ordinary && (!state.profile || plan.purchase || weekOver(plan)))) return "almindelige varer";
  const list = state.list?.plan_id === plan.id ? state.list : null;
  if (list?.conflicts?.some((c) => c.allergens.includes("gluten"))) return "har retter med gluten";
  return plan.ordinary && !list ? "ikke tjekket for gluten endnu" : "glutenfrit";
}

/** Gluten was chosen after the food came home. */
const boughtOrdinary = (plan) => (plan.ordinary && plan.purchase && !ordinary()
  ? `<div class="note red">⚠️ <b>Ugens varer kan have gluten.</b> De er købt som almindelige varer. Læs etiketten på alt, før I bruger det.</div>` : "");

function renderWeek() {
  const plan = state.plan;
  if (!plan && state.periods.length && state.viewWeek) return renderEmptyWeek(state.viewWeek);
  if (!plan) {
    $("#main").innerHTML = `
      <div class="hero"><div class="emo">🍽️</div><h2>Klar til ugens madplan?</h2>
        <p class="sub">Vi finder ugens tilbud og laver 7 ${ordinary() ? "" : "glutenfri "}aftensmåltider,
          med madpakker hvis I vil.</p></div>
      ${guideCard()}
      ${installHint()}
      <button class="btn primary" data-action="new-plan">Lav ugens madplan</button>
      <div class="spacer"></div>
      ${shareHint()}
      <div class="spacer"></div>
      <p class="muted small center" style="padding:0">Tip: fortæl først om jer under
        <a href="#os" data-tab-link="os">Indstillinger</a>, så planen passer.</p>`;
    return;
  }
  const today = todayIso();
  const mpByDate = {};
  for (const mp of plan.madpakker || []) mpByDate[mp.date] = mp;
  const todayIdx = plan.dinners.findIndex((d) => d.date === today);
  const tonight = todayIdx >= 0 && !plan.dinners[todayIdx].skipped ? plan.dinners[todayIdx] : null;
  const done = !!plan.purchase; // bought: the page is about cooking, not shopping
  const canSkip = !done && !weekOver(plan) && !state.offline;
  const tomorrowMp = tonight ? mpByDate[addDays(today, 1)] : null;
  const favs = new Set(state.profile?.favourite_recipes || []);
  // The list tells which dishes were planned before an allergy was set.
  if ((allergies().length || avoids().length || (plan.ordinary && !ordinary())) && !weekOver(plan) && !state.offline && state.listFor !== plan) {
    ensureList(plan).then((l) => (l?.conflicts?.length || l?.avoided?.length || plan.ordinary) && state.tab === "uge" && state.plan === plan && renderWeek()).catch(() => {});
  }

  const rows = plan.dinners.map((d, i) => {
    if (isGone(d)) {
      return `<div class="dayrow past gone ${canSkip ? "has-check" : ""}">
        <div class="wd"><b>${esc(d.weekday.slice(0, 3))}</b><span>${esc(new Date(d.date + "T12:00:00").getDate())}</span></div>
        <div class="meta">Dagen er gået</div></div>`;
    }
    const off = d.skipped && !d.had;
    const mp = mpByDate[d.date];
    const cls = d.date === today ? "today" : d.date < today ? "past" : "";
    const note = state.dayNote?.plan === plan && state.dayNote.day === i ? `<div class="day-note" role="status">${esc(state.dayNote.text)}</div>` : "";
    const box = canSkip && !d.had ? `<button class="day-check" role="checkbox" aria-checked="${!d.skipped}" aria-label="Aftensmad ${esc(d.weekday)}" data-action="skip-day" data-day="${i}"><span aria-hidden="true">✓</span></button>` : "";
    return `<div class="dayrow ${cls} ${canSkip ? "has-check" : ""} ${off ? "off" : ""}" data-action="open-dinner" data-day="${i}">
      <div class="wd"><b>${esc(d.weekday.slice(0, 3))}</b><span>${esc(new Date(d.date + "T12:00:00").getDate())}</span></div>
      <div><div class="name">${d.leftover ? "🍲 Rester: " : favs.has(d.recipe_id) ? "❤️ " : ""}${esc(d.name)}</div>
        <div class="meta">${off ? `<span>Fravalgt, købes ikke</span>` : `${d.leftover ? `<span>Ingen madlavning i dag</span>` : `<span>${timeText(d)}</span>`}
          ${kcalSlot(d.recipe_id)}
          ${d.moved ? `<span class="chip">Laves i dag</span>` : ""}
          ${eatsLeftovers(plan.dinners[i + 1]) ? `<span class="chip green">×2 Lav dobbelt</span>` : ""}
          ${!done && d.offers?.some((o) => o.store === shopStore()) ? `<span class="chip green">Tilbud</span>` : ""}
          ${!done && d.uses_leftovers?.length ? `<span class="chip green" title="${esc(d.uses_leftovers.join(", "))}">♻️ Genbrug</span>` : ""}
          ${d.freeze?.length ? `<span class="chip" title="${esc(d.freeze.join(", "))}">❄️ Frys</span>` : ""}`}</div>
        ${mp ? `<div class="mp">🥪 ${esc(mp.name)}</div>` : ""}
        ${(plan.extras || []).filter((e) => e.date === d.date).map((e) => `<button class="extra" data-action="open-extra" data-id="${esc(e.id)}">${extraEmoji(e)} ${esc(e.name)} <span aria-hidden="true">›</span></button>`).join("")}</div>
      ${pill(d.protein)}${box}${note}
    </div>`;
  });

  $("#main").innerHTML = `
    <div class="week-head">
      <button class="icon-btn nav" data-action="week-step" data-d="-1" aria-label="Ugen før">‹</button>
      <div><h2>${weekTitle(plan)} ${periodChip(plan)}</h2>
      <p class="sub">${esc(fmtDate(plan.week_start))} til ${esc(fmtDate(lastDay(plan)))} · ${plan.dinners.some((d) => d.skipped && !d.had) ? `${plan.dinners.filter((d) => !d.skipped || d.had).length} af ` : ""}${plan.dinners.length} dage · ${portionsText(plan.portions)} · ${goodsKind(plan)}</p></div>
      <button class="icon-btn nav" data-action="week-step" data-d="1" aria-label="Ugen efter">›</button></div>
    ${weekOver(plan) ? "" : boughtOrdinary(plan) + conflictNote() + avoidedNote()}
    ${offersFrom(plan)}
    ${done ? "" : weekOver(plan) ? "" : cartMayHaveGluten() ? cartNote() : askNote()}
    ${state.offline ? `<div class="note">Ingen forbindelse. Viser den senest hentede plan.</div>` : ""}
    ${weekOver(plan) ? `<div class="note">Den her uge er slut. Du kan se den, men ikke ændre den.
      ${currentPeriod() && currentPeriod() !== plan ? `<a href="#" data-action="week-go" data-id="${esc(currentPeriod().id)}"><b>Gå til denne uge</b></a>` : ""}</div>` : ""}
    ${done ? "" : guideCard()}
    ${babyCard()}
    ${done ? "" : shareHint() + installHint()}
    ${tonight ? `<div class="card tap tonight" data-action="open-dinner" data-day="${todayIdx}">
      <div class="label">I aften</div><div class="name">${tonight.leftover ? "Rester: " : ""}${esc(tonight.name)}</div>
      <div class="meta">${tonight.leftover ? "Varm resterne fra i går" : `${timeText(tonight)} · ${portionsText(tonight.cook_portions)}`} ${kcalSlot(tonight.recipe_id)}</div>
      <div class="big-emo">${PROTEIN_EMOJI[tonight.protein] || "🍽️"}</div>
      ${eatsLeftovers(plan.dinners[todayIdx + 1]) ? `<div class="mp-note">Lav dobbelt: i morgen er der rester til aftensmaden.</div>`
        : tomorrowMp?.leftovers_from === tonight.recipe_id ? `<div class="mp-note">Lav ekstra: resten er madpakke i morgen.</div>` : ""}
    </div>` : ""}
    <div class="card days" style="padding:0">${rows.join("")}</div>
    ${done || weekOver(plan) || state.offline ? "" : `<button class="btn add-dish" data-action="find-dish">＋ Tilføj ret eller dessert</button>`}
    ${(plan.warnings || []).map((w) => `<div class="note">${esc(w)}</div>`).join("")}
    ${nextWeekCard(plan)}
    ${done ? `${purchaseNote(plan)}${weekOver(plan) || state.offline ? "" : `<details class="fold"><summary>Ret i planen</summary>
      <button class="btn add-dish" data-action="find-dish">＋ Tilføj ret eller dessert</button>
      <button class="btn ghost" data-action="new-plan">↻ Lav planen om</button></details>`}`
      : weekOver(plan) || state.offline ? "" : `<button class="btn ghost" data-action="new-plan">↻ Ikke tilfreds? Lav planen om</button>`}`;
  fillKcal(plan);
}

// Weeks -------------------------------------------------------------------------------------

// Every plan is kept. For one period (same first day) the newest plan counts.
function setPlans(plans) {
  const byStart = new Map();
  for (const p of plans) {
    const have = byStart.get(p.week_start);
    if (!have || p.created > have.created) byStart.set(p.week_start, p);
  }
  state.periods = [...byStart.values()].sort((a, b) => a.week_start.localeCompare(b.week_start));
}

// Half a year at a time: after some years, every plan is a lot to fetch each time the app opens.
const PERIODS = 26;

async function loadPlans() {
  const plans = await api(`/plans?periods=${PERIODS}`);
  setPlans(plans);
  state.olderPlans = plans.length === PERIODS;
}

async function loadOlderPlans() {
  const plans = await api(`/plans?periods=${PERIODS}&before=${state.periods[0].week_start}`);
  setPlans([...plans, ...state.periods]);
  state.olderPlans = plans.length === PERIODS;
}

async function stepWeek(n) {
  const monday = addDays(state.viewWeek || mondayOf(todayIso()), 7 * n);
  // A plan from before the oldest one we have can reach into this week.
  if (!state.offline && state.olderPlans && monday <= state.periods[0].week_start) await busy("Henter ældre uger…", loadOlderPlans);
  showWeek(monday);
}

function replacePlan(plan) {
  state.periods = (state.periods || []).map((p) => (p.week_start === plan.week_start ? plan : p));
  localStorage.setItem("madplan.plan", JSON.stringify(plan));
}

const currentPeriod = () => (state.periods || []).find((p) => p.week_start <= todayIso() && lastDay(p) >= todayIso()) || null;

// This week's plan; before it exists the next one; else the newest. So on Monday it moves on by itself.
function defaultPlan() {
  const today = todayIso();
  // This week, also when it has no plan yet: the arrows lead to the others.
  return currentPeriod() || planForWeek(mondayOf(today));
}

function weekTitle(plan) {
  const a = isoWeek(plan.week_start), b = isoWeek(lastDay(plan));
  return a === b ? `Uge ${a}` : `Uge ${a}–${b}`;
}

function periodChip(plan) {
  const today = todayIso();
  if (plan.week_start <= today && lastDay(plan) >= today) return `<span class="chip green">Nu</span>`;
  if (plan.week_start > today) return `<span class="chip">Kommende</span>`;
  return "";
}

// Any week can be shown, also one without a plan. ``monday`` is the week's Monday.
function mondayOf(iso) {
  const d = new Date(iso + "T12:00:00");
  return addDays(iso, -((d.getDay() + 6) % 7));
}

// The plan that covers (part of) the week, the one starting in it first.
function planForWeek(monday) {
  const sunday = addDays(monday, 6);
  return (state.periods || []).filter((p) => p.week_start <= sunday && lastDay(p) >= monday)
    .sort((a, b) => a.week_start.localeCompare(b.week_start))[0] || null;
}

function showWeek(monday) {
  state.viewWeek = monday;
  const plan = planForWeek(monday);
  if (plan) return goToPlan(plan.id, monday);
  state.plan = null;
  state.order = null;
  resetShop();
  render();
  window.scrollTo(0, 0);
}

function renderEmptyWeek(monday) {
  const today = todayIso();
  const sunday = addDays(monday, 6);
  const past = sunday < today;
  // The plan starts on Monday, or today when this week has begun. It never overlaps the next plan.
  const start = monday < today ? today : monday;
  const next = (state.periods || []).find((p) => p.week_start > start);
  const maxDays = next ? Math.round((new Date(next.week_start) - new Date(start)) / 864e5) : 14;
  const a = isoWeek(monday);
  $("#main").innerHTML = `
    <div class="week-head">
      <button class="icon-btn nav" data-action="week-step" data-d="-1" aria-label="Ugen før">‹</button>
      <div><h2>Uge ${a} ${monday <= today && sunday >= today ? `<span class="chip green">Nu</span>` : monday > today ? `<span class="chip">Kommende</span>` : ""}</h2>
      <p class="sub">${esc(fmtDate(monday))} til ${esc(fmtDate(sunday))}</p></div>
      <button class="icon-btn nav" data-action="week-step" data-d="1" aria-label="Ugen efter">›</button></div>
    <div class="hero" style="padding-top:24px"><div class="emo">${past ? "🗓️" : "🍽️"}</div>
      <h2>Ingen madplan ${past ? "for den uge" : "endnu"}</h2>
      <p class="sub">${past ? "Der blev ikke lavet en madplan for uge " + a + "." : "Lav en madplan for uge " + a + ". Den bruger det, der er til overs fra ugen før, hvis den er købt."}</p></div>
    ${past || state.offline ? "" : `<button class="btn primary" data-action="new-plan" data-start="${esc(start)}" data-max="${maxDays}">Lav madplan for uge ${a}</button>`}
    ${monday <= today && sunday >= today ? "" : `<div class="spacer"></div><button class="btn ghost" data-action="week-today">Gå til denne uge</button>`}`;
}

function goToPlan(id, monday = null) {
  const plan = state.periods.find((p) => p.id === id);
  if (!plan) return;
  state.viewWeek = monday || mondayOf(plan.week_start < todayIso() && lastDay(plan) >= todayIso() ? todayIso() : plan.week_start);
  state.plan = plan;
  state.order = null;
  resetShop();
  localStorage.setItem("madplan.plan", JSON.stringify(plan));
  loadOrder().then(() => { renderCta(); return cartIsFresh() ? null : checkCart(); }).catch(() => {});
  render();
  window.scrollTo(0, 0);
}

const nextStart = (plan) => addDays(lastDay(plan), 1);

function weeksSheet() {
  const today = todayIso();
  const last = state.periods.at(-1);
  const rows = [...state.periods].reverse().map((p) => `
    <div class="line tap week-line ${p.id === state.plan?.id ? "sel" : ""}" data-action="week-go" data-id="${esc(p.id)}">
      <div><b>${weekTitle(p)}</b> ${periodChip(p)}
        <div class="p">${esc(fmtDate(p.week_start))} til ${esc(fmtDate(lastDay(p)))} · ${p.dinners.length} dage</div></div>
      <div>${p.purchase ? `<span class="chip green">✓ Købt</span>` : p.week_start > today ? "" : lastDay(p) < today ? `<span class="chip">Ikke købt</span>` : ""}</div>
    </div>`).join("");
  openSheet(`
    <h2>Uger</h2>
    <p class="muted" style="margin-top:0">Alle jeres madplaner. Appen viser selv denne uge, og skifter om mandagen.</p>
    ${last && last.week_start <= today && !state.offline ? `<button class="btn primary" data-action="new-plan" data-start="${esc(nextStart(last))}">＋ Lav madplan for næste uge</button><div class="spacer"></div>` : ""}
    <div class="card" style="padding:0 16px">${rows}</div>
    ${state.olderPlans && !state.offline ? `<div class="spacer"></div><button class="btn ghost" data-action="older-weeks">Vis ældre uger</button>` : ""}`);
}

function nextWeekCard(plan) {
  if (state.offline || plan !== state.periods.at(-1) || weekOver(plan)) return "";
  return `<div class="card tap next-week" data-action="new-plan" data-start="${esc(nextStart(plan))}">
    <div><b>📅 Næste uge</b><div class="muted small">Lav madplanen på forhånd. Den bruger det, der er til overs fra denne uge.</div></div>
    <span class="chev">›</span></div>`;
}

/** The cart and the purchase, as one card in the same style wherever it is shown. ``actions``: the
    first is the one that matters most. */
function cartCard({ store, title = storeName(store), chip = "", text = "", more = "", actions = [] }) {
  return `<div class="card cart-card">
    <div class="cart-head"><span class="cart-icon" aria-hidden="true">🛒</span>
      <div><b>${esc(title)}</b>${text ? `<div class="muted small">${text}</div>` : ""}</div>${chip}</div>
    ${more ? `<p class="muted small cart-more">${more}</p>` : ""}
    ${actions.length ? `<div class="cart-actions">${actions.join("")}</div>` : ""}</div>`;
}
const cartAct = (action, store, text, cls = "") => `<button class="btn small ${cls}" data-action="${action}" data-store="${esc(store)}">${text}</button>`;

/** Which store's offers the dishes were chosen from, and that they no longer fit when they shop elsewhere. */
function offersFrom(plan) {
  const from = plan.offers_store;
  if (!from || plan.purchase || weekOver(plan)) return "";
  const now = shopStore();
  if (now === from) return `<p class="muted small offers-from">🏷️ Valgt ud fra tilbud hos <b>${esc(storeName(from))}</b></p>`;
  return `<div class="note offers-from">🏷️ Retterne passer til tilbud hos <b>${esc(storeName(from))}</b>, men I handler hos <b>${esc(storeName(now))}</b>.
    ${state.offline ? "" : `<a href="#" data-action="new-plan"><b>Lav planen om</b></a>`}</div>`;
}

/** Filled with ordinary goods before somebody here had to avoid gluten: that must be seen everywhere. */
const cartMayHaveGluten = () => { const done = savedCheckout(); return !!done?.outdated && done.ordinary && !ordinary(); };

function purchaseNote(plan) {
  if (plan.purchase) {
    return cartCard({
      store: plan.purchase.store, chip: `<span class="chip green">✓ Købt</span>`,
      text: plan.purchase.auto ? "Fundet i jeres ordrer" : "",
      actions: weekOver(plan) ? [] : [cartAct("not-bought", plan.purchase.store, "Fortryd")],
    });
  }
  return weekOver(plan) ? "" : cartNote();
}

// The real cart ------------------------------------------------------------------------------
// The server remembers that the app filled a cart, but only the store knows what is in it now.

const CART_FRESH = 60000; // ms a look in the store's cart counts
let cartLook = null; // the look that is running

/** What we last saw in the store's cart for this plan, or null: not looked yet. */
function seenCart() {
  const done = savedCheckout();
  const c = state.cart;
  return done && c && c.plan === state.plan.id && c.store === done.store && c.filled_at === done.filled_at ? c : null;
}
const cartIsFresh = () => { const c = seenCart(); return !!c && c.status !== "unknown" && Date.now() - c.at < CART_FRESH; };

/** Look in the store's cart (read only) and in the orders: still filled, paid, or gone? */
function checkCart() {
  const plan = state.plan;
  const done = savedCheckout();
  if (!plan || plan.purchase || !done || state.offline || weekOver(plan)) return Promise.resolve();
  if (cartLook?.plan === plan.id && cartLook.filled_at === done.filled_at) return cartLook.promise;
  const look = { plan: plan.id, filled_at: done.filled_at };
  look.promise = (async () => {
    let seen = { status: "unknown", missing: [] };
    try {
      seen = await api(`/plans/${plan.id}/checkout/check`, { method: "POST", unlocked: true });
      if (seen.status === "bought") {
        const fresh = await api(`/plans/${plan.id}`);
        replacePlan(fresh);
        if (state.plan?.id === fresh.id) state.plan = fresh;
        toast("✓ Købet er fundet i jeres ordrer");
      } else if (seen.plan_changed) { // not paid, so the days that passed are out of the plan
        const fresh = await api(`/plans/${plan.id}`);
        if (state.plan?.id === fresh.id) await planChanged(fresh);
        else replacePlan(fresh);
      }
    } catch { /* shown as not checked */ }
    const before = seenCart();
    state.cart = { ...seen, plan: plan.id, store: done.store, filled_at: done.filled_at, at: Date.now() };
    if (cartLook === look) cartLook = null;
    if (state.plan?.id !== plan.id) return;
    if (seen.plan_changed) return ["uge", "indkob"].includes(state.tab) ? render() : renderCta();
    renderCta();
    const same = (c) => JSON.stringify([c?.status, c?.missing, c?.short]);
    if (seen.prices_changed) { // something is sold out: it is not in the app's cart any more either
      state.comparisonLoaded = false;
      await loadComparison();
      if (state.plan?.id !== plan.id) return;
      renderCta();
    }
    if (seen.status !== "bought" && same(before) === same(seen)) return; // do not redraw for nothing
    if (state.tab === "uge") renderWeek();
    if (state.tab === "indkob" && state.comparisonLoaded) renderShop();
  })();
  cartLook = look;
  return look.promise;
}
document.addEventListener("visibilitychange", () => { // back from the store's page: paid?
  if (document.visibilityState === "visible" && savedCheckout() && !cartIsFresh()) checkCart();
});

/** What a store's cart holds, as we last saw it: {count, own, total}. Null: not known. */
function cartHolds(store) {
  const c = savedCheckout()?.store === store ? seenCart() : state.carts[store];
  return c && c.status !== "unknown" && c.count !== undefined ? c : null;
}

/** Look (read only) in the carts the app has not filled for this plan: there may be goods they put
    there themselves. Those are theirs: we say so in one line and leave them alone. */
let cartsLook = null;
function lookInCarts() {
  if (cartsLook || state.offline || !hasStoreLogin() || (isGuest() && !Vault.current())) return;
  const old = state.profile.stores.filter((s) => canFill(s) && s !== savedCheckout()?.store
    && !(Date.now() - state.carts[s]?.at < CART_FRESH));
  if (!old.length) return;
  cartsLook = Promise.all(old.map(async (s) => {
    let seen = {}; // could not be read: say nothing about it
    try {
      const cart = await api(`/carts/${s}`, { unlocked: true });
      seen = { count: packs(cart.lines), own: cart.own, total: cart.total };
    } catch { /* shown as unknown */ }
    state.carts[s] = { ...seen, at: Date.now() };
  })).finally(() => {
    cartsLook = null;
    if (state.tab === "indkob" && (!state.plan || state.comparisonLoaded)) renderShop();
  });
}
document.addEventListener("visibilitychange", () => { // they may have been at the store
  if (document.visibilityState !== "visible" || !state.profile) return;
  state.carts = {};
  if (state.tab === "indkob") lookInCarts();
});

const inCartText = (c) => `${plural(c.count)}${c.total ? ` · ${esc(kr(c.total))}` : ""}`;

/** "Hindbær, Mælk (kun 1)": what the store's own cart says it cannot deliver. */
const shortText = (lines) => lines.map((l) => calm(l.name) + (l.left ? ` (kun ${l.left})` : "")).join(", ");

/** The cart the app has filled for this plan. */
function cartNote() {
  const done = savedCheckout();
  if (state.plan.purchase) return "";
  if (!done) return askNote();
  if (askState() === "ask" && seenCart()?.status === "empty") return askNote();
  const { store } = done;
  const c = seenCart();
  const own = c?.count && c.status !== "empty" && c.own.length
    ? `${plural(c.own.length)} har I selv lagt i.${ordinary() ? "" : ` ${c.own.length === 1 ? "Den" : "De"} er ikke tjekket for gluten.`}` : "";
  const card = (chip, text, ...actions) => cartCard({ store, title: `Kurven hos ${storeName(store)}`, chip, text, more: own, actions: actions.filter(Boolean) }) + askNote();
  const yellow = (t) => `<span class="chip yellow">${t}</span>`;
  if (state.offline) return card("", "Kurven kan ikke ses uden forbindelse.");
  // The big button at the bottom of Indkøb already does the main thing for the chosen store.
  const below = state.tab === "indkob" && selectedStore() === store;
  const refill = (text) => (below ? "" : cartAct("refill", store, text, "primary"));
  if (!c) return card("", "Ser i kurven…");
  if (c.status === "empty" && c.count) { // they use the cart for something else now
    return card("", `${inCartText(c)} i kurven, men ikke madplanens. Appen lader varerne ligge.`);
  }
  if (cartMayHaveGluten()) return card(yellow("Kan have gluten"), `<b>Kurven er fyldt med almindelige varer.</b> Betal ikke, før I har fyldt den igen.`, refill("Fyld igen"));
  if (done.outdated) return card(yellow("Ændret"), `Noget er ændret, siden kurven blev fyldt.`, refill("Fyld igen"));
  if (c.status === "empty") {
    return card(yellow("Tom"), "Madplanens varer ligger ikke i den mere.", refill("Fyld igen"), cartAct("empty-show", store, "Nulstil"));
  }
  if (goodsOutdated()) return card(yellow("Ændret"), `Daglivarerne er ændret, siden kurven blev fyldt.`, refill("Opdater kurven"));
  if (c.status === "partial") {
    return card(yellow(`${c.missing.length} mangler`), `Ikke i kurven: ${esc(c.missing.slice(0, 5).join(", "))}${c.missing.length > 5 ? " m.fl." : ""}.`,
      below ? cartAct("refill", store, "Fyld igen") : refill("Fyld igen"));
  }
  if (c.status === "unknown") {
    return card(yellow("Ikke tjekket"), "Butikken svarer ikke lige nu. Se kurven efter, før I betaler.", cartAct("cart-check", store, "Prøv igen", "primary"));
  }
  if (c.short?.length) {
    return card(yellow("Udsolgt"), `${esc(shortText(c.short))}. Vælg en anden, og fyld kurven igen.`, below ? "" : cartAct("refill", store, "Fyld igen"));
  }
  const pay = below ? "" : `<a class="btn small primary" data-action="pay" href="${esc(storeUrl(store, done.url))}" target="_blank" rel="noopener noreferrer">Gå til betaling</a>`;
  const account = storeAccount(store);
  return card(`<span class="chip green">Klar</span>`, `${inCartText(c)} i kurven${account ? ` på kontoen ${esc(account)}` : ""}.`, pay);
}

// To the store and back --------------------------------------------------------------------
// The plan remembers that the household went to a store to pay (plan.sent). Back again, the app
// looks in the cart and the orders. Can it not tell, it asks: it never guesses that something was
// bought. This is the only place they say it themselves. Looking in a cart is not going to pay.

const SENT_KEY = "madplan.sent"; // which phone went, so only that one is asked at once
const ASK_OTHERS = 10 * 60 * 1000; // the others in the household, who cannot know when they are back
const ASK_AGAIN = 60 * 60 * 1000;
function sentTo() {
  try { return JSON.parse(localStorage.getItem(SENT_KEY) || "null"); } catch { return null; }
}
const forgetSent = () => localStorage.removeItem(SENT_KEY);
const keepSent = (change) => localStorage.setItem(SENT_KEY, JSON.stringify({ ...sentTo(), ...change }));

/** ``again``: a cart was filled just now, so an earlier "ikke endnu" no longer counts. */
async function rememberSent(store, again = false) {
  const { plan } = state;
  if (plan.purchase) return;
  const old = plan.sent;
  // From link to link while they shop at REMA: it is still the same trip.
  const known = !again && old?.store === store && (!old.later || Date.now() - Date.parse(old.later) < ASK_AGAIN);
  keepSent({ plan: plan.id, store, back: false, saved: known });
  if (known) return;
  plan.sent = { store, at: new Date().toISOString(), later: null };
  try {
    await api(`/plans/${plan.id}/sent`, { method: "PUT", body: { store }, keepalive: true, timeout: 5000 });
    keepSent({ saved: true });
  } catch { /* sent again when they are back */ }
}
/** The plan they went to pay for, while the answer still matters. */
function sentPlan() {
  const plan = state.periods.find((p) => p.id === sentTo()?.plan);
  return plan && !plan.purchase && !weekOver(plan) ? plan : null;
}

/** The app filled this cart and can look in it, and in the orders. */
const canSee = (store) => hasStoreLogin() && canFill(store) && savedCheckout()?.store === store;

/** "ask": we cannot tell whether they bought. "later": they said not yet, today. Else "". */
function askState() {
  const { plan } = state;
  const sent = plan?.sent;
  if (!sent || plan.purchase || weekOver(plan) || state.offline) return "";
  const mine = sentTo();
  if (mine?.plan === plan.id ? !mine.back : Date.now() - Date.parse(sent.at) < ASK_OTHERS) return "";
  // Still in the cart: not paid. Not looked yet: wait.
  if (canSee(sent.store) && !["empty", "unknown"].includes(seenCart()?.status)) return "";
  return sent.later && new Date(sent.later).toDateString() === new Date().toDateString() ? "later" : "ask";
}

/** The store's own address, whatever link we were given: only https and only that store. */
function storeUrl(store, url) {
  const home = STORE_URLS[store];
  try {
    const u = new URL(url);
    const domain = new URL(home).hostname.split(".").slice(-2).join(".");
    if (u.protocol === "https:" && (u.hostname === domain || u.hostname.endsWith("." + domain))) return u.href;
  } catch { /* no link, or a strange one */ }
  return home;
}
/** The stores' own cart pages. REMA 1000 has none, only the cart on its front page. */
const CART_URLS = { nemlig: "https://www.nemlig.com/kurv", bilkatogo: "https://www.bilkatogo.dk/kurv", rema1000: STORE_URLS.rema1000 };
/** Only to look: it chooses no store, puts nothing in the cart, and we do not ask if they bought (no data-leave). */
const cartLink = (store) => `<a class="cart-link" data-cart-link="${esc(store)}" href="${CART_URLS[store]}" target="_blank" rel="noopener noreferrer"
  aria-label="Åbn ${store === "rema1000" ? "REMA 1000" : `kurven hos ${esc(storeName(store))}`} i et nyt vindue"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg></a>`;
const storeLink = (store, url, text) => `<a class="btn primary" data-leave="${esc(store)}" href="${esc(storeUrl(store, url))}" target="_blank" rel="noopener noreferrer">${text}</a>`;

let lookedBack = 0;
async function backFromStore() {
  const sent = sentTo();
  if (!sent || !state.profile || state.offline || document.visibilityState !== "visible") return;
  const plan = sentPlan();
  if (!plan) return state.periods.length ? forgetSent() : undefined;
  if (state.plan?.id !== plan.id || Date.now() - lookedBack < 3000) return;
  lookedBack = Date.now();
  if (!sent.saved) await rememberSent(sent.store, true);
  keepSent({ back: true });
  await loadOrder();
  const seen = canSee(sent.store);
  if (seen) await checkCart();
  if (state.plan?.id !== plan.id) return;
  if (state.plan.purchase) forgetSent();
  if (seen && $("#sheet-body [data-leave]")) closeSheet(); // a list they shop from stays open
  if (!["uge", "indkob"].includes(state.tab)) return;
  render();
  if (seen && !sent.back && askState() === "ask") window.scrollTo(0, 0);
}
document.addEventListener("visibilitychange", () => backFromStore().catch(() => {}));
for (const type of ["pageshow", "focus"]) window.addEventListener(type, () => backFromStore().catch(() => {}));

/** The question stays on the page. After "ikke endnu" only a small button is left, in Indkøb. */
function askNote() {
  const how = askState();
  if (!how) return "";
  const { store } = state.plan.sent;
  if (how === "later") return state.tab === "indkob" ? `<div class="cart-actions" style="margin-bottom:10px">${cartAct("bought", store, `✓ Bekræft køb hos ${esc(storeName(store))}`)}</div>` : "";
  return cartCard({
    store, title: `Har I købt hos ${storeName(store)}?`, text: "Appen kan ikke selv se bestillingen.",
    actions: [cartAct("bought", store, "✓ Bekræft køb", "primary"), cartAct("sent-no", store, "Ikke endnu")],
  });
}

async function notBoughtYet() {
  const { plan } = state;
  const fresh = await busy("Gemmer…", () => api(`/plans/${plan.id}/sent`, { method: "PUT", body: { later: true } }));
  replacePlan(fresh);
  if (state.plan?.id === fresh.id) state.plan = fresh;
  render();
}

async function markBought(id, on, store = null) {
  const fresh = await api(`/plans/${id}/purchase`, on ? { method: "PUT", body: { ...(store && { store }) } } : { method: "DELETE" });
  replacePlan(fresh);
  if (state.plan?.id === id) state.plan = fresh;
  if (sentTo()?.plan === id) forgetSent();
  if (!on) { state.cart = null; checkCart(); }
  closeSheet();
  toast(on ? "✓ Markeret som købt" : "Ikke længere markeret som købt");
  render();
}

// When the app stays open over midnight: the day that passed may be out of the plan now, and
// into Monday, move on to the new week.
let shownDay = todayIso();
document.addEventListener("visibilitychange", async () => {
  if (document.visibilityState !== "visible" || todayIso() === shownDay) return;
  shownDay = todayIso();
  if (state.profile && !state.offline) await loadPlans().catch(() => {});
  showWeek(mondayOf(shownDay));
});

function shareHint() {
  if (state.passkeyCount !== 1 || localStorage.getItem("madplan.hideShare")) return "";
  return `<div class="card" style="display:flex;gap:12px;align-items:center">
    <div style="font-size:30px">👫</div>
    <div style="flex:1"><b>Del madplanen med din partner</b>
      <div class="muted small">Så ser I den samme plan og indkøbsliste på hver jeres telefon.</div>
      <div class="row" style="margin-top:8px;justify-content:flex-start">
        <button class="btn small primary" style="flex:none" data-action="invite">Del nu</button>
        <button class="btn small" style="flex:none" data-action="hide-share">Senere</button></div></div></div>`;
}

function portionsText(p) {
  const n = Math.ceil(Math.round(p * 100) / 100); // never a part of a portion
  return `${n} ${n === 1 ? "portion" : "portioner"}`;
}

function newPlanSheet(start = null, maxDays = null) {
  if (!start && !state.plan && state.viewWeek && state.periods.length) {
    start = state.viewWeek < todayIso() ? todayIso() : state.viewWeek; // the week on screen
  }
  state.npStart = start;
  state.npMax = Math.max(1, Math.min(14, maxDays || 14));
  const anyMadpakke = (state.profile?.members || []).some((m) => m.madpakke) || (state.plan?.madpakker || []).length > 0;
  const r = state.profile?.rules || {};
  const plan = !start && state.plan && !weekOver(state.plan) ? state.plan : null;
  const prev = start ? state.periods.filter((p) => p.week_start < start).at(-1) : null;
  openSheet(`
    <h2>${start ? `Madplan fra ${esc(fmtDate(start, { weekday: "long", day: "numeric", month: "short" }))}` : plan ? "Lav planen om" : "Ny madplan"}</h2>
    ${prev?.sent && !prev.purchase && (prev.left_after || []).length ? `<div class="note">Ugen før er ikke markeret som købt, så det, der er til overs derfra, bliver ikke regnet med.
      <a href="#" data-action="bought" data-id="${esc(prev.id)}" data-reopen="1"><b>✓ Bekræft køb</b></a></div>` : ""}
    ${prev?.purchase && (prev.left_after || []).length ? `<div class="note green">♻️ Planen bruger det, der er til overs fra ugen før.</div>` : ""}
    ${plan ? `<p class="muted" style="margin-top:0">Alle dage, der er tilbage, får nye retter. Fravalgte dage bliver ved med at være fravalgte.</p>`
      : `<p class="muted" style="margin-top:0">Vi henter ugens tilbud og laver ${ordinary() ? "" : "glutenfri "}aftensmåltider til det antal dage, I vælger.</p>`}
    ${(state.profile?.stores || []).length > 1 ? choices("np-store", "Foretrukken butik", state.profile.stores.map((s) => [s, storeName(s)]), shopStore()) : ""}
    <label class="toggle"><span>Madpakker på hverdage<small>Rester fra aftensmaden eller ${ordinary() ? "" : "glutenfrit "}rugbrød.</small></span>
      <input type="checkbox" id="np-madpakke" ${anyMadpakke ? "checked" : ""}></label>
    <label class="toggle"><span>Kun retter med tilbud<small>Kød, fisk eller bælgfrugter skal være på tilbud.</small></span>
      <input type="checkbox" id="np-offers" ${r.offers_only !== false ? "checked" : ""}></label>
    <label class="toggle"><span>Nem mad<small>Mere købes færdigt eller skåret, hvor retten har en nem udgave.</small></span>
      <input type="checkbox" id="np-easy" ${r.easy ?? state.plan?.easy ? "checked" : ""}></label>
    <label class="toggle"><span>Retter efter årstiden<small>F.eks. gryderetter om vinteren og salater om sommeren.</small></span>
      <input type="checkbox" id="np-season" ${r.seasonal !== false ? "checked" : ""}></label>
    <div class="stepper"><span>Antal dage<small class="muted" style="display:block;font-size:13px">Flere dage: mere af pakkerne bliver brugt.</small></span>
      <div class="ctl"><button data-action="np-days" data-d="-1" aria-label="Færre">−</button><b id="np-days">${Math.min(state.npMax, r.plan_days || 7)}</b>
      <button data-action="np-days" data-d="1" aria-label="Flere">+</button></div></div>
    <div class="stepper"><span>Rester til dagen efter<small class="muted" style="display:block;font-size:13px">Så mange gange laves der dobbelt, så næste aften er rester.</small></span>
      <div class="ctl"><button data-action="np-step" data-target="np-leftovers" data-d="-1" data-max="7" aria-label="Færre">−</button><b id="np-leftovers">${r.leftover_dinners || 0}</b>
      <button data-action="np-step" data-target="np-leftovers" data-d="1" data-max="7" aria-label="Flere">+</button></div></div>
    <div class="stepper"><span>Dage med rugbrød<small class="muted" style="display:block;font-size:13px">${ordinary() ? "Rugbrød" : "Glutenfrit rugbrød"} med pålæg i stedet for varm mad. Helst pålæg på tilbud.</small></span>
      <div class="ctl"><button data-action="np-step" data-target="np-rye" data-d="-1" aria-label="Færre">−</button><b id="np-rye">${Math.min(state.npMax, r.plan_days || 7, r.rye_dinners || 0)}</b>
      <button data-action="np-step" data-target="np-rye" data-d="1" aria-label="Flere">+</button></div></div>
    <div class="stepper"><span>Dage med færdigret<small class="muted" style="display:block;font-size:13px">Skal kun varmes. Helst på tilbud.</small></span>
      <div class="ctl"><button data-action="np-step" data-target="np-ready" data-d="-1" aria-label="Færre">−</button><b id="np-ready">${Math.min(state.npMax, r.plan_days || 7, r.ready_dinners || 0)}</b>
      <button data-action="np-step" data-target="np-ready" data-d="1" aria-label="Flere">+</button></div></div>
    <div class="spacer"></div>
    <button class="btn primary" data-action="make-plan">Lav ny madplan</button>`);
}

async function makePlan() {
  const madpakke = $("#np-madpakke").checked;
  const offersOnly = $("#np-offers").checked;
  const seasonal = $("#np-season").checked;
  const easy = $("#np-easy").checked;
  const days = Number($("#np-days").textContent) || 7;
  const leftoverDinners = Math.min(Math.floor(days / 2), Number($("#np-leftovers").textContent) || 0);
  const rye = Math.min(days, Number($("#np-rye").textContent) || 0);
  const ready = Math.min(days, Number($("#np-ready").textContent) || 0);
  const store = $("input[name=np-store]:checked")?.value;
  const start = state.npStart;
  const old = !start && state.plan && !weekOver(state.plan) ? state.plan : null;
  const avoid = old ? old.dinners.map((d) => d.recipe_id) : [];
  closeSheet();
  await busy("Laver planen ud fra ugens tilbud…", async () => {
    if (store) state.profile.home_store = store;
    const r = state.profile?.rules;
    if (r && (r.offers_only !== offersOnly || (r.seasonal !== false) !== seasonal || r.plan_days !== days || (r.leftover_dinners || 0) !== leftoverDinners || (r.rye_dinners || 0) !== rye || (r.ready_dinners || 0) !== ready || (r.easy ?? false) !== easy)) {
      r.offers_only = offersOnly;
      r.seasonal = seasonal;
      r.plan_days = days;
      r.leftover_dinners = leftoverDinners;
      r.rye_dinners = rye;
      r.ready_dinners = ready;
      r.easy = easy;
    }
    if (!(await saveProfile())) throw new Error("Indstillingerne kunne ikke gemmes. Prøv igen.");
    const body = { madpakke, avoid, days, leftover_dinners: leftoverDinners, rye_dinners: rye, ready_dinners: ready, easy, ...(store ? { store } : {}) };
    if (old) body.week_start = old.week_start;
    if (start) body.week_start = start;
    // Null: this phone shows none. Then a plan somebody else just made is not replaced unseen.
    if (body.week_start) body.replaces = state.periods.find((p) => p.week_start === body.week_start)?.id ?? null;
    state.plan = await api("/plans", { method: "POST", body, again: true });
    await loadPlans();
    localStorage.setItem("madplan.plan", JSON.stringify(state.plan));
    resetShop();
  });
  toast("Ny madplan klar");
  show("uge");
}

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
  return {
    pic: p ? productPic(dishGoods.store, p, goodsIcon(i.name), "s") : goodsIcon(i.name, "", "s"),
    text: `${basis ? "" : glutenChip(i)}${productLine(line)}${o ? `<small class="made">${esc(calm(o.product))}</small>` : ""}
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
  return `
    ${loose.length ? `<h3>${steps.length ? "Øvrige ingredienser" : "Ingredienser"}</h3><ul class="cook-ing">${loose.map((i) => row(i.name, -1)).join("")}</ul>` : ""}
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
    }).join("")}</ol>`;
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
  const row = (i) => {
    if (without(i)) return `<li class="without"><span>${goodsIcon(i.name, "", "s")}<s>${esc(i.name)}</s> <span class="chip yellow">udelades</span></span><span class="muted ing-side">købes ikke</span></li>`;
    if (!bought) return `<li data-action="tick"><span>${goodsIcon(i.name, "", "s")}${esc(i.name)}${chips(i)}</span><span class="muted ing-side">${esc(amount(i))}${ingredientKcal(recipe.nutrition, i.name)}</span></li>`;
    const b = buyRow(i, offers, recipe.id, change);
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
    ${optionsHtml(recipe)}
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
      ${state.offline || d.had ? "" : `<div class="spacer"></div>
        <button class="btn" data-action="leftovers" data-day="${day - 1}" data-on="0">🔀 Lav en ny ret i stedet</button>`}`);
  }
  const canChange = !state.offline && !d.had && !weekOver(state.plan);
  const boughtIt = !!state.plan.purchase; // then the food comes first, and changing it is folded away
  openSheet(`
    <h2>${esc(d.name)}</h2>
    <p class="muted" style="margin-top:0">${when} · ${timeText(d)}</p>
    ${/^Har /.test(d.reason || "") ? `<div class="note">${esc(d.reason)}</div>` : ""}
    ${boughtIt ? "" : tasteHtml(day)}
    ${recipe ? `<div id="recipe-body"></div>${doubled ? reheat : ""}` : `<p class="muted">Opskriften kan ikke hentes lige nu.</p>`}
    ${boughtIt ? tasteHtml(day) : ""}
    ${boughtIt && (canChange || next) ? `<details class="fold"><summary>Skift eller del retten</summary>` : ""}
    ${canChange ? `<h3>Skift retten</h3>
    <div class="sheet-actions">
      ${isRye(d) ? `<button class="btn" data-action="swap" data-day="${day}">🔀 Andet pålæg</button>` : ""}
      <button class="btn" data-action="choose" data-day="${day}">${isRye(d) ? "📖 Vælg ret" : "🔀 Byt"}</button>
    </div>
    <div class="sheet-actions">
      <button class="btn" data-action="swap" data-day="${day}" data-rye="${isRye(d) ? "0" : "1"}">${isRye(d) ? "🍲 Varm mad i stedet" : "🍞 Rugbrød i stedet"}</button>
      <button class="btn" data-action="ready" data-day="${day}">${isReady(d) ? "🍕 Anden færdigret" : "🍕 Færdigret i stedet"}</button>
    </div>` : ""}
    ${next && !next.skipped && !d.had && !state.offline && !isRye(d) && !isReady(d) ? `<label class="toggle"><span>🍲 Lav dobbelt til i morgen${!doubled && !recipeKeeps(recipe) ? "<small>Retten er bedst frisk</small>" : ""}</span>
      <input type="checkbox" data-action="leftovers" data-day="${day}" data-on="${doubled ? "0" : "1"}" ${doubled ? "checked" : ""}></label>` : ""}
    ${boughtIt && (canChange || next) ? `</details>` : ""}`);
  if (!recipe) return;
  dishOpen = () => openDinner(day);
  putRecipe(() => {
    const now = state.plan.dinners[day];
    const more = now.cook_portions - now.portions;
    const to = [doubled && "aftensmad i morgen", mp && `madpakke ${mp.weekday}`].filter(Boolean).join(" og ");
    return recipeHtml(recipe, now.cook_portions, {
      offers: now.offers || [], rest: now.uses_leftovers || [], freeze: now.freeze || [],
      change: canChange && !state.plan.purchase, pick: canChange ? `data-day="${day}"` : "", note: more > 0 && to ? `Heraf ${portionsText(more)} til ${esc(to)}` : "",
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
function tasteHtml(day) {
  const d = state.plan.dinners[day];
  if (state.offline || !state.profile || isRye(d) || isReady(d)) return "";
  return `<div class="sheet-actions taste" role="group" aria-label="Hvad synes I om retten?">${TASTE.map(([key, label]) => {
    const on = (state.profile[key] || []).includes(d.recipe_id);
    return `<button class="btn ${on ? "on" : ""}" data-action="taste" data-day="${day}" data-list="${key}" aria-pressed="${on}">${label}</button>`;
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

// Tilbud ------------------------------------------------------------------------------------

// The server keeps the offers and fetches new ones in the background, so it always answers at once
// (wait=false) with what it has. We ask when the app opens, and look again while a store is slow.
const offers = {
  job: null, // the question that is on its way ...
  jobKey: null, // ... and what it was asked for
  at: 0, // when we last asked
  stores: {}, // {store: {updated, updating, error}}
  marks: "", // changes when the server has new offers
  timer: 0,
  until: 0, // stop looking for new ones then
};
const FIRST_OFFERS = 10;
const OFFERS_LOOK = 3000; // ms between two looks while a store is being fetched
const OFFERS_GIVE_UP = 6 * 60e3;
const OFFERS_SOON = 60e3; // opening the tab asks again after this
const OFFERS_LATER = 10 * 60e3; // coming back to the app asks again after this

/** What the offers depend on in the settings: all but what surely does not matter. */
function offersProfile() {
  const { household_name, guide_step, likes, wishes, favourite_recipes, excluded_recipes, rules, ...rest } = state.savedProfile || {};
  return JSON.stringify(rest);
}
// The plan's dishes decide what is at the top, so another plan or a swapped dish asks again. So does
// another allergy: offers rated for the old settings are never shown.
const offersKey = () => `${state.plan ? `${state.plan.id}:${(state.plan.dinners || []).map((d) => d.recipe_id).join()}` : ""}|${offersProfile()}`;
const offersReady = () => !!state.offers && state.offersKey === offersKey();
const offersUpdating = () => Object.values(offers.stores).some((s) => s.updating);

function forgetOffers() {
  state.offers = null;
  state.offersError = null;
  state.homeOffers = null;
  offers.job = offers.jobKey = null; // an answer on its way was made for the old settings
  offers.at = 0;
}

/** Get the offers before anyone asks for them. Never awaited: the app is used meanwhile. */
function preloadOffers() {
  if (!state.me || state.offline || guide.kind || document.hidden) return;
  loadOffers().catch(() => {});
}
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && state.offers && Date.now() - offers.at > OFFERS_LATER) preloadOffers();
});

/** Ask for the food. Two who ask for the same at once share the answer. */
async function loadOffers(refresh = false) {
  await (profileDirty() ? saveProfile() : saving); // the server must know the newest allergies
  const key = offersKey();
  if (offers.job && offers.jobKey === key && !refresh) return offers.job;
  offers.jobKey = key;
  const job = offers.job = fetchOffers(key, refresh).finally(() => { if (offers.job === job) offers.job = null; });
  return job;
}

async function fetchOffers(key, refresh) {
  const query = new URLSearchParams({ wait: "false" });
  if (state.plan) query.set("plan_id", state.plan.id);
  if (refresh) query.set("refresh", "true");
  const current = () => offers.jobKey === key && offersKey() === key;
  let res;
  try {
    res = await api(`/offers/tab?${query}`);
  } catch (err) {
    if (err.status === 401 || !current()) return;
    if (!offersReady()) Object.assign(state, { offers: [], homeOffers: null, offersKey: key });
    state.offersError = err.message;
    offers.at = 0; // ask again the next time the tab is opened
    return drawOffers();
  }
  if (!current()) return;
  if (state.offersKey !== key) state.homeOffers = null;
  Object.assign(state, { offers: res.offers, offersError: null, offersKey: key });
  offers.at = Date.now();
  setOfferStatus(res);
  drawOffers();
  loadHomeOffers(key).then(watchOffers); // not awaited: the food never waits for it
}

/** Soap, toilet paper ... */
async function loadHomeOffers(key) {
  let res;
  try {
    res = await api("/offers/household?wait=false");
  } catch {
    res = { offers: state.homeOffers || [], errors: ["failed"] };
  }
  if (offersKey() !== key || !state.offers) return;
  state.homeOffers = res.offers;
  state.homeOffersError = !!res.errors?.length;
  drawOffers();
}

function setOfferStatus({ stores, marks }) {
  offers.stores = stores;
  const now = JSON.stringify(marks);
  if (now === offers.marks) return false;
  offers.marks = now;
  if (state.tab === "indkob" && $("#goods")) loadGoodsOffers();
  return true;
}

/** While a store is being fetched: look for its offers now and then. */
function watchOffers() {
  clearTimeout(offers.timer);
  if (!offersUpdating()) return void (offers.until = 0);
  offers.until ||= Date.now() + OFFERS_GIVE_UP;
  if (Date.now() > offers.until) {
    offers.until = 0;
    Object.values(offers.stores).forEach((s) => { s.updating = false; });
    return drawOffers();
  }
  offers.timer = setTimeout(async () => {
    if (document.hidden || !state.offers) return watchOffers();
    let res;
    try { res = await api("/offers/status"); } catch (err) { return err.status === 401 ? undefined : watchOffers(); }
    if (setOfferStatus(res)) loadOffers().catch(() => {}); // it goes on looking when they are here
    else {
      drawOffers();
      if (state.tab === "indkob" && !offersUpdating()) redrawGoods();
      watchOffers();
    }
  }, OFFERS_LOOK);
}

/** "i dag kl. 05.12" */
function when(iso) {
  const d = new Date(iso);
  const days = Math.round((new Date().setHours(12, 0, 0, 0) - new Date(d).setHours(12, 0, 0, 0)) / 864e5);
  const day = days === 0 ? "i dag" : days === 1 ? "i går" : d.toLocaleDateString("da-DK", { day: "numeric", month: "short" });
  return `${day} kl. ${d.toLocaleTimeString("da-DK", { hour: "2-digit", minute: "2-digit" })}`;
}

/** One time when the stores were fetched together, and otherwise one for each. */
function offersUpdated() {
  const known = Object.entries(offers.stores).filter(([, s]) => s.updated);
  if (!known.length) return "";
  const times = known.map(([, s]) => Date.parse(s.updated));
  const oldest = known[times.indexOf(Math.min(...times))][1].updated;
  return Math.max(...times) - Math.min(...times) < 10 * 60e3 ? `Opdateret ${when(oldest)}`
    : `Opdateret: ${known.map(([name, s]) => `${storeName(name)} ${when(s.updated)}`).join(" · ")}`;
}

function offersStatusHtml() {
  const line = [offersUpdated(), offersUpdating() ? "Henter nye tilbud…" : ""].filter(Boolean).join(" · ");
  const failed = Object.entries(offers.stores).filter(([, s]) => s.error && !s.updating).map(([name, s]) => {
    const hint = offerError(s.error);
    return hint !== s.error ? hint : `${storeName(name)} svarer ikke lige nu. ${s.updated ? `Tilbuddene er fra ${when(s.updated)}.` : "Appen prøver igen senere."}`;
  });
  return `${line ? `<p class="muted small offers-updated">${esc(line)}</p>` : ""}
    ${[...(state.offersError ? [state.offersError] : []), ...failed].map((e) => `<div class="note">${esc(e)}</div>`).join("")}`;
}

/** The store whose offers are shown. All of them are only for comparing. */
function offerStore() {
  const now = state.offerStore || shopStore();
  return now !== "alle" && [...state.offers, ...(state.homeOffers || [])].some((o) => o.store === now) ? now : "alle";
}

function offerStoresHtml() {
  const stores = [...new Set([...state.offers, ...(state.homeOffers || [])].map((o) => o.store))];
  const now = offerStore();
  return stores.length > 1 ? `<div class="filters">
      <button data-action="offer-store" data-store="alle" class="${now === "alle" ? "on" : ""}">Alle</button>
      ${stores.map((s) => `<button data-action="offer-store" data-store="${esc(s)}" class="${now === s ? "on" : ""}">${esc(storeName(s))}</button>`).join("")}
    </div>` : "";
}

/** New offers on the screen. Only what changed, so a search being typed keeps its focus. */
function drawOffers() {
  if (state.tab !== "tilbud" || !$("#offer-list") || !offersReady()) return;
  const parts = { "#offer-status": offersStatusHtml(), "#offer-stores": offerStoresHtml(), "#offer-list": offerList() };
  for (const [id, html] of Object.entries(parts)) {
    const el = $(id);
    if (el.drawn !== html) el.innerHTML = el.drawn = html;
  }
}

async function renderOffers() {
  if (!offersReady() || profileDirty()) {
    $("#main").innerHTML = `<div class="center"><div class="spinner"></div><p class="muted">Finder ugens tilbud…</p></div>`;
    for (let n = 0; n < 3 && (!offersReady() || !n); n++) await loadOffers(); // again: the settings changed meanwhile
    if (state.tab !== "tilbud" || !offersReady()) return;
  } else if (Date.now() - offers.at > OFFERS_SOON) loadOffers().catch(() => {}); // not awaited: draws what is new
  $("#main").innerHTML = `
    <div id="offer-status" aria-live="polite"></div>
    ${allergies().length ? `<p class="muted small" style="margin-top:0">Mad med ${esc(listed(allergies()))} i navnet er skjult. Butikkens tilbud siger ikke altid alt, så læs etiketten.</p>` : ""}
    <input type="search" id="offer-search" aria-label="Søg i tilbud" placeholder="Søg i tilbud" value="${esc(state.offerSearch)}">
    <div class="spacer" style="height:8px"></div>
    <div id="offer-stores"></div>
    <div id="offer-list"></div>
    <button class="btn" data-action="reload-offers">Hent tilbud igen</button>`;
  drawOffers();
  $("#offer-search").addEventListener("input", (e) => {
    state.offerSearch = e.target.value;
    drawOffers();
  });
}

/** "Hent tilbud igen": the old ones stay on the screen meanwhile. */
async function reloadOffers() {
  await loadOffers(true);
  if (!state.offersError && !offersUpdating()) toast("Tilbuddene er lige blevet hentet");
}

function offerList() {
  const now = offerStore();
  const inStore = (o) => now === "alle" || o.store === now;
  if (!state.offers.length && !state.homeOffers?.length && offersUpdating()) {
    return `<div class="center"><div class="spinner"></div><p class="muted">Henter ugens tilbud fra butikkerne. Det kan tage et par minutter første gang.</p></div>`;
  }
  const food = state.offers.filter(inStore);
  const home = [...food.filter((o) => o.section === "home"), ...(state.homeOffers || []).filter(inStore)];
  const q = state.offerSearch.trim().toLowerCase();
  if (q) {
    const found = [...food.filter((o) => o.section !== "home"), ...home].filter((o) =>
      [o.name, o.brand, o.kind, ...o.dishes].some((t) => (t || "").toLowerCase().includes(q)));
    return found.length ? `<div class="card offers">${found.map(offerRow).join("")}</div>` : `<p class="center muted">Ingen tilbud fundet.</p>`;
  }

  const plan = food.filter((o) => o.section === "plan");
  const best = plan.filter((o) => o.best_in_store);
  const extras = food.filter((o) => o.section === "extras");
  const breakfast = food.filter((o) => o.section === "breakfast");
  const saving = food.filter((o) => o.section === "saving");
  const other = food.filter((o) => o.section === "other");
  const labelled = home.filter((o) => o.allergy).sort((a, b) => (b.percent || 0) - (a.percent || 0));
  const unknown = home.filter((o) => !o.allergy);
  return `
    <h3>Til madplanen</h3>
    ${plan.length ? moreOffers("plan", [...best, ...plan.filter((o) => !o.best_in_store)], best.length)
      : `<p class="muted small offers-empty">${state.plan ? "Ingen af madplanens varer er på tilbud." : "Lav en madplan, så står dens varer her."}</p>`}
    ${extras.length ? `<h3>Tilbehør</h3>${moreOffers("extras", extras, FIRST_OFFERS)}` : ""}
    ${breakfast.length ? `<h3>Morgenmad</h3>${moreOffers("breakfast", breakfast, FIRST_OFFERS)}` : ""}
    ${saving.length ? `<h3>Største besparelser</h3>${moreOffers("saving", saving, FIRST_OFFERS)}` : ""}
    <h3>Til hjemmet</h3>
    ${labelled.length ? moreOffers("home", labelled, FIRST_OFFERS) : ""}
    ${!state.homeOffers || (!home.length && offersUpdating()) ? `<p class="muted small offers-empty">Henter sæbe, papir og opvask…</p>`
      : state.homeOffersError ? `<p class="muted small offers-empty">Sæbe, papir og opvask kunne ikke hentes fra alle butikker.</p>`
      : !labelled.length ? `<p class="muted small offers-empty">Ingen varer med allergimærke på tilbud.</p>` : ""}
    ${foldedOffers("unknown", "Allergi ikke oplyst", unknown, "Butikken oplyser ikke parfume eller allergimærke. Tjek pakken.")}
    ${other.length ? `<h3>Uden normalpris</h3>${foldedOffers("other", "Andre tilbud", other)}` : ""}`;
}

/** The first `count` offers, and a button for the rest. */
function moreOffers(id, list, count) {
  const all = state.offersOpen.has(id);
  const rest = list.length - count;
  return `<div class="card offers">${(all ? list : list.slice(0, count)).map(offerRow).join("")}
    ${rest > 0 ? `<button class="btn ghost" data-action="offers-more" data-id="${id}">${all ? "Vis færre" : `Vis ${rest} mere`}</button>` : ""}</div>`;
}

function foldedOffers(id, title, list, note = "") {
  return list.length ? `<details class="card offers" data-offers="${id}" ${state.offersOpen.has(id) ? "open" : ""}>
    <summary>${title} (${list.length})</summary>
    ${note ? `<p class="muted small">${note}</p>` : ""}${list.map(offerRow).join("")}</details>` : "";
}

const perPiece = (o) => Number(o.multi.total) / o.multi.count;

function offerRow(o) {
  const chips = [
    o.section === "home" && o.allergy ? `<span class="chip green">${esc(o.allergy)}</span>` : "",
    o.section !== "home" && o.gluten?.status === "uncertain" ? checkMark(o.gluten.allergens) : "",
    o.section !== "home" || o.aisle === "kolonial" ? traceChip(o.gluten) : "",
    !o.available ? `<span class="chip red">udsolgt</span>` : "",
    o.price_note ? `<span class="chip ${o.price_good ? "green" : ""}">${o.price_good ? "laveste pris" : "set billigere"}</span>` : "",
    o.rule_note ? `<span class="chip yellow">${esc(o.rule_note)}</span>` : "",
  ].join(" ").trim();
  return `<button class="offer" data-action="open-offer" data-store="${esc(o.store)}" data-id="${esc(o.id)}">
    <span class="pct">${goodsIcon(o.name, o.aisle, "", o.drink)}${o.percent ? `-${o.percent}%` : offerSaving(o)}</span>
    <span class="what"><b>${esc(o.title)}</b>
      <small>${[o.short_size, o.brand === storeName(o.store) && offerStore() === "alle" ? "" : o.brand, offerStore() === "alle" ? storeName(o.store) : ""].filter(Boolean).map(esc).join(" · ")}</small>
      ${o.dishes.length ? `<small class="dish">${esc(o.dishes.join(", "))}</small>` : ""}
      ${chips ? `<span class="tags">${chips}</span>` : ""}</span>
    <span class="price"><b>${o.multi ? `${o.multi.count} for ${kr(o.multi.total)}` : kr(o.price)}</b>
      ${o.multi ? `<small>1 stk. ${kr(o.price)}</small>` : o.normal_price ? `<small class="before">${kr(o.normal_price)}</small>` : ""}</span>
  </button>`;
}

/** Every offer fetched so far. */
const knownOffers = () => [...(state.offers || []), ...(state.homeOffers || [])];

function openOffer(store, id) {
  const o = knownOffers().find((x) => x.store === store && x.id === id);
  if (!o) return;
  const food = o.section !== "home" || o.aisle === "kolonial";
  const facts = [
    ["Butik", storeName(o.store)],
    ["Mærke", o.brand],
    ["Størrelse", o.size],
    ["Pris", o.multi ? `${o.multi.count} for ${kr(o.multi.total)} (${kr(perPiece(o))} pr. stk.)` : kr(o.price)],
    ["Normalpris", o.normal_price == null ? "Ikke oplyst" : kr(o.normal_price)],
    ["Du sparer", o.percent ? `${o.percent}%${offerSaving(o).endsWith("kr") ? ` (${offerSaving(o).slice(1)})` : ""}${o.multi ? `, når du køber ${o.multi.count}` : ""}` : ""],
    ["Prishistorik", o.price_note],
    ["Højst", o.max_per_order ? `${o.max_per_order} stk.` : ""],
    ["Gælder til", o.offer_until ? fmtDate(o.offer_until) : ""],
    ["Til", o.dishes.join(", ")],
    ["Gluten", food && o.gluten?.status !== "safe" ? glutenReason(o.gluten) : ""],
    ["Allergi", food ? "" : !o.allergy ? "Butikken oplyser ikke parfume eller allergimærke. Tjek pakken."
      : o.allergy === "Uden parfume" ? "Uden parfume. Varen kan stadig indeholde andet, man kan være allergisk over for."
      : o.allergy.startsWith("Mærke: ") ? `Foreslået, fordi I har valgt mærket ${o.allergy.slice(7)}. Butikken oplyser ikke parfume eller allergimærke.`
      : `Mærket med ${o.allergy}.`],
  ];
  openSheet(`<h2>${goodsIcon(o.name, o.aisle, "", o.drink)}${esc(o.name)}</h2>
    ${facts.filter(([, v]) => v).map(([k, v]) => `<div class="line fact"><span class="muted">${k}</span><span>${esc(v)}</span></div>`).join("")}
    ${declarationHtml(o)}${offerBuyHtml(o)}`);
}

// Indkøb ------------------------------------------------------------------------------------

// Whether the cart is filled lives on the server, so both phones see the same.
const savedCheckout = () => (state.order && state.plan && state.order.plan_id === state.plan.id ? state.order : null);

async function loadOrder() {
  await loadGoods(); // they belong to the same week
  if (!state.plan || state.offline) return;
  try {
    state.order = await api(`/plans/${state.plan.id}/checkout`);
  } catch (err) {
    if (err.status === 401) throw err;
    if (err.status === 404) state.order = null;
  }
}

async function loadComparison() {
  if (state.comparisonLoaded || !state.plan) return state.comparison;
  try {
    const saved = await api(`/plans/${state.plan.id}/compare`);
    // Prices from before a store was added: find them again.
    const known = new Set(saved.stores.map((q) => q.store));
    state.comparison = state.profile.stores.every((s) => known.has(s)) ? saved : null;
  } catch (err) {
    if (err.status === 401) throw err;
    state.comparison = null;
  }
  state.comparisonLoaded = true;
  if (!goodsPriced()) priceGoods();
  return state.comparison;
}

// The store the household picked for this plan (an older choice may be on this phone only), else the one with the
// filled cart. Null: nobody has chosen, so the preferred one is used.
function chosenStore() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem("madplan.store") || "null"); } catch { /* not ours */ }
  const pick = saved && saved.plan === state.plan?.id ? saved.store : null;
  return [state.plan?.store, pick, savedCheckout()?.store].find((s) => s && state.profile?.stores.includes(s)) || null;
}
function pickStore(store) {
  const { plan } = state;
  if (!plan) return;
  localStorage.setItem("madplan.store", JSON.stringify({ plan: plan.id, store }));
  if (plan.store === store) return;
  plan.store = store;
  api(`/plans/${plan.id}/store`, { method: "PUT", body: { store } }).catch(() => {}); // it still counts on this phone
}

function selectedQuote() {
  const c = state.comparison;
  if (!c) return null;
  const mine = c.stores.filter((q) => q.ok && (state.profile?.stores || []).includes(q.store));
  const find = (store) => mine.find((q) => q.store === store);
  return find(chosenStore()) || find(state.profile?.home_store) || find(c.recommended) || mine[0] || null;
}

/** The store every button and link is about. Null before prices are found and nobody chose. */
const selectedStore = () => selectedQuote()?.store || chosenStore();

// Whether the app can fill the cart there. Without a login (REMA 1000 blocks it) it is a list.
const canFill = (store) => (isGuest() ? state.sealedStores.includes(store) : state.storeLogins?.[store]?.logged_in !== false);

// You approve one exact product, never the line: another brand on it must be checked itself.
// Nor does it count when the store's ingredient list names gluten that you did not know of (the
// server's rule is ``approval_holds``).
const isApproved = (store, p) => !!p && !!state.profile?.approved_products.some((a) => a.store === store && a.product_id === p.id
  && (ordinary() || a.gluten_checked !== false)
  && (p.allergens || []).every((x) => (a.checked_for || []).includes(x))
  && (!a.list_seen || !p.list_mark || a.list_seen === p.list_mark)
  && (!p.names || (a.known_gluten === p.names && (p.check === "uncertain" || a.despite))));
const inCart = (q) => q.lines.filter((l) => l.status === "ok" || (l.status === "tjek" && isApproved(q.store, l.product)));
const pendingChecks = (q) => q.lines.filter((l) => l.status === "tjek" && !isApproved(q.store, l.product));

/** The big button above the tabs. Madplan: confirm the plan and go on to Indkøb. Indkøb: fill the
    cart, or go to payment when it is filled. */
function renderCta() {
  const el = $("#cta");
  const showIt = state.plan && !state.offline && ["uge", "indkob"].includes(state.tab) && !weekOver(state.plan)
    && !state.plan.purchase; // bought: nothing more to order
  el.hidden = !showIt;
  el.classList.toggle("end", state.tab === "uge"); // on a phone it lies after the dishes, not over them
  if (!showIt) return;
  const done = savedCheckout();
  if (state.tab === "indkob" && state.plan.emptied && goodsHere() && !goodsItems().length) {
    el.hidden = true; // nothing to buy. The cart itself has the way back
    return;
  }
  if (state.tab === "uge") {
    const filled = done && !done.outdated && seenCart()?.status === "filled";
    el.innerHTML = `<button class="btn primary" data-action="confirm-plan">
      ✓ Bekræft madplan<small>${filled ? `Kurven er fyldt hos ${esc(storeName(done.store))}`
        : hasStoreLogin() ? "Vælg derefter butik under Indkøb" : "Se derefter indkøbslisten"}</small></button>`;
    return;
  }
  if (!hasStoreLogin()) {
    el.hidden = true;
    return;
  }
  const store = selectedStore();
  const c = seenCart();
  const waiting = findingPrices() || !!goods.pricing;
  // Only other goods in the cart: then it is as if we have not filled it.
  const filled = done && done.store === store && !(c?.status === "empty" && c.count);
  const toPay = filled && !done.outdated && !goodsOutdated() && c?.status !== "empty";
  if (waiting && !toPay && !(store && !canFill(store))) { // only this button waits, not the page
    el.innerHTML = `<button class="btn primary" disabled aria-busy="true">
      <span class="wait"><i class="spinner"></i>Læg i kurv</span><small>Tjekker priser og lager. Brug bare siden imens</small></button>`;
    return;
  }
  if (filled) {
    if (done.outdated) {
      el.innerHTML = `<button class="btn primary" data-action="refill">
        🛒 Fyld kurven igen<small>Noget er ændret, siden kurven blev fyldt</small></button>`;
      return;
    }
    if (goodsOutdated() && c?.status !== "empty") {
      el.innerHTML = `<button class="btn primary" data-action="refill">
        🛒 Opdater kurven<small>Daglivarerne er ændret, siden kurven blev fyldt</small></button>`;
      return;
    }
    if (c?.status === "empty") {
      el.innerHTML = `<button class="btn primary" data-action="refill">
        🛒 Fyld kurven igen<small>Kurven hos ${esc(storeName(done.store))} er tom</small></button>`;
      return;
    }
    const total = c?.total ?? done.cart_total;
    const text = !c ? "Tjekker kurven" : c.short?.length ? `${plural(c.short.length)} er udsolgt` : c.status === "unknown" ? "Kurven kunne ikke tjekkes"
      : (c.status === "partial" ? `${c.missing.length} af ${c.expected} varer mangler` : "Kurven er fyldt") + (total ? " · " + kr(total) : "");
    el.innerHTML = `<a class="btn primary" data-action="pay" href="${esc(storeUrl(done.store, done.url))}" target="_blank" rel="noopener noreferrer">
      Gå til betaling hos ${esc(storeName(done.store))}<small>${esc(text)}. Vælg levering og betal.</small></a>`;
    return;
  }
  const q = selectedQuote();
  if (store && !canFill(store)) {
    el.innerHTML = `<button class="btn primary" data-action="store-list" data-store="${esc(store)}">
      🛒 Indkøbsliste til ${esc(storeName(store))}<small>${q ? `ca. ${esc(kr(q.total))} · ` : ""}I lægger selv varerne i kurven</small></button>`;
    return;
  }
  if (!q) { // choose the store with the prices in sight. Nothing goes in a cart yet
    el.innerHTML = `<button class="btn primary" data-action="compare">
      Find priser<small>Så kan I vælge butik</small></button>`;
    return;
  }
  el.innerHTML = `<button class="btn primary" data-action="order">
    🛒 Læg i kurv hos ${esc(storeName(store))}<small>ca. ${esc(kr(q.total))} inkl. levering · åbner derefter butikken</small></button>`;
}

/** Madplan → Indkøb, with prices so a store can be chosen. Puts nothing in a cart. */
async function confirmPlan() {
  show("indkob");
  if (!hasStoreLogin() || state.offline) return;
  const { id } = state.plan;
  await loadComparison();
  if (!state.comparison && state.plan?.id === id && state.tab === "indkob") await compare();
}

/** The last look before payment. A new window can only open right at a tap, so when the cart had
    to be checked first, the link comes in a sheet. */
async function payCheck() {
  const done = savedCheckout();
  if (!(await unlockStores())) return;
  await busy(`Ser i kurven hos ${storeName(done.store)}…`, checkCart);
  const c = seenCart();
  if (state.plan?.purchase || !c) return;
  if (savedCheckout()?.outdated) return toast("Noget er ændret, siden kurven blev fyldt. Fyld den igen.");
  const link = storeLink(done.store, done.url, `Gå til betaling hos ${esc(storeName(done.store))}`);
  const refill = `<button class="btn" data-action="refill">Fyld kurven igen</button>`;
  const name = esc(storeName(done.store));
  if (c.status === "empty") {
    openSheet(`<h2>Kurven er tom</h2><p class="muted">Varerne fra appen ligger ikke mere i kurven hos ${name}.</p>
      <div class="stack"><button class="btn primary" data-action="refill">🛒 Fyld kurven igen</button></div>`);
  } else if (c.status === "partial") {
    openSheet(`<h2>${c.missing.length} af ${c.expected} varer mangler</h2><p class="muted">Ikke i kurven hos ${name}: ${esc(c.missing.join(", "))}.</p>
      <div class="stack">${refill}${link}</div>`);
  } else if (c.status === "unknown") {
    openSheet(`<h2>Kurven kunne ikke tjekkes</h2><p class="muted">${name} svarer ikke lige nu. Se efter, at varerne er i kurven, før I betaler.</p>
      <div class="stack">${link}</div>`);
  } else if (c.short?.length) {
    openSheet(`<h2>${plural(c.short.length)} er udsolgt</h2><p class="muted">Kommer ikke med fra ${name}: ${esc(shortText(c.short))}.</p>
      <div class="stack">${link}<button class="btn" data-tab-link="indkob">Vælg en anden vare</button></div>`);
  } else {
    openSheet(`<h2>Kurven er klar</h2><p class="muted">Alle ${c.expected} varer ligger i kurven${c.total ? ` · <b>${esc(kr(c.total))}</b>` : ""}.</p>
      ${accountHtml(done.store)}
      <div class="stack">${link}</div>`);
  }
}

async function order(again = false) {
  if (!state.plan) return newPlanSheet();
  if (findingPrices()) return toast("Appen tjekker stadig priser og lager. Vent, til knappen er klar.");
  if (!(await unlockStores())) return;
  if (!again) {
    await loadOrder(); // the other phone may have filled it already
    if (savedCheckout() && !savedCheckout().outdated && savedCheckout().store === selectedStore()) {
      await busy("Ser i kurven…", checkCart);
      if (state.plan.purchase) return;
      if (savedCheckout()?.outdated) return order(true); // days that passed are out of the plan
      const seen = seenCart();
      if (seen?.status === "empty" && seen.count) return order(true); // only their own goods there now
      if (seen?.status === "empty") { // filled by the other phone and gone again: paid?
        return confirm("Kurven har været fyldt, men er tom nu. Har I ikke betalt, så fyld den igen?") ? order(true) : renderCta();
      }
      renderCta();
      if (state.tab === "indkob") renderShop();
      return toast("Kurven er allerede fyldt. Tryk på Gå til betaling.");
    }
  }
  if (!state.comparisonLoaded) await busy("Henter priser…", loadComparison);
  if (!state.comparison) {
    closeSheet();
    if (state.tab !== "indkob") show("indkob");
    toast("Finder priser og lager først. Tryk igen, når knappen er klar.");
    return void compare(); // not awaited: they press again with the prices in sight
  }
  const q = selectedQuote();
  if (!q) return toast("Ingen butik kunne prise listen lige nu. Prøv igen senere.", true);
  if (!canFill(q.store)) { renderCta(); return storeListSheet(q.store); }
  if (!goodsPriced() || goods.pricing) await busy("Finder daglivarerne i butikkerne…", priceGoods);
  // Asked right before, as they may have put something in it a moment ago.
  const { store } = selectedQuote();
  let cart;
  try {
    cart = await busy(`Ser i kurven hos ${storeName(store)}…`, () => api(`/carts/${store}?plan_id=${encodeURIComponent(state.plan.id)}`, { unlocked: true }));
  } catch (err) { // never taken for an empty cart
    if (err.status === 401) return;
    return openSheet(`<h2>Kurven kunne ikke læses</h2><p class="muted">Der kan ligge varer hos ${esc(storeName(store))} i forvejen. Appen lægger ikke noget i, før den kan se kurven.</p>
      <button class="btn primary" data-action="order">Prøv igen</button>`);
  }
  const planned = new Set(inCart(selectedQuote()).map((l) => l.product.id));
  ownGoods = { store, order: cart.changing_order, lines: cart.foreign.map((l) => ({ ...l, twice: planned.has(l.product_id) })), remove: new Set() };
  if (cart.foreign.length || pendingChecks(selectedQuote()).length || openDoubles().length) return orderSheet();
  await fillCart();
}

// What was in the store's cart already when "Læg i kurv" was pressed, and is not from this plan:
// {store, lines, remove: the ids they want out}. Nothing of it is removed unless they say so.
let ownGoods = null;

const hasOwnGoods = (store) => ownGoods?.store === store && ownGoods.lines.length > 0;
function ownGoodsHtml(store) {
  if (!hasOwnGoods(store)) return "";
  const { lines, remove, order } = ownGoods;
  const unchecked = ordinary() ? (allergies().length ? " Ikke tjekket for allergier." : "") : ` Ikke tjekket for gluten${allergies().some((a) => a !== "gluten") ? " eller allergier" : ""}.`;
  return `<div id="own-goods"><div class="note red" role="alert"><b>${plural(lines.length)} hos ${esc(storeName(store))} hører ikke til appens kurv.</b>${lines.some((l) => !l.other_week) ? unchecked : ""}</div>
    ${order ? `<div class="note">I er ved at ændre en bestilt ordre. Varerne her kan være ordrens egne.</div>` : ""}
    <div class="card" style="box-shadow:none;background:var(--bg)">
      ${lines.length > 1 ? `<div class="line"><b>Hvad skal væk?</b><button class="btn small ${remove.size === lines.length ? "" : "danger"}" data-action="own-all">${remove.size === lines.length ? "Behold alle" : "Fjern alle"}</button></div>` : ""}
      ${lines.map((l) => {
        const out = remove.has(l.product_id);
        return `<div class="line ${out ? "going" : ""}"><div>${goodsIcon(l.name, "", "s")}<span class="name">${esc(calm(l.name))}</span>${l.quantity > 1 ? ` <b>× ${l.quantity}</b>` : ""}
          ${l.twice ? `<span class="chip yellow">købes dobbelt</span>` : ""}${l.other_week ? `<span class="chip">anden madplan</span>` : ""}</div>
          <button class="btn small ${out ? "" : "danger"}" data-action="own-one" data-id="${esc(l.product_id)}" aria-pressed="${out}" aria-label="${out ? "Behold" : "Fjern"} ${esc(calm(l.name))}">${out ? "Behold" : "Fjern"}</button></div>`;
      }).join("")}</div></div>`;
}

/** One of them, or all: out of the cart, or let it stay. Done when they press the big button. */
function markOwn(id = null) {
  const { lines, remove } = ownGoods;
  if (id) remove.has(id) ? remove.delete(id) : remove.add(id);
  else if (remove.size === lines.length) remove.clear();
  else lines.forEach((l) => remove.add(l.product_id));
  const top = $(".sheet-box").scrollTop;
  orderSheet();
  $(".sheet-box").scrollTop = top;
  $(id ? `[data-action="own-one"][data-id="${CSS.escape(id)}"]` : `[data-action="own-all"]`)?.focus({ preventScroll: true });
}

function orderSheet() {
  const q = selectedQuote();
  const pending = pendingChecks(q);
  openSheet(`<div id="order-sheet">
    <h2>Næsten klar</h2>
    ${ownGoodsHtml(q.store)}
    ${pending.length ? `<p class="muted" style="margin-top:0">${pending.length === 1 ? "Én vare" : pending.length + " varer"} kan indeholde ${esc(listed([...(ordinary() ? [] : ["gluten"]), ...allergies().filter((a) => a !== "gluten")]).replace(/ og ([^ ]+)$/, " eller $1"))}.
      Læs etiketten. ${ordinary() ? "" : `${allergies().includes("gluten") ? "Spor af gluten er ikke i orden. " : ""}Mel, gryn og havre skal være mærket glutenfri. `}${allergensOnly(allergies()).some((a) => a !== "gluten") ? "Vurder selv, om I tåler spor af de andre. " : ""}Godkender I den, husker appen det.</p>
      <div class="card" style="box-shadow:none;background:var(--bg)">${pending.map((l) => checkLine(q.store, l)).join("")}</div>`
      : `<div class="note green">Alle madplanens varer er godkendt.</div>`}
    ${withdrawnHtml(q)}
    ${doublesHtml()}
    <div class="stack"><button class="btn primary" data-action="fill">${!hasOwnGoods(q.store) ? `Læg i kurv hos ${esc(storeName(q.store))}`
      : ownGoods.remove.size ? `Fjern ${plural(ownGoods.remove.size)}, og læg i kurv` : "Behold dem, og læg oveni"}</button></div>
    ${pending.length ? `<p class="muted small center" style="padding:6px 0 0">Varer I ikke godkender, kommer ikke med.</p>` : ""}
  </div>`);
}

/** The account at the store that the cart is filled on, with most of the address hidden. */
function storeAccount(store) {
  const [who, domain] = (state.storeLogins?.[store]?.email || "").split("@");
  return who && domain ? `${who[0]}•••@${domain}` : "";
}
/** The app and the phone's browser log in to the store on their own. On another account, or on none,
    the cart looks empty there although it is full. */
function accountHtml(store) {
  const name = esc(storeName(store));
  const account = storeAccount(store);
  return `<div class="note" data-account><b>Ser kurven tom ud?</b> Varerne ligger på ${account ? `kontoen <b>${esc(account)}</b>` : `den ${name}-konto, I bruger i appen`}. Log ind på den hos ${name}.</div>`;
}
const ACCOUNT_KEY = "madplan.konto.";
/** Has this phone been told which account it is? Then the store opens by itself from now on. */
function knowsAccount(store) {
  const now = storeAccount(store) || "1";
  const known = localStorage.getItem(ACCOUNT_KEY + store) === now;
  localStorage.setItem(ACCOUNT_KEY + store, now);
  return known;
}

/** Nothing came in, or we cannot tell. It stays until they have read it, and never sends them on to
    an empty cart. Trying again looks in the cart first, and warns before anything is bought twice. */
function notFilledSheet(store, title, why) {
  const name = esc(storeName(store));
  openSheet(`<div role="alert"><h2>${esc(title)}</h2><div class="note red">${esc(why)}</div></div>
    <p class="muted">Prøver I igen, ser appen først i kurven og advarer, hvis noget ville blive købt dobbelt.</p>
    <div class="stack"><button class="btn primary" data-action="fill-again">Prøv igen</button>
      <a class="btn" href="${CART_URLS[store]}" target="_blank" rel="noopener noreferrer">Se kurven hos ${name}</a></div>`);
}

async function fillCart() {
  if (findingPrices()) return toast("Appen tjekker stadig priser og lager. Vent, til knappen er klar.");
  if (!(await unlockStores())) return;
  closeSheet();
  const { store } = selectedQuote();
  const remove = Object.fromEntries((ownGoods?.store === store ? ownGoods.lines : []).filter((l) => ownGoods.remove.has(l.product_id)).map((l) => [l.product_id, l.quantity]));
  ownGoods = null; // the answer is for this time only
  const res = await busy(`Lægger varer i kurven hos ${storeName(store)}…`, () =>
    api(`/plans/${state.plan.id}/checkout`, {
      method: "POST", unlocked: true, body: { store, confirm: true, remove },
    }).catch(async (err) => {
      if (err.status === 409) { // the list changed on the other phone, or a day passed
        await planChanged(await api(`/plans/${state.plan.id}`));
        render();
      }
      if ([401, 409, 423].includes(err.status)) throw err;
      return { error: err.message || String(err) };
    }));
  if (res.error) return notFilledSheet(store, `Kurven hos ${storeName(store)} blev ikke klar`, res.error);
  const n = Object.values(res.added || {}).filter(Boolean).length;
  pickStore(store);
  state.carts = {};
  await loadOrder();
  if (res.withdrawn?.length) { // found just now, so the saved prices are new too
    state.comparisonLoaded = false;
    await loadComparison();
  }
  // nemlig takes what is sold out too, and only its cart says so.
  if (n) await busy("Ser i kurven…", checkCart);
  const short = seenCart()?.short || [];
  // Something is not as they expect: they see it first, and go on themselves.
  const stop = [res.withdrawn, res.skipped, res.failed, res.kept, short].some((x) => x?.length);
  renderCta();
  if (state.tab === "indkob") renderShop();
  if (!n) return notFilledSheet(store, `Der kom ingen varer i kurven hos ${storeName(store)}`, `Butikken tog ikke imod nogen af varerne.${res.kept?.length ? ` Ligger der stadig fra sidst: ${res.kept.map(calm).join(", ")}.` : ""}`);
  const name = esc(storeName(res.store));
  const wait = !knowsAccount(res.store) || stop; // the first time they read it, and go on themselves
  openSheet(`
    <div class="done-hero"><div class="emo">${stop ? "🛒" : "✅"}</div><h2 style="padding:0">${stop ? "Se dette, før I går videre" : "Kurven er klar"}</h2>
    <p class="muted">${n} varer hos <b>${esc(storeName(res.store))}</b>${res.cart_total ? ` · <b>${kr(res.cart_total)}</b>` : ""}</p></div>
    ${res.withdrawn?.length ? `<div class="note red">⚠️ I har godkendt ${esc(res.withdrawn.map(calm).join(", "))}, men butikkens varedeklaration nævner nu noget, I undgår. Appen har ikke lagt det i kurven. Se det under Indkøb.</div>` : ""}
    ${short.length ? `<div class="note red"><b>Udsolgt hos ${name}:</b> ${esc(shortText(short))}. Vælg en anden under Indkøb.</div>` : ""}
    ${res.kept?.length ? `<div class="note red">⚠️ Ligger der stadig fra sidst og kunne ikke fjernes: <b>${esc(res.kept.map(calm).join(", "))}</b>. Fjern det selv hos ${name}, før I betaler.</div>` : ""}
    ${res.failed?.length ? `<div class="note red"><b>Butikken tog ikke imod:</b> ${esc(res.failed.map(calm).join(", "))}. Læg det selv i, eller vælg en anden vare.</div>` : ""}
    ${res.skipped?.length ? `<div class="note"><b>Ikke lagt i kurven:</b> ${esc(res.skipped.map(lineName).join(", "))}. Årsagen står under Indkøb.</div>` : ""}
    ${accountHtml(res.store)}
    ${wait ? "" : `<p class="muted center">Åbner ${name}…</p>`}
    <div class="stack">${storeLink(res.store, res.url, `${wait ? "Fortsæt til" : "Åbn"} ${name}`)}</div>
    <p class="muted small center" style="padding:8px 0 0">Vælg leveringstid og betal dér.</p>`);
  if (wait) return;
  // In the same window: a new one is blocked when it does not open right at the tap.
  await rememberSent(res.store, true);
  location.assign(storeUrl(res.store, res.url));
}

// Empty a cart -------------------------------------------------------------------------------

/** Under each store: only where the app is logged in and can reach the cart. */
const canEmpty = (store) => hasStoreLogin() && !state.offline && canFill(store);
/** What lies in the store's cart. ``button``: only where there is no cart in the app to empty it from. */
function storeCart(store, button = false) {
  const c = cartHolds(store);
  if (!canEmpty(store) || c?.count === 0 || (!c && !button)) return "";
  return `<div class="store-cart">${c ? `<span class="muted small">${inCartText(c)} ligger i kurven</span>` : ""}
    ${button ? `<button class="btn ghost small" data-action="empty-show" data-store="${esc(store)}">🗑️ Tøm kurven</button>` : ""}</div>`;
}

/** The stores before there are prices, so a cart can still be emptied. */
function plainStores(button = false) {
  const cards = (state.profile?.stores || []).filter((s) => canEmpty(s) && (button || cartHolds(s)?.count)).map((s) => `<div class="card store plain">
    <b>${esc(storeName(s))}</b>${storeCart(s, button)}</div>`);
  return cards.length ? `<h3>Butik</h3>${cards.join("")}` : "";
}

const storeCartLines = (cart) => `<div class="card" style="box-shadow:none;background:var(--bg)">${cart.lines.map((l) => `<div class="line"><div>${goodsIcon(l.name, "", "s")}${esc(l.name)}${l.quantity > 1 ? ` <b>× ${l.quantity}</b>` : ""}</div>
      <div class="price">${l.line_total ? kr(l.line_total) : ""}</div></div>`).join("")}</div>`;
const goesText = (cart) => `<b>${plural(packs(cart.lines))}${cart.total ? ` · ${esc(kr(cart.total))}` : ""}</b>`;

const emptyAllButton = () => (state.offline || !state.plan || state.plan.purchase || weekOver(state.plan) ? ""
  : `<button class="btn ghost small empty-all" data-action="empty-all">🗑️ Tøm kurven</button>`);

/** After "Tøm kurven": the dishes are still there, and one tap buys for them again. */
const emptiedCard = () => (state.plan?.emptied && !state.plan.purchase ? `<div class="card" id="emptied"><b>Kurven er tømt</b>
  <p class="muted small" style="margin:4px 0 10px">Retterne står stadig på madplanen.</p>
  <button class="btn small primary" data-action="cart-back">Læg madplanens varer i igen</button></div>` : "");

/** Everything goes: in the store and in the app, for the whole household. Asked once, with what goes. */
async function emptyAllSheet() {
  if (!(await unlockStores())) return;
  const wanted = [...new Set([savedCheckout()?.store, selectedStore()])].filter(Boolean);
  const carts = [];
  for (const s of wanted.filter(canEmpty)) carts.push(await busy(`Ser i kurven hos ${storeName(s)}…`, () => api(`/carts/${s}`, { unlocked: true })));
  const full = carts.filter((c) => c.lines.length);
  const unseen = hasStoreLogin() ? wanted.filter((s) => !canEmpty(s)) : [];
  openSheet(`<h2>Tøm kurven?</h2>
    ${full.map((c) => `<div class="note red">${goesText(c)} bliver fjernet hos ${esc(storeName(c.store))}, også dem I selv har lagt i. Det kan ikke fortrydes.</div>${storeCartLines(c)}`).join("")}
    ${unseen.map((s) => `<div class="note">Appen kan ikke nå kurven hos ${esc(storeName(s))}. Tøm den selv dér.</div>`).join("")}
    <p class="muted">Kurven i appen tømmes for hele husstanden. Retterne bliver på madplanen.</p>
    <div class="stack"><button class="btn danger" data-action="empty-all-yes" data-stores="${esc(carts.map((c) => `${c.store}:${c.lines.length}`).join(","))}">Ja, tøm kurven</button>
      <button class="btn" data-action="close-sheet">Behold kurven</button></div>`);
}

/** The stores first. If one of them fails, the app's cart stays as it is and never looks empty. */
async function emptyAll(stores) {
  if (!(await unlockStores())) return;
  const { id } = state.plan;
  closeSheet();
  let gone;
  try {
    await busy("Tømmer kurven…", async () => {
      for (const [store, count] of stores.split(",").filter(Boolean).map((x) => x.split(":"))) {
        await api(`/carts/${store}/empty`, { method: "POST", unlocked: true, body: { confirm: true, only_if_empty: count === "0" } });
        state.carts[store] = { count: 0, own: [], at: Date.now() };
      }
      gone = await api(`/plans/${id}/cart/empty`, { method: "POST" });
    });
  } catch { // busy showed the error
    await loadOrder();
    return render();
  }
  if (state.plan?.id === id) await planChanged(gone.plan);
  render();
  toast("Kurven er tømt", false, { text: "Fortryd i appen", run: () => cartBack(gone.goods, id) });
}

async function cartBack(goodsIds = [], id = state.plan.id) {
  const plan = await busy("Lægger varerne tilbage…", () => api(`/plans/${id}/cart/restore`, { method: "POST", body: { goods: goodsIds } }));
  if (state.plan?.id !== id) return replacePlan(plan);
  await planChanged(plan);
  render();
  if (hasStoreLogin()) compare(); // not awaited: the page can be used meanwhile
}

async function emptyShowSheet(store) {
  if (!(await unlockStores())) return;
  const name = esc(storeName(store));
  const cart = await busy(`Ser i kurven hos ${storeName(store)}…`, () => api(`/carts/${store}`, { unlocked: true }));
  const n = cart.lines.length;
  openSheet(n || savedCheckout()?.store === store ? `
    <h2>${n ? `Tøm kurven hos ${name}?` : `Kurven hos ${name} er tom`}</h2>
    ${n ? `<div class="note red">${goesText(cart)} bliver fjernet, også dem I selv har lagt i.
      Det kan ikke fortrydes.</div>
    ${storeCartLines(cart)}`
      : `<p class="muted">Der er intet at fjerne. Nulstil, så appen glemmer, at den har fyldt kurven.</p>`}
    <div class="stack"><button class="btn danger" data-action="empty-yes" data-store="${esc(store)}" ${n ? "" : `data-reset="1"`}>${n ? `Ja, tøm kurven hos ${name}` : "Nulstil"}</button>
      <button class="btn" data-action="close-sheet">Behold kurven</button></div>`
    : `<h2>Kurven er tom</h2><p class="muted">Der ligger ingen varer hos ${name}.</p>
      <button class="btn" data-action="close-sheet">Luk</button>`);
}

async function emptyCart(store, onlyIfEmpty = false) {
  if (!(await unlockStores())) return;
  closeSheet();
  try {
    await busy(`Tømmer kurven hos ${storeName(store)}…`, () => api(`/carts/${store}/empty`, { method: "POST", unlocked: true, body: { confirm: true, only_if_empty: onlyIfEmpty } }));
  } catch { return; } // busy showed the error
  if (state.plan?.sent?.store === store) state.plan.sent = null; // as on the server
  state.carts[store] = { count: 0, own: [], at: Date.now() };
  await loadOrder();
  toast(`Kurven hos ${storeName(store)} er tom ✓`);
  render();
}

/** Without a store login: the list to shop from, in the store's own app or page. */
async function renderShoppingList(plan) {
  if (state.list?.plan_id !== plan.id || state.listFor !== plan) {
    $("#main").innerHTML = `<div class="center"><div class="spinner"></div></div>`;
    try {
      state.list = await fetchList(plan);
      state.listFor = plan;
    } catch (err) {
      if (err.status !== 401) $("#main").innerHTML = `<div class="note">${esc(err.message)}</div>`;
      return;
    }
    if (state.tab !== "indkob") return;
  }
  $("#main").innerHTML = `
    ${purchaseNote(plan)}
    <div class="note">Åbn butikken, og læg varerne i kurven dér. ${sealed() ? "Skal appen gøre det, så log ind på butikken under <b>Indstillinger → Butikker</b>." : "Appen har ikke jeres butikslogin."}</div>
    <div id="goods">${goodsHtml()}</div>
    ${emptiedCard() || emptyAllButton()}
    ${listHtml(plan, shopStore())}`;
  syncTicks();
}

/** The plan's own lines, to tick off. */
const listLine = (i, ticked, lineFor = () => null, unsure = (x) => x.gluten?.status === "uncertain", link = () => "") => `<label class="line buy" ${lineWords(i.name)}><span>${tickBox(i.line, i.name, ticked)}
      ${goodsIcon(i.name, "", "s")}${esc(i.name)}${unsure(i) ? ` ${lineFor(i) ? lineCheck(lineFor(i)) : checkMark(i.gluten?.allergens, glutenReason(i.gluten))}` : ""}${!lineFor(i) && i.allergens?.length ? ` <span class="chip yellow">tjek for ${esc(listed(i.allergens))}</span>` : ""}${productLine(lineFor(i))}${link(lineFor(i))}</span>
      <span class="muted small">${esc(shownAmount(i.line))}</span></label>`;
const listLines = (...how) => state.list.items.map((i) => listLine(i, ...how)).join("");

function listHtml(plan, store) {
  const ticked = tickedItems(plan.id);
  // With its prices fetched, the list can say which product we would buy there.
  const quote = state.plan?.id === plan.id ? state.comparison?.stores.find((q) => q.store === store && q.ok) : null;
  const lineFor = (i) => quote?.lines.find((l) => l.item === i.line);
  const unsure = (i) => {
    const l = lineFor(i);
    return l?.product ? l.status === "tjek" && !isApproved(quote.store, l.product) : i.gluten?.status === "uncertain";
  };
  return `
    <div class="stack" style="margin-bottom:12px"><a class="btn" data-leave="${esc(store)}" href="${STORE_URLS[store]}" target="_blank" rel="noopener noreferrer">Åbn ${esc(storeName(store))}</a>
      <button class="btn" data-action="copy-list">Kopiér listen</button></div>
    ${pantryNote()}
    <h3>Til madplanen</h3>
    <p class="muted small" data-ticks role="status"></p>
    <div class="card">${listLines(ticked, lineFor, unsure, (l) => remaLink(quote, l)) || `<p class="muted">Intet at købe.</p>`}</div>
    <div id="goods-list">${goodsTicks(plan, store)}</div>
    <p class="muted small">${ordinary() ? "" : "Tjek altid, at brød, mel, bagværk og havre er mærket glutenfri."}${allergies().length ? ` Læs alle etiketter for ${esc(listed(allergies()))}.` : ""}</p>`;
}

/** Straight to the product at REMA 1000, whose cart the app cannot fill. */
function remaLink(quote, l) {
  const p = l?.product;
  if (quote?.store !== "rema1000" || !p || !["ok", "tjek"].includes(l.status) || !/^\d+$/.test(p.id)) return "";
  return `<a class="made open" data-leave="rema1000" href="${STORE_URLS.rema1000}/varer/${p.id}" target="_blank" rel="noopener noreferrer">Åbn varen${p.quantity > 1 ? ` (${Number(p.quantity)} stk.)` : ""} ↗</a>`;
}

/** The list for a store whose cart the app cannot fill. */
async function storeListSheet(store) {
  const plan = state.plan;
  await busy("Henter indkøbslisten…", () => ensureList(plan));
  openSheet(`
    <h2>Indkøbsliste til ${esc(storeName(store))}</h2>
    <p class="muted" style="margin-top:0">${store === "rema1000" ? "REMA 1000 spærrer for login fra andre apps, så appen kan ikke fylde kurven." : `Appen er ikke logget ind på ${esc(storeName(store))}. Log ind under <b>Indstillinger → Butikker</b>, hvis appen skal fylde kurven.`}
      ${store === "rema1000" && state.comparison?.stores.some((q) => q.store === store && q.ok) ? "Tryk på <b>Åbn varen</b> ved hver vare, og læg den i kurven dér." : "Åbn butikken, og læg varerne i kurven dér."} Appen kan ikke se, om der ligger varer i kurven i forvejen.</p>
    ${listHtml(plan, store)}`);
  syncTicks();
}

document.addEventListener("focusin", (e) => { if (e.target.id === "invite-url") e.target.select(); });

const lineKey = (l) => l.grocery || l.item;
const byPrice = (lines) => [...lines].sort((a, b) => Number(b.product?.line_total || 0) - Number(a.product?.line_total || 0));
let cartOrder = null; // {of: plan and store, keys}: where each line stands while the cart is open

/** The dearest first. New prices do not move the lines under their hands: they are sorted again the
    next time the cart is opened. */
function dearestFirst(lines, of) {
  const sorted = byPrice(lines);
  if (!goods.open.cart || cartOrder?.of !== of) cartOrder = { of, keys: sorted.map(lineKey) };
  cartOrder.keys.push(...sorted.map(lineKey).filter((k) => !cartOrder.keys.includes(k)));
  return sorted.sort((a, b) => cartOrder.keys.indexOf(lineKey(a)) - cartOrder.keys.indexOf(lineKey(b)));
}

/** One tick for each line, shared by the household. */
const tickBox = (key, name, ticked, count = 1) => `<input type="checkbox" data-buy="${esc(key)}" data-n="${count}" aria-label="${esc(name)} er taget" ${ticked.has(key) ? "checked" : ""}>`;

/** The cart before any prices are found: what will be bought. */
function plainCart(plan) {
  if (state.offline) return "";
  if (state.list?.plan_id !== plan.id || state.listFor !== plan) {
    ensureList(plan).then(() => state.tab === "indkob" && state.plan === plan && redrawPrices()).catch(() => {});
    return `<h3>Kurven</h3>`;
  }
  const ticked = tickedItems(plan.id);
  if (plan.emptied && !(goodsHere() && goodsItems().length)) return `<h3>Kurven</h3>${emptiedCard()}`;
  const added = goodsHere() ? goodsItems().map((g) => ({ good: true, count: g.quantity, price: 0, html: goodsLine(g, ticked, shopStore()) })) : [];
  const count = state.list.items.length + packs(added.map((g) => ({ quantity: g.count })));
  return `<h3>Kurven</h3>${emptiedCard()}
    ${withSearch(`<details class="card" data-section="cart" ${goods.open.cart ? "open" : ""}><summary><span>${plural(count)} <span class="chip" data-ticks></span></span></summary>
      ${cartSearchField() || emptyAllButton()}
      ${dishFolds([...state.list.items.map((i) => ({ item: i.line, count: 1, price: 0, html: listLine(i, ticked) })), ...added])}</details>`, "i kurven", cartSearchAttrs())}`;
}

async function renderShop() {
  const plan = state.plan;
  lookInCarts(); // not awaited: the page is drawn again when it knows
  if (!plan) {
    $("#main").innerHTML = `<div class="hero"><div class="emo">🛒</div><h2>Lav en madplan først</h2>
      <p class="sub">Så finder vi den billigste butik til hele ugen.</p></div>
      <button class="btn primary" data-action="new-plan">Lav ugens madplan</button>
      <div id="goods">${goodsHtml()}</div>
      ${plainStores(true)}`;
    return;
  }
  if (!hasStoreLogin()) return renderShoppingList(plan);
  if (!state.comparisonLoaded) {
    $("#main").innerHTML = `<div class="center"><div class="spinner"></div></div>`;
    try { await loadComparison(); } catch { return; }
    if (state.tab !== "indkob") return;
    renderCta();
  }
  const nothing = plan.emptied && !plan.purchase && goodsHere() && !goodsItems().length;
  const c = nothing ? null : state.comparison; // fees for an empty cart say nothing
  const looking = findingPrices();
  if (nothing) {
    $("#main").innerHTML = `<div id="plain-cart">${plainCart(plan)}</div>
      <div id="goods">${goodsHtml()}</div>
      ${plainStores()}`;
    return;
  }
  if (!c) {
    const early = nightPricesHtml(looking);
    keepSearchField(() => { $("#main").innerHTML = `${askNote()}${early || `<div class="hero"><div class="emo">⚖️</div><h2>${looking ? "Finder den billigste butik…" : "Find den billigste butik"}</h2>
      <p class="sub">${looking ? "Det kan tage et minut. I kan bruge siden og ændre listen imens." : "Vi prissætter hele ugens indkøb i jeres butikker, inkl. levering, og ser hvad der er udsolgt."}</p></div>`}
      ${state.offline ? `<div class="note">Ingen forbindelse lige nu.</div>` : plan.purchase || weekOver(plan) ? `<button class="btn" data-action="compare" ${looking ? "disabled" : ""}>${looking ? "Finder priser…" : "Find priser"}</button>` : ""}
      <div id="goods">${goodsHtml()}</div>
      <div id="plain-cart">${plainCart(plan)}</div>
      ${plainStores()}`; });
    showTicks();
    return;
  }
  const sel = selectedQuote();
  const quotes = [...c.stores].sort((a, b) => (b.ok - a.ok) || Number(a.estimated_total) - Number(b.estimated_total));
  const cheapestOther = quotes.filter((q) => q.ok && sel && q.store !== sel.store)[0];

  const storeCards = quotes.map((q) => {
    if (!q.ok) {
      return `<div class="card store bad"><div class="radio"></div><div><b>${esc(storeName(q.store))}</b>
        <div class="facts">${esc(friendlyStoreError(q.error))}</div></div>${cartLink(q.store)}${storeCart(q.store)}</div>`;
    }
    const fees = Object.entries(q.fees || {}).map(([k, v]) => `${k} ${kr(v)}`).join(", ");
    return `<div class="card store ${q.store === sel?.store ? "sel" : ""}" data-action="pick-store" data-store="${esc(q.store)}">
      <div class="radio"></div>
      <div><b>${esc(storeName(q.store))}</b> ${q.store === c.recommended ? `<span class="chip green">Anbefalet</span>` : ""}
        ${q.delivery_mode === "pickup" ? `<span class="chip">Hentes selv${q.pickup_store ? ": " + esc(q.pickup_store) : ""}</span>` : ""}
        <div class="facts"><span>${fees ? "inkl. " + esc(fees) : "ingen gebyrer"}</span>
          ${q.missing.length ? `<span style="color:var(--red)">${q.missing.length} udsolgt</span>` : `<span>alt på lager</span>`}
          ${q.needs_check.length ? `<span style="color:var(--yellow)">${q.needs_check.length} tjek</span>` : ""}
          ${q.minimum_met === false ? `<span style="color:var(--red)">under minimum ${kr(q.minimum_order)}</span>` : ""}</div></div>
      <div class="total">${kr(q.total)}${cartLink(q.store)}</div>
      ${storeCart(q.store)}
    </div>`;
  });

  let detail = "";
  if (sel) {
    const tjek = sel.lines.filter((l) => l.status === "tjek");
    const missing = sel.lines.filter((l) => l.status === "mangler");
    const notGf = sel.lines.filter((l) => l.status === "ikke_glutenfri" && !l.withdrawn); // those have their own warning
    const ok = dearestFirst(inCart(sel), `${plan.id}|${sel.store}`);
    const ticked = tickedItems(plan.id);
    if (state.list?.plan_id !== plan.id) ensureList(plan).then(() => state.tab === "indkob" && renderShop()).catch(() => {});
    detail = `
      ${pantryNote()}
      ${tjek.length ? `<h3>${tjek.some(onlyGlutenDoubt) ? "Usikker på gluten" : "Tjek etiketten"}</h3>
        <p class="muted small">Kommer først i kurven, når I har sagt god for dem. Svaret huskes.</p>
        <div class="card">${tjek.map((l) => checkLine(sel.store, l)).join("")}</div>` : ""}
      ${favouritesMissing(sel)}
      ${missing.length ? `<h3>Udsolgt eller mangler</h3>
        <div class="card">${missing.map((l) => `<div class="line"><div>${goodsIcon(lineName(l.item), "", "s")}${esc(lineName(l.item))}
          <div class="p">${esc([shownAmount(l.item), l.note || "Ikke på lager lige nu"].filter(Boolean).join(" · "))}</div></div>${swapButton(sel.store, l, "Vælg selv")}</div>${insteadHtml(sel.store, l)}`).join("")}</div>` : ""}
      ${notGf.length ? `<h3>${allergies().length ? "Passer ikke til jer" : "Ikke glutenfri"}</h3>
        <div class="card">${notGf.map((l) => `<div class="line"><div>${goodsIcon(lineName(l.item), "", "s")}${esc(lineName(l.item))}
          <div class="p">${esc(l.note || "Kun varer med gluten fundet. Kommer ikke i kurven.")}</div></div><span class="chip red">${esc(listed(l.gluten?.allergens || []) || "gluten")}</span></div>`).join("")}</div>` : ""}
      <h3>Kurven</h3>
      ${emptiedCard()}
      ${withSearch(`<details class="card" data-section="cart" ${goods.open.cart ? "open" : ""}><summary><span>${plural(packs(ok))} · ${kr(linesPrice(ok))}<span class="chip" data-ticks></span></span></summary>
        ${cartSearchField() || emptyAllButton()}
        ${dishFolds(ok.map((l) => cartRow(sel.store, l, ticked)))}
      </details>`, "i kurven", cartSearchAttrs())}`;
  }

  setTimeout(() => { showTicks(); findInstead(sel); loadOrganic(sel); });
  keepSearchField(() => { $("#main").innerHTML = `
    ${weekOver(plan) ? "" : plan.purchase ? purchaseNote(plan) : cartNote()}
    ${withdrawnHtml(sel)}
    <div class="card total-card">
      <div class="muted small">Ugens indkøb${sel ? " hos " + esc(storeName(sel.store)) : ""}</div>
      <div class="big-total">${sel ? kr(sel.total) : "-"}</div>
      ${goodsShare(sel)}
      <div id="organic">${organicHtml(sel)}</div>
      ${cheapestOther && sel && Number(cheapestOther.total) > Number(sel.total)
        ? `<p class="muted small" style="margin:10px 0 0">Sparer ${kr(Number(cheapestOther.total) - Number(sel.total))} i forhold til ${esc(storeName(cheapestOther.store))}.</p>` : ""}
    </div>
    <h3>Butik</h3>
    ${storeCards.join("")}
    <div id="goods">${goodsHtml()}</div>
    ${detail}
    <button class="btn ghost" data-action="compare" ${looking ? "disabled" : ""}>${looking ? "Opdaterer priser og lager…" : "↻ Opdater priser og lager"}</button>`; });
}

// "bilkatogo: ... Kør: handle-mcp login bilkatogo" is for a terminal. Here the login is in the app.
function offerError(err) {
  const m = String(err).match(/handle-mcp login (\w+)/);
  return m ? `Log ind på ${storeName(m[1])} under Indstillinger → Butikker for at se tilbud derfra.` : err;
}

function friendlyStoreError(err) {
  if (!err) return "Kunne ikke hentes.";
  if (/403|region|forbidden/i.test(err)) return "Butikken afviser vores server lige nu.";
  if (/login|log ind|auth/i.test(err)) return "Log ind på butikken under Indstillinger → Butikker.";
  return err;
}

// A step's guide: one part per line, each starting with an icon (see src/madplan/guides.py).
const GUIDE_ICONS = { "🔪": "Sådan gør du", "👀": "Se efter", "💡": "Tip", "🧊": "Opbevaring", "🌾": "Gluten", "🔥": "Opvarmning" };
const GUIDE_CLASS = { "🔪": "how", "👀": "done", "💡": "tip", "🧊": "keep", "🌾": "gluten", "🔥": "heat" };

function guideHtml(text) {
  const mark = (t) => esc(t)
    .replace(/(\d+(?:[,-]\d+)*\s*(?:min|sek|timer?)\b)/g, `<span class="g-num">⏱️ $1</span>`)
    .replace(/((?:ca\.\s*)?\d+\s*°C)/g, `<span class="g-num">🌡️ $1</span>`)
    .replace(/(\d+(?:[,-]\d+)*\s*(?:cm|mm|dl|spsk|tsk)\b)/g, `<span class="nowrap">$1</span>`);
  const parts = []; // lines in a row with the same icon share one box
  for (const line of text.split("\n").filter((l) => l.trim())) {
    const icon = Object.keys(GUIDE_ICONS).find((i) => line.startsWith(i)) || "🔪";
    const body = line.startsWith(icon) ? line.slice(icon.length).trim() : line.trim();
    if (parts.at(-1)?.icon === icon) parts.at(-1).lines.push(body);
    else parts.push({ icon, lines: [body] });
  }
  return parts.map(({ icon, lines }) => `<div class="g-part g-${GUIDE_CLASS[icon]}"><span class="g-ico" aria-hidden="true">${icon}</span>
    <div><div class="g-label">${GUIDE_ICONS[icon]}</div>${lines.map((l) => `<p>${mark(l)}</p>`).join("")}</div></div>`).join("");
}

// Traces of gluten are fine with coeliac disease (Sundhedsstyrelsen), so only those who have said
// that they do not tolerate them are told.
const minTraces = () => allergies().includes("gluten");
const glutenReason = (g) => (minTraces() ? g?.reason : g?.reason?.replace(/^Kan indeholde spor af gluten\. /, "")) || "";
function traceChip(g) {
  return minTraces() && g?.trace && g.status === "safe" ? ` <span class="chip" title="${esc(g.reason)}">kan indeholde spor</span>` : "";
}

/** The cart was filled before the gluten was found, so the product is still in it. */
function inFilledCart(store, id) {
  const filled = savedCheckout();
  return !state.plan?.purchase && filled?.store === store && filled.added?.[id]
    ? `<div class="note red" style="margin:8px 0"><b>Den ligger i kurven, appen har fyldt.</b> Fyld kurven igen, eller fjern den hos butikken, før I betaler.</div>` : "";
}

/** Products you have approved that the app stopped, because the ingredient list names gluten. One
    that needs a new look at the label is shown with the others to check instead. */
function withdrawnHtml(q) {
  const lines = (q?.lines || []).filter((l) => l.withdrawn && l.withdrawn.id !== l.product?.id);
  if (!lines.length) return "";
  return `<h3>⚠️ Ikke længere godkendt</h3><div class="card">${lines.map((l) => {
    const w = l.withdrawn;
    const oldCart = inFilledCart(q.store, w.id);
    const other = l.product && `${[l.product.brand, calm(l.product.name)].filter(Boolean).join(" · ")}`;
    return `<div class="check"><div>${goodsIcon(w.name, "", "s")}<b>${esc([w.brand, calm(w.name)].filter(Boolean).join(" · "))}</b> <span class="chip red">${esc(listed(l.gluten?.allergens || []) || "gluten")}</span></div>
      <div class="muted small">${esc(w.reason)}</div>${declarationHtml(w, q.store)}
      ${oldCart}
      <div class="small">${other ? `Til ${esc(lineName(l.item))} har appen valgt <b>${esc(other)}</b> i stedet.${l.status === "tjek" ? " Tjek dens etiket." : ""}`
        : `${oldCart ? "" : "Den kommer ikke i kurven. "}${l.grocery ? "Vælg en anden vare." : "Appen fandt ingen anden her. Vælg selv en vare, eller byt retten ud."}`}</div>
      <div class="btns">${l.grocery ? `<button class="btn small primary" data-good="pick" data-id="${esc(l.grocery)}" data-store="${esc(q.store)}">Vælg en anden</button>` : ""}
        ${oldCart ? "" : `<button class="btn small" data-action="unapprove" data-store="${esc(q.store)}" data-id="${esc(w.id)}">Fjern godkendelsen</button>`}</div></div>`;
  }).join("")}</div>`;
}

async function unapprove(store, id) {
  await busy("Gemmer…", async () => {
    takeChecked(await api(`/profile/blocked-products/${encodeURIComponent(store)}/${encodeURIComponent(id)}`, { method: "POST" }));
  });
  for (const l of state.comparison?.stores.find((s) => s.store === store)?.lines || []) {
    if (l.withdrawn?.id === id) l.withdrawn = null;
  }
  await loadOrder(); // a filled cart may be out of date now
  toast("Godkendelsen er fjernet. Appen køber ikke varen.");
  afterCheckChange();
}

/** Nothing else to look for on this label: then they answer yes or no to gluten. */
const onlyGlutenDoubt = (l) => !ordinary() && !allergies().length && !l.gluten?.allergens?.length;

function checkLine(store, l) {
  const approved = isApproved(store, l.product);
  const p = l.product;
  return `<div class="check">
    <div>${productPic(store, p, goodsIcon(lineName(l.item)), "s")}<b>${esc(calm(p?.name) || lineName(l.item))}</b> ${p ? `<span class="muted small">${kr(p.line_total)}</span>` : ""}</div>
    ${p?.brand || shownSize(p?.size) ? `<div class="muted small">${esc([p.brand, shownSize(p.size)].filter(Boolean).join(" · "))}</div>` : ""}
    ${l.withdrawn?.id === p?.id && !approved
      ? `<div class="note red" style="margin:8px 0">⚠️ ${esc(l.gluten?.reason || l.note || "")}</div>${inFilledCart(store, p.id)}`
      : `<div class="muted small">${boughtFor(l.item, p) ? `Til ${esc(lineName(l.item))}. ` : ""}${esc(glutenReason(l.gluten) || l.note || "")}</div>`}
    ${declarationHtml(p, store)}
    <div class="btns">${approved
      ? `<span class="chip green">✓ Godkendt, kommer i kurven</span>`
      : p ? `<button class="btn small primary" data-action="approve" data-store="${esc(store)}" data-item="${esc(l.item)}" data-id="${esc(p.id)}">✓ ${onlyGlutenDoubt(l) ? "Uden gluten" : "Etiketten er i orden"}</button>
             <button class="btn small danger" data-action="block" data-store="${esc(store)}" data-item="${esc(l.item)}" data-id="${esc(p.id)}">${onlyGlutenDoubt(l) ? "✗ Har gluten" : "Aldrig denne"}</button>` : ""}
      ${swapButton(store, l)}</div>
  </div>`;
}

/** ``again``: ask the stores about everything, also what they answered a moment ago. */
async function compare(again = false) {
  if (!(await unlockStores())) return;
  if (!state.plan) return;
  if (findingPrices()) return priceLook.promise;
  const { id } = state.plan;
  const look = { id };
  priceLook = look;
  const current = () => priceLook === look && state.plan?.id === id;
  if (!state.comparison) showNightPrices(look, current); // not awaited: the stores are asked meanwhile
  look.promise = (async () => {
    let error = null;
    try {
      const fresh = await freshPrices(id, current, again);
      if (current()) Object.assign(state, { comparison: fresh, comparisonLoaded: true, nightPrices: null });
    } catch (err) { error = err; }
    const shown = current();
    if (priceLook === look) priceLook = null;
    if (!shown || error?.status === 401) return; // another week, or the login is shown
    if (state.order) await loadOrder().catch(() => {}); // something in the cart may no longer be safe
    if (state.plan?.id !== id) return;
    toast(error ? error.message || String(error) : "Priser og lager er opdateret", !!error);
    if (!error && !goodsPriced()) priceGoods(); // changed while the stores were asked
    redrawPrices();
  })();
  redrawPrices();
  return look.promise;
}

/** The night's prices at once, only to look at. They are kept apart from state.comparison, so
 *  nothing can be put in a cart, approved or swapped from them. */
async function showNightPrices(look, current) {
  try {
    const { stores } = await api(`/plans/${look.id}/night-prices`);
    if (!stores.length || !current() || state.comparison) return;
    state.nightPrices = { plan: look.id, stores };
    redrawPrices();
  } catch { /* the stores' own answer is on its way */ }
}

function nightPricesHtml(looking) {
  const night = state.nightPrices;
  if (!night || night.plan !== state.plan?.id) return "";
  const stores = [...night.stores].sort((a, b) => Number(a.estimated_total) - Number(b.estimated_total));
  const from = when(stores.map((q) => q.prices_from).sort()[0]);
  return `<div class="card" id="night-prices"><h3 style="margin-top:0">Foreløbige priser</h3>
    <p class="muted small">Hentet ${esc(from)}, uden levering og daglivarer. ${looking ? "Appen tjekker pris og lager hos butikkerne nu." : "Butikkerne er ikke tjekket. Tryk på Find priser, før I handler."}</p>
    ${stores.map((q) => `<details data-section="night-${esc(q.store)}" ${goods.open[`night-${q.store}`] ? "open" : ""}>
      <summary><span>${esc(storeName(q.store))} · ca. ${kr(q.products_total)}<small class="made">${plural(q.lines.length)}${q.not_found.length ? ` · ${q.not_found.length} ikke fundet` : ""}</small></span></summary>
      ${byPrice(q.lines).map((l) => `<div class="line"><div>${goodsIcon(lineName(l.item), "", "s")}${esc(calm(l.product.name))} ${l.product.quantity > 1 ? `<b>× ${l.product.quantity}</b>` : ""}
        ${l.check ? checkMark() : ""}
        <div class="p">${esc([l.product.brand, shownSize(l.product.size), boughtFor(l.item, l.product)].filter(Boolean).join(" · "))}</div></div><span class="price">${kr(l.product.line_total)}</span></div>`).join("")}
      ${q.not_found.length ? `<p class="muted small">Ikke fundet endnu: ${esc(q.not_found.map(lineName).join(", "))}.</p>` : ""}
    </details>`).join("")}</div>`;
}

const PRICE_WAIT = 180e3; // most answer within a minute. Then the button is free again
let priceLook = null; // the look at prices and stock that is running: {id: the plan, promise}
const findingPrices = () => !!priceLook && priceLook.id === state.plan?.id;

/** The server says 409 when they changed something the prices depend on meanwhile: ask again, so
    an old answer never replaces their change. */
async function freshPrices(id, current, again) {
  for (let left = 2; ; left--) {
    try {
      return await api(`/plans/${id}/compare${again ? "?again=true" : ""}`, { method: "POST", unlocked: true, timeout: PRICE_WAIT });
    } catch (err) {
      if (err.status !== 409 || !left || !current()) throw err;
    }
  }
}

/** Draw again under their hands: the goods they may be changing stay at the same place. */
function redrawPrices() {
  if ($("#tabs").hidden || guide.kind || !["uge", "indkob"].includes(state.tab)) return;
  const top = () => $("#goods")?.getBoundingClientRect().top;
  const before = window.scrollY > 0 ? top() : undefined;
  render();
  if (before !== undefined && top() !== undefined) window.scrollBy(0, top() - before);
}

function findLine(store, item, id) {
  return state.comparison.stores.find((s) => s.store === store)?.lines.find((l) => l.item === item && l.product?.id === id);
}

function afterCheckChange() {
  if ($("#order-sheet")) orderSheet();
  render();
}

// Only the checked products: other settings may have edits that are not saved yet.
function takeChecked({ approved_products, blocked_products }) {
  for (const p of [state.profile, state.savedProfile]) Object.assign(p, clone({ approved_products, blocked_products }));
}

async function approve(store, item, id) {
  const l = findLine(store, item, id);
  if (!l?.product) return;
  await busy("Gemmer…", async () => {
    takeChecked(await api("/profile/approved-products", {
      method: "POST", body: { store, product_id: l.product.id, name: l.product.name, brand: l.product.brand, known_gluten: l.product.names || null, checked_for: allergies(), declaration: l.product.declaration || declared.get(`${store}:${l.product.id}`) || null },
    }));
  });
  await loadOrder(); // a filled cart may be out of date now
  toast("Godkendt. Appen husker varen.");
  afterCheckChange();
}

/** Other products for what they said no to, once they are done answering: they can still undo. */
const refusals = { timer: null, plan: false, goods: false };
function findOthers(l) {
  refusals[l.grocery ? "goods" : "plan"] = true;
  clearTimeout(refusals.timer);
  refusals.timer = setTimeout(async () => {
    const { plan, goods: ours } = refusals;
    Object.assign(refusals, { plan: false, goods: false });
    try {
      if (plan) await compare();
      if (ours) await priceGoods();
      if ($("#order-sheet")) orderSheet();
    } catch (err) { toast(err.message || String(err), true); }
  }, 5000);
}

async function block(store, item, id) {
  const l = findLine(store, item, id);
  if (!l?.product) return;
  const path = `/profile/blocked-products/${encodeURIComponent(store)}/${encodeURIComponent(l.product.id)}`;
  const before = { status: l.status, note: l.note };
  await busy("Gemmer…", async () => takeChecked(await api(path, { method: "POST" })));
  l.status = "ikke_glutenfri";
  l.note = "I har sagt nej til varen. Appen finder en anden.";
  await loadOrder(); // a filled cart may be out of date now
  toast("Varen købes ikke. Appen finder en anden.", false, { text: "Fortryd", async run() {
    takeChecked(await api(path, { method: "DELETE" }));
    Object.assign(l, before);
    await loadOrder();
    afterCheckChange();
  } });
  afterCheckChange();
  findOthers(l);
}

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

/** One person: who they are (``about``), and what they cannot or will not eat (``food``). */
function memberCard(m, i, { about = true, food = true, remove = true } = {}) {
  return `<div class="member">
    ${about ? `<div class="row"><input type="text" value="${esc(m.name)}" data-member="${i}" data-field="name" maxlength="60" placeholder="Navn" aria-label="Navn">
      ${remove ? `<button class="btn small danger" style="flex:none" data-action="member-del" data-i="${i}" aria-label="Fjern ${esc(m.name)}">✕</button>` : ""}</div>
    ${choices(`age-${i}`, "Alder", AGE_GROUPS, m.age_group, { attrs: `data-member="${i}" data-field="age_group"` })}
    ${m.age_group === "baby" ? `<p class="muted small" style="margin:6px 0 0">Spiser med: en lille portion. ${BABY_FOOD} Vælg <b>Småbarn</b>, når barnet fylder 1 år.</p>` : ""}
    ${m.age_group !== "baby" ? `<label class="toggle"><span>Madpakke på hverdage</span><input type="checkbox" data-member="${i}" data-field="madpakke" ${m.madpakke ? "checked" : ""}></label>` : ""}`
    : `<b>${esc(m.name)}</b>`}
    ${food ? dietPicker(m, i) + allergyPicker(m, i, !!guide.kind) : ""}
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
  people: (show) => `<div class="card">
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

  taste: () => `${chipEditor("likes", "Kan lide 😋", "fx laks, mexicansk, kylling")}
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
      <label class="toggle"><span>Nem mad<small>Mere købes færdigt eller skåret.</small></span>
        <input type="checkbox" data-rule="easy" ${r.easy ? "checked" : ""}></label>
      <label class="toggle"><span>Aldrig suppe<small>Appen foreslår ikke supper.</small></span>
        <input type="checkbox" data-rule="no_soup" ${r.no_soup ? "checked" : ""}></label>
      ${stepper("plan_days", "📅 Dage i madplanen", 14)}
      ${stepper("ready_dinners", "🍕 Dage med færdigret")}
      ${diet() ? "" : `<details class="allergies" data-row="advice" ${openRows.has("advice") ? "open" : ""}><summary><span>Kostråd</span><small>🐟 ${r.fish_dinners} · 🫘 ${r.vegetarian_dinners} · 🥩 højst ${r.max_red_meat_dinners}</small></summary>
        ${stepper("fish_dinners", "🐟 Fiskeaftener, mindst")}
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
      ${chipEditor("wishes", "Ønsker 💡", "fx tacos fredag eller noget med laks", { note: "Kommer mindst hver 14. dag" })}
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
    ${settingsRow("login", "🔑 Login og deling", state.me?.recovery === false ? "⚠️ I mangler en genoprettelseskode" : "Passkeys, partner og genoprettelseskode", `
      <div class="card" id="passkeys"><p class="muted small">Henter…</p></div>`)}
    ${adminButton()}

    ${installHint(true)}
    <button class="btn" data-action="logout">Log ud på denne telefon</button>
    <p class="muted small center">Ændringer gemmes automatisk.</p>`;

  bindSettingsInputs();
  renderPasskeys();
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

// Install hint ------------------------------------------------------------------------------

let installEvent = null;
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  installEvent = e;
  if (state.tab === "uge" || state.tab === "os") render();
});
const standalone = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone;

function installHint(always = false) {
  if (standalone()) return "";
  if (!always && localStorage.getItem("madplan.hideInstall")) return "";
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const body = installEvent
    ? `<button class="btn small" data-action="install">Installer appen</button>`
    : ios
      ? `I Safari: tryk på <b>Del</b> <span aria-hidden="true">⬆️</span> og vælg <b>Føj til hjemmeskærm</b>.`
      : `I Chrome: tryk på <b>⋮</b> og vælg <b>Installer app</b> eller <b>Føj til startskærm</b>.`;
  return `<div class="note green" style="display:flex;gap:10px;align-items:flex-start">
    <span style="flex:1">📱 Læg appen på hjemmeskærmen. ${body}</span>
    ${always ? "" : `<button class="sheet-x" style="position:static;flex:none;width:28px;height:28px;background:transparent" data-action="hide-install" aria-label="Skjul">✕</button>`}</div>`;
}

// Events ------------------------------------------------------------------------------------

document.addEventListener("click", async (e) => {
  if (e.target.closest("[data-cart-link]")) return; // the link opens by itself, and the card under it is not chosen
  const leaving = e.target.closest("[data-leave]");
  if (leaving && state.plan) return void rememberSent(leaving.dataset.leave); // the link opens by itself
  const tabBtn = e.target.closest("[data-tab]");
  if (tabBtn) return show(tabBtn.dataset.tab);
  const link = e.target.closest("[data-tab-link]");
  if (link) { e.preventDefault(); closeSheet(); return show(link.dataset.tabLink); }
  const el = e.target.closest("[data-action]");
  if (!el) return;
  const a = el.dataset.action;
  const p = state.profile;
  try {
    if (a.startsWith("ret-")) return void (await recipeAction(el));
    if (await adminAction(el)) return;
    switch (a) {
      case "close-sheet": return closeSheet();
      case "retry": return start();
      case "reload": return location.reload();
      case "new-plan": e.preventDefault(); return newPlanSheet(el.dataset.start || null, Number(el.dataset.max) || null);
      case "weeks": return weeksSheet();
      case "older-weeks": el.disabled = true; await loadOlderPlans(); return weeksSheet();
      case "week-today": return showWeek(mondayOf(todayIso()));
      case "week-go": e.preventDefault(); closeSheet(); return goToPlan(el.dataset.id);
      case "week-step": return await stepWeek(Number(el.dataset.d));
      case "bought":
        e.preventDefault();
        await markBought(el.dataset.id || state.plan.id, true, el.dataset.store || null);
        return el.dataset.reopen ? newPlanSheet(state.npStart) : undefined;
      case "not-bought": e.preventDefault(); return await markBought(el.dataset.id || state.plan.id, false);
      case "make-plan": return await makePlan();
      case "skip-day": closeSheet(); return await skipDay(Number(el.dataset.day));
      case "open-dinner": return await openDinner(Number(el.dataset.day));
      case "ready": return readySheet(Number(el.dataset.day));
      case "swap": return await swapDinner(Number(el.dataset.day), el.dataset.recipe, el.dataset.rye);
      case "find-dish": return await findDish();
      case "find-filter": state.find.filter = el.dataset.kind; return findSheet();
      case "find-open": return dishSheet(el.dataset.recipe);
      case "find-back": return findSheet();
      case "dish-portions": return dishPortions(el.dataset.id, Number(el.dataset.d));
      case "portions": return changePortions(el);
      case "basis": return await toggleBasis(el);
      case "buy-ingredient": return await toggleBuy(el);
      case "dish-add": return await addDish(el.dataset.recipe);
      case "dish-swap": return await swapDinner(dishDay(), el.dataset.recipe);
      case "open-extra": return await openExtra(el.dataset.id);
      case "extra-remove": return await removeExtra(el.dataset.id);
      case "own-new": return ownSheet();
      case "ai": return aiSheet();
      case "ai-example": $("#ai-wish").value = el.textContent.trim(); return;
      case "ai-ask": return await askAi();
      case "ai-open": return await openAi(el.dataset.kind, Number(el.dataset.i));
      case "ai-edit": return editAi(Number(el.dataset.i));
      case "ai-use": return await useAi(el.dataset.kind, Number(el.dataset.i), el.dataset.how);
      case "own-edit": return ownSheet(await loadRecipe(el.dataset.recipe));
      case "own-check": return await checkOwn();
      case "own-save": return await saveOwn();
      case "own-delete": return await deleteOwn(el.dataset.recipe);
      case "choose": return await chooseDinner(Number(el.dataset.day));
      case "offer-store": state.offerStore = el.dataset.store; return render();
      case "reload-offers": return await reloadOffers();
      case "offers-more": {
        const { id } = el.dataset;
        state.offersOpen.has(id) ? state.offersOpen.delete(id) : state.offersOpen.add(id);
        $("#offer-list").innerHTML = offerList();
        return;
      }
      case "open-offer": return openOffer(el.dataset.store, el.dataset.id);
      case "cook-step": case "cook-done": return cookTap(el);
      case "compare": return await compare(!!state.comparison); // with prices in sight, they want new ones
      case "pick-store": pickStore(el.dataset.store); return render();
      case "empty-show": e.preventDefault(); return await emptyShowSheet(el.dataset.store);
      case "cart-check": e.preventDefault(); if (await unlockStores()) await busy("Ser i kurven…", checkCart); return;
      case "pay":
        if (cartIsFresh() && seenCart().status === "filled" && !seenCart().short?.length) { // the link opens by itself
          return void rememberSent(savedCheckout().store);
        }
        e.preventDefault();
        return await payCheck();
      case "empty-yes": return await emptyCart(el.dataset.store, !!el.dataset.reset);
      case "empty-all": return await emptyAllSheet();
      case "empty-all-yes": return await emptyAll(el.dataset.stores);
      case "cart-back": return await cartBack();
      case "budget": return changeBudget(Number(el.dataset.d));
      case "push-on": return await pushOn();
      case "push-off": await busy("Slår fra…", pushOff); return renderPush();
      case "push-test": return await pushTest();
      case "store-list": return await storeListSheet(el.dataset.store);
      case "approve": return await approve(el.dataset.store, el.dataset.item, el.dataset.id);
      case "unapprove": return await unapprove(el.dataset.store, el.dataset.id);
      case "block": return await block(el.dataset.store, el.dataset.item, el.dataset.id);
      case "order": return await order();
      case "fill": return await fillCart();
      case "own-one": return markOwn(el.dataset.id);
      case "own-all": return markOwn();
      case "fill-again": return await order(true);
      case "refill":
        e.preventDefault();
        // Without prices nothing is filled yet: they are found first, and then they press again.
        if (!(state.comparisonLoaded && !state.comparison) && !confirm("Fylde kurven igen? Varerne fra appen erstattes, så intet kommer med to gange.")) return;
        if (el.dataset.store) pickStore(el.dataset.store);
        return await order(true);
      case "taste": return await rateDinner(Number(el.dataset.day), el.dataset.list);
      case "np-step": {
        const b = $("#" + el.dataset.target);
        const max = ["np-rye", "np-ready"].includes(b.id) ? Number($("#np-days").textContent) : Number(el.dataset.max);
        b.textContent = Math.min(max, Math.max(0, Number(b.textContent) + Number(el.dataset.d)));
        return;
      }
      case "leftovers": return await setLeftovers(Number(el.dataset.day), el.dataset.on === "1");
      case "np-days": {
        const b = $("#np-days");
        b.textContent = Math.min(state.npMax || 14, Math.max(1, Number(b.textContent) + Number(el.dataset.d)));
        for (const id of ["#np-rye", "#np-ready"]) $(id).textContent = Math.min(Number(b.textContent), Number($(id).textContent));
        return;
      }
      case "hide-share": localStorage.setItem("madplan.hideShare", "1"); return render();
      case "tick": if (e.target.closest("[data-good], [data-why]")) return; // those have their own answer
        return el.classList.toggle("done");
      case "more": {
        const li = el.closest("li");
        const guide = li.querySelector(".guide");
        const btn = li.querySelector(".more");
        guide.hidden = !guide.hidden;
        btn.textContent = guide.hidden ? "💡 Mere vejledning ▾" : "Skjul vejledning ▴";
        btn.setAttribute("aria-expanded", String(!guide.hidden));
        return;
      }
      case "chip-del": chipList(el.dataset.key).splice(Number(el.dataset.i), 1); chipsChanged(el.dataset.key); return renderSettings();
      case "step": {
        const r = p.rules, k = el.dataset.key;
        r[k] = Math.min(k === "plan_days" ? 14 : 7, Math.max(k === "plan_days" ? 1 : 0, (r[k] ?? 7) + Number(el.dataset.d)));
        saveSoon();
        return renderSettings();
      }
      case "member-add":
        p.members.push({ name: `Person ${p.members.length + 1}`, age_group: "voksen", age_checked: null, celiac: false, allergies: [], avoids: [], madpakke: false, dislikes: [] });
        saveProfile();
        return renderSettings();
      case "baby-older":
      case "baby-still": {
        const m = p.members[Number(el.dataset.i)];
        const older = el.dataset.action === "baby-older";
        if (older) m.age_group = "småbarn";
        m.age_checked = older ? null : addDays(todayIso(), -91);
        renderWeek();
        return void saveProfile(older ? "Gemt ✓ Næste madplan får en større portion" : "Gemt ✓");
      }
      case "gluten-goods": {
        const to = el.dataset.how === "ordinary";
        if (to === ordinary() || p.members.some(hasGluten)) return;
        if (to && !confirm("Tåler alle i husstanden gluten? Så vælger appen almindelige varer og retter med gluten og tjekker ikke for gluten.")) return;
        p.ordinary_goods = to;
        showGlutenFree();
        document.querySelector(`[data-action=gluten-goods][data-how="${el.dataset.how}"]`)?.focus({ preventScroll: true });
        forgetFood();
        return void saveProfile().then(forgetFood);
      }
      case "member-gluten": return void (await pickGluten(el));
      case "member-allergy": return void (await pickAllergy(el));
      case "member-del":
        if (p.members.length <= 1) return toast("Der skal være mindst én person", true);
        if (!confirm(`Fjern ${p.members[Number(el.dataset.i)].name}?`)) return;
        p.members.splice(Number(el.dataset.i), 1); forgetFood(); saveProfile().then(forgetFood);
        return renderSettings();
      case "approved-del": p.approved_products.splice(Number(el.dataset.i), 1); saveProfile(); return renderSettings();
      case "blocked-del": p.blocked_products.splice(Number(el.dataset.i), 1); saveProfile(); return renderSettings();
      case "install":
        if (installEvent) { installEvent.prompt(); installEvent = null; }
        return;
      case "hide-install": localStorage.setItem("madplan.hideInstall", "1"); return render();
      case "passkey-login":
        try {
          await busy("Logger ind…", loginWithPasskey);
        } catch { return; }
        return start();
      case "store-login": return storeLoginSheet(el.dataset.store);
      case "rema-pick": return remaPickSheet();
      case "rema-choose":
        await busy("Gemmer butikken…", () => api("/rema-store", { method: "PUT", body: { id: Number(el.dataset.id) } }));
        closeSheet();
        toast("Butik valgt ✓");
        return state.tab === "os" ? renderStoreLogins() : undefined;
      case "passkey-offer": return offerPasskeySheet();
      case "setup": {
        const name = ($("#setup-name")?.value || "").trim() || defaultDeviceName();
        const code = await busy("Opretter passkey…", () => createPasskey(name, { setup: true }));
        await start();
        if (code) showRecoveryCode(code, true);
        return;
      }
      case "rc-copy":
        try { await navigator.clipboard.writeText($("#rc").textContent); toast("Kopieret"); }
        catch { toast("Markér og kopiér koden", true); }
        return;
      case "rc-new":
        if (!confirm("Lave en ny genoprettelseskode? Den gamle holder op med at virke.")) return;
        {
          const { recovery_code: code } = await busy("Laver kode…", () => api("/auth/recovery-code", { method: "POST" }));
          if (state.me) state.me.recovery = true;
          $("#no-recovery")?.remove();
          return showRecoveryCode(code);
        }
      case "passkey-create": {
        const name = ($("#pk-name")?.value || "").trim() || defaultDeviceName();
        closeSheet();
        await busy("Opretter passkey…", () => createPasskey(name));
        toast("Passkey oprettet ✓ Næste gang logger du ind med den.");
        return state.tab === "os" ? renderSettings() : undefined;
      }
      case "passkey-del":
        if (!confirm(`Fjern "${el.dataset.name}"? Den telefon bliver logget ud og kan ikke længere se jeres madplan.`)) return;
        await busy("Fjerner…", () => api(`/auth/passkeys/${encodeURIComponent(el.dataset.id)}`, { method: "DELETE" }));
        renderSettings();
        return openSheet(`<h2>${esc(el.dataset.name)} er fjernet</h2>
          <p style="margin-top:0">Har personen kendt jeres genoprettelseskode, kan den bruges til at komme ind igen. Lav en ny, så virker den gamle ikke.</p>
          <div class="stack"><button class="btn primary" data-action="rc-new">Lav ny genoprettelseskode</button>
          <button class="btn" data-action="close-sheet">Det er ikke nødvendigt</button></div>`);
      case "invite": return await invite();
      case "invite-cancel":
        await busy("Sletter linket…", () => api(`/auth/invites/${encodeURIComponent(el.dataset.id)}`, { method: "DELETE" }));
        toast("Linket virker ikke længere");
        return renderPasskeys();
      case "guide-open": return openGuide("household");
      case "guide-next": return await guideNext();
      case "guide-back": return guideBack();
      case "guide-skip": return await guideSkip();
      case "guide-close": return await guideClose();
      case "guide-me": return guideMe(el.dataset.i);
      case "guide-plan": show("uge"); return newPlanSheet();
      case "household-del": {
        if (!confirm("Slette jeres madplan, indstillinger og passkeys? Det kan ikke fortrydes.")) return;
        await busy("Sletter…", () => api("/households/me", { method: "DELETE" }));
        for (const k of [TOKEN_KEY, "madplan.plan", TICKS_KEY, LIST_KEY]) localStorage.removeItem(k);
        return location.reload();
      }
      case "vault-clear":
        if (!confirm("Slette jeres butikslogin fra serveren? I skal logge ind på butikkerne igen.")) return;
        await busy("Sletter…", () => api("/vault", { method: "DELETE" }));
        Vault.lock();
        await loadSealed();
        closeSheet();
        return render();
      case "store-logout":
        if (!confirm(`Log ud af ${storeName(el.dataset.store)}? Så kan appen ikke fylde kurven dér, før I logger ind igen.`)) return;
        await busy("Logger ud…", () => api(`/store-logins/${el.dataset.store}`, { method: "DELETE" }));
        forgetOffers();
        await loadSealed();
        toast("Login slettet fra serveren ✓");
        return renderStoreLogins();
      case "confirm-plan": return await confirmPlan();
      case "sent-no": e.preventDefault(); return await notBoughtYet();
      case "go-recipes": return show("retter");
      case "copy-list": {
        const done = tickedItems(state.plan.id);
        const text = state.list.items.filter((i) => !done.has(i.line)).map((i) => `${i.name} ${shownAmount(i.line)}`.trim()).concat(goodsText(done)).join("\n");
        try { await navigator.clipboard.writeText(text); toast("Kopieret"); } catch { toast("Kunne ikke kopiere", true); }
        return;
      }
      case "invite-share":
        try { await navigator.share({ title: "Madplan", url: $("#invite-url").value }); } catch { /* cancelled */ }
        return;
      case "invite-copy":
        try { await navigator.clipboard.writeText($("#invite-url").value); toast("Kopieret"); }
        catch { $("#invite-url").select(); toast("Markér og kopiér linket"); }
        return;
      case "logout":
        if (!confirm("Log ud på denne telefon?")) return;
        await pushOff().catch(() => {}); // before the login is gone
        try { await api("/auth/logout", { method: "POST" }); } catch { /* already logged out */ }
        for (const k of [TOKEN_KEY, "madplan.plan", TICKS_KEY, LIST_KEY]) localStorage.removeItem(k);
        Vault.lock();
        return showLogin();
    }
  } catch (err) {
    if (err && err.status === undefined) toast(String(err.message || err), true);
  }
});

// A login link pasted into an open tab only changes the part after #, so the page does not reload.
window.addEventListener("hashchange", () => { if (/kode=|tilmeld=|ny=/.test(location.hash)) start(); });
window.addEventListener("online", () => { if (state.offline) start(); });

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

start();
