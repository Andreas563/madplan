// What every screen uses: the state, calls to the API and small UI helpers.
// Plain JavaScript, no build step: the files share one scope and load in the order of index.html.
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
