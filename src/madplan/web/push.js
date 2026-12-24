"use strict";
// Reminders on this phone, also when the app is closed. Each phone turns them on and off itself.

const PUSH_KINDS = [
  ["thaw", "Tag op af fryseren", "Dagen før I skal bruge det."],
  ["shop", "Bestil varerne", "To dage før madplanen begynder, hvis de ikke er købt. Nævner også det, I snart mangler."],
  ["plan", "Lav en ny madplan", "To dage før den, I har, slutter."],
];
const PUSH_HOURS = [[8, "Kl. 8"], [12, "Kl. 12"], [16, "Kl. 16"], [18, "Kl. 18"], [20, "Kl. 20"]];

const pushSupported = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
/** An iPhone only has them once the app is on the home screen. */
const needsInstall = () => !pushSupported() && /iPhone|iPad/.test(navigator.userAgent);

async function thisPhone() {
  const worker = await navigator.serviceWorker.getRegistration();
  return worker ? worker.pushManager.getSubscription() : null;
}

async function renderPush() {
  if (!$("#push")) return;
  let html = `<p class="muted small">Læg først appen på hjemmeskærmen: tryk på Del, og vælg <b>Føj til hjemmeskærm</b>. Åbn den derfra, og slå påmindelser til her.</p>`;
  let mine = null;
  if (pushSupported()) {
    try {
      const phone = await thisPhone();
      mine = phone && await api("/push/mine", { method: "POST", body: { endpoint: phone.endpoint } });
    } catch (err) { if (err.status === 401) return; }
    html = mine ? `
      ${PUSH_KINDS.map(([kind, title, when]) => `<label class="toggle"><span>${title}<small>${when}</small></span>
        <input type="checkbox" data-push="${kind}" ${mine.kinds.includes(kind) ? "checked" : ""}></label>`).join("")}
      ${choices("push-hour", "Hvornår på dagen", PUSH_HOURS, mine.hour, { attrs: "data-push-hour", other: (h) => `Kl. ${h}` })}
      <div class="stack"><button class="btn" data-action="push-test">Send en prøve</button>
        <button class="btn" data-action="push-off">Slå fra på denne telefon</button></div>`
      : `<p class="muted small" style="margin-top:0">Få besked, når noget skal op af fryseren, når varerne skal bestilles, og når I mangler en madplan. Beskeden kan ses på en låst telefon, så den nævner aldrig gluten eller allergi.</p>
        <button class="btn primary" data-action="push-on">🔔 Slå til på denne telefon</button>`;
  }
  const el = $("#push"); // it may be a new one now
  if (!el) return;
  el.innerHTML = html;
  const now = $("[data-row=push] > summary small");
  if (now) now.textContent = mine ? `Til på denne telefon · kl. ${mine.hour}` : "Fra på denne telefon";
}

async function savePush(phone, kinds, hour) {
  const { endpoint, keys } = phone.toJSON();
  await api("/push", { method: "PUT", body: { endpoint, p256dh: keys.p256dh, auth: keys.auth, kinds, hour } });
}

async function pushOn() {
  // First of all, while the phone still knows that somebody tapped.
  if (await Notification.requestPermission() !== "granted") {
    return toast("Telefonen tillader ikke beskeder fra appen. Slå dem til i telefonens indstillinger.", true);
  }
  await busy("Slår til…", async () => {
    const { key } = await api("/push");
    const worker = await navigator.serviceWorker.ready;
    await (await worker.pushManager.getSubscription())?.unsubscribe(); // it may be for an old key
    let phone;
    try {
      phone = await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBuf(key) });
    } catch {
      throw new Error("Telefonen kunne ikke slå beskeder til. Prøv igen om lidt.");
    }
    try {
      await savePush(phone, PUSH_KINDS.map(([kind]) => kind), 18);
    } catch (err) {
      await phone.unsubscribe();
      throw err;
    }
  });
  toast("Påmindelser er slået til ✓");
  return renderPush();
}

async function pushOff() {
  if (!pushSupported()) return;
  const phone = await thisPhone();
  if (!phone) return;
  const { endpoint } = phone;
  await phone.unsubscribe(); // first: then nothing can come, whatever the server says
  await api("/push/off", { method: "POST", body: { endpoint } });
}

async function pushTest() {
  const phone = await thisPhone();
  try {
    await busy("Sender…", () => api("/push/test", { method: "POST", body: { endpoint: phone?.endpoint || "" } }));
  } catch { return renderPush(); } // busy showed the error
  toast("Sendt. Den kommer om et øjeblik.");
}

// One at a time, each with what is chosen by then, so two quick taps never end as the first one.
let pushSaving = Promise.resolve();
document.addEventListener("change", (e) => {
  if (e.target.closest?.("#push")) pushSaving = pushSaving.then(pushChanged);
});

async function pushChanged() {
  if (!$("[data-push-hour]:checked")) return; // they have left the page
  try {
    const phone = await thisPhone();
    const kinds = [...document.querySelectorAll("[data-push]:checked")].map((el) => el.dataset.push);
    const hour = Number($("[data-push-hour]:checked").value);
    if (!phone) return renderPush();
    await savePush(phone, kinds, hour);
    const now = $("[data-row=push] > summary small");
    if (now) now.textContent = `Til på denne telefon · kl. ${hour}`;
  } catch (err) {
    if (err.status !== 401) toast(err.message, true);
    renderPush();
  }
}
