// The menus on the shopping page: Drikkevarer, Dagligvarer, Færdigretter, Sødt og salt, which can
// be hidden, and Baby og barn, which is there when the household has one. They look and work the same: turn on a field, tap a product to add it, and tap
// again for one more. The magnifier searches in that menu only. Everything is from the store chosen
// above them, from the night's catalogue. Loaded before app.js.
"use strict";

const MENUS = [
  { key: "drikkevarer", name: "Drikkevarer", icon: "Sodavand" },
  { key: "dagligvarer", name: "Dagligvarer", icon: "Mælk" },
  { key: "boern", name: "Baby og barn", icon: "Bleer" },
  { key: "faerdigretter", name: "Færdigretter", icon: "Pizza" },
  { key: "soedtogsalt", name: "Sødt og salt", icon: "Vingummi" },
].map((m) => ({ ...m, on: new Set(), asked: null, answer: null, error: "", more: false, search: false, text: "" }));
const menu = { fields: null, asking: false, store: null };
const menuOf = (section) => MENUS.find((m) => `menu-${m.key}` === section);

/** The one store this shopping is from: the one its prices are shown for, else the one they prefer.
    What is added after a purchase is for the next shopping.
    Everything that finds or adds a product asks here, so a shopping is never split. */
function shopStore() {
  const stores = state.profile?.stores || [];
  return [state.plan && !state.plan.purchase ? selectedStore() : menu.store, state.profile?.home_store].find((s) => stores.includes(s)) || stores[0];
}

/** Move the whole shopping to another store. */
function moveShopping(store) {
  menu.store = store;
  if (!state.plan?.purchase) pickStore(store);
}

/** ``links``: with the way to each store's own cart. */
const storeTabs = (attrs, links = false) => {
  const { stores } = state.profile;
  if (stores.length < 2) return links && stores.length ? `<div class="filters menu-stores"><span class="store-tab"><button class="on" disabled>${esc(storeName(stores[0]))}</button>${cartLink(stores[0])}</span></div>` : "";
  return `<div class="filters menu-stores ${links ? "linked" : ""}" role="group" aria-label="Butik">${stores.map((s) =>
    `${links ? `<span class="store-tab">` : ""}<button ${attrs(esc(s))} aria-pressed="${s === shopStore()}" class="${s === shopStore() ? "on" : ""}">${esc(storeName(s))}</button>${links ? `${cartLink(s)}</span>` : ""}`).join("")}</div>`;
};

/** The ages under Baby og barn that the household has: "baby" is under 1 year. */
const childAges = () => [...new Set((state.profile?.members || []).map((p) => p.age_group))].filter((a) => ["baby", "småbarn", "barn"].includes(a)).sort();
/** "Baby", "Barn" or both, by the ages. Empty: no such menu. */
function childName() {
  const ages = childAges();
  const child = ages.some((a) => a !== "baby");
  return ages.includes("baby") ? (child ? "Baby og barn" : "Baby") : child ? "Barn" : "";
}
const shownMenu = (m) => m.key === "boern" ? !!childName() : !(m.key === "soedtogsalt" && state.profile.hide_treats);

const menuFields = (m) => (menu.fields?.[m.key] || []).filter((f) => m.key !== "boern" || f.ages.some((a) => childAges().includes(a)));

/** The keys to ask for: a field, or only the kinds of it that are chosen. */
const menuAsk = (m) => menuFields(m).filter((f) => m.on.has(f.key)).flatMap((f) => {
  const kinds = f.kinds.filter((k) => m.on.has(k.key)).map((k) => k.key);
  return kinds.length ? kinds : [f.key];
});

/** The words they search for, when there are enough letters. */
const menuWords = (m) => (m.search && m.text.trim().length > 1 ? m.text.trim() : "");

/** Ask when another field, store or setting is chosen. ``more``: the next ones too. */
async function loadMenu(m, more = false) {
  if (!state.me || state.offline || !goods.open[`menu-${m.key}`]) return;
  if (!menu.fields) {
    if (menu.asking) return;
    menu.asking = true;
    try {
      menu.fields = await api("/menus");
    } catch (err) {
      m.error = err.message;
    } finally { menu.asking = false; }
    return redrawGoods();
  }
  const on = menuAsk(m);
  const q = menuWords(m);
  const key = `${shopStore()}|${on}|${q}|${m.key === "boern" ? childAges() : ""}|${offersProfile()}`;
  if (more ? m.more || m.asked !== key : m.asked === key) return;
  Object.assign(m, more ? { more: true } : { asked: key, answer: q ? m.answer : null, error: "", more: false }); // no flicker while they type
  const asked = new URLSearchParams({ store: shopStore(), on: on.join(","), offset: more ? m.answer.next : 0 });
  if (q) asked.set("q", q);
  let answer = null, error = "";
  try {
    answer = await api(`/menus/${m.key}?${asked}`);
  } catch (err) {
    if (err.status === 401) return;
    error = err.message;
  }
  if (m.asked !== key) return; // another field, word or store meanwhile
  if (more && answer) answer = { ...m.answer, next: answer.next, products: [...m.answer.products, ...answer.products] };
  Object.assign(m, { answer: answer ? { ...answer, q } : more ? m.answer : null, error, more: false });
  drawMenu(m);
}

function menusHtml() {
  if (state.offline || !state.profile || state.plan?.purchase && goodsHere()) return "";
  // With prices, the cards above choose the store and have the way to each cart. Once is enough.
  // After a purchase the cards no longer move the next shopping, so the row stays.
  const storeCards = state.plan && state.comparison && hasStoreLogin() && !(state.plan.emptied && !goodsItems().length);
  return `${storeCards && !state.plan.purchase ? "" : storeTabs((s) => `data-good="menu-store" data-store="${s}"`, !storeCards)}
    ${MENUS.filter(shownMenu).map((m) => withSearch(menuHtml(m), `i ${m.name}`, `data-good="menu-search" data-id="${m.key}" aria-expanded="${m.search && !!goods.open[`menu-${m.key}`]}"`)).join("")}`;
}

function menuHtml(m) {
  if (m.key === "boern") m.name = childName();
  const open = !!goods.open[`menu-${m.key}`];
  const head = `<summary><span class="menu-name">${goodsIcon(m.icon, "", "", null)}${m.name}</span></summary>`;
  if (!open) return `<details class="card goods" data-section="menu-${m.key}">${head}</details>`;
  loadMenu(m); // not awaited: drawn again when they come
  return `<details class="card goods" data-section="menu-${m.key}" open>${head}
    ${m.search ? `<form class="menu-search" role="search"><input type="search" id="menu-q-${m.key}" data-menu-q="${m.key}" maxlength="60" enterkeyhint="search" autocomplete="off"
      aria-label="Søg i ${m.name}" placeholder="Søg i ${m.name.toLowerCase()}" value="${esc(m.text)}"></form>` : ""}
    <div data-found="${m.key}">${menuBody(m)}</div></details>`;
}

/** The fields, and what is in them. While they search, only the fields that are on: what was found
    must be seen above the keyboard. */
function menuBody(m) {
  const toggle = (f, action, icon) => `<button data-good="${action}" data-id="${m.key}" data-key="${esc(f.key)}" aria-pressed="${m.on.has(f.key)}" class="${m.on.has(f.key) ? "on" : ""}">${icon ? goodsIcon(icon, "", "s", null) : ""}${esc(f.name)}</button>`;
  const kinds = menuFields(m).filter((f) => m.on.has(f.key) && f.kinds.length);
  const shown = menuFields(m).filter((f) => !menuWords(m) || m.on.has(f.key));
  return `${shown.length ? `<div class="fields" role="group" aria-label="Vis">${shown.map((f) => toggle(f, "menu-field", f.icon)).join("")}</div>` : ""}
    ${kinds.map((f) => `<div class="fields kinds" role="group" aria-label="${esc(f.name)}">${f.kinds.map((k) => toggle(k, "menu-kind")).join("")}</div>`).join("")}
    <div class="found" aria-live="polite">${menuFound(m)}</div>`;
}

/** Not the field they write in: that is left alone. */
function drawMenu(m) {
  const el = document.querySelector(`[data-found="${m.key}"]`);
  if (el) redrawIn(el, menuBody(m));
}

function menuFound(m) {
  if (m.error && !m.answer) return `<div class="note">${esc(m.error)}</div>`;
  if (!m.answer) return `<div class="center"><div class="spinner"></div></div>`;
  const { products, staples, with_gluten: gluten, hidden, next, updated, store, q } = m.answer;
  if (!updated) return `<p class="muted">Varerne hos ${esc(storeName(store))} er ikke hentet endnu. Det sker om natten.</p>${q ? menuAdd(q) : ""}`;
  const beer = gluten.length > 0;
  const nothing = !products.length && !staples.length && !beer;
  return `
    ${!q && !m.on.size && products.length ? `<h3 class="inner">På tilbud</h3>` : ""}
    ${beer ? `<h3 class="inner">Glutenfri</h3>${products.length ? "" : `<p class="muted small">Ingen glutenfri af den slags hos ${esc(storeName(store))}.</p>`}` : ""}
    ${products.length || staples.length ? `<div class="items">${[...staples.map((s) => stapleTile(s, store)), ...products.map((p) => itemTile(m, p))].join("")}</div>` : ""}
    ${nothing && q ? menuNothing(m, q) : nothing ? `<p class="muted">${m.on.size ? "Ingen varer her lige nu." : "Intet på tilbud lige nu. Vælg et felt ovenfor."}</p>` : ""}
    ${next ? `<button class="btn" data-good="menu-more" data-id="${m.key}" ${m.more ? "disabled" : ""}>${m.more ? "Henter…" : "Vis flere"}</button>` : ""}
    ${beer ? `<h3 class="inner beer-gluten">Med gluten</h3><p class="muted small">Kun til jer, der tåler det.</p>
      <div class="items">${gluten.map((p) => itemTile(m, p, true)).join("")}</div>` : ""}
    ${hidden && (q || m.on.size) ? `<p class="muted small">${plural(hidden)} med ${ordinary() ? "jeres allergener" : `gluten${allergies().length ? " eller jeres allergener" : ""}`} er skjult.</p>` : ""}`;
}

const menuAdd = (q) => `<button class="btn by-name" data-good="menu-name" data-name="${esc(q)}">＋ Tilføj "${esc(q)}"</button>`;
/** Nothing fits. Look in the whole menu, or put their own words on the list. */
const menuNothing = (m, q) => `<p class="muted">Ingen ${m.name.toLowerCase()} passer til "${esc(q)}"${m.on.size ? " i det valgte felt" : ""}.</p>
    ${m.on.size ? `<button class="btn" data-good="menu-all" data-id="${m.key}">Søg i alle ${m.name.toLowerCase()}</button>`
      : menuAdd(q)}`;

const menuItem = (p) => goodsItems().find((g) => g.pins?.[p.store]?.id === p.id);

const itemTools = (g) => `<span class="item-tools"><button class="item-bin" data-good="remove" data-id="${esc(g.id)}" aria-label="Fjern alle ${esc(g.name)}">🗑️</button>${goodStepper(g)}</span>`;

function heartButton(m, p) {
  return `<button class="heart ${p.favourite ? "on" : ""}" data-good="menu-heart" data-key="${m}" data-store="${esc(p.store)}" data-id="${esc(p.id)}"
    aria-pressed="${!!p.favourite}" aria-label="Favorit: ${esc(calm(p.title))}">${p.favourite ? "♥" : "♡"}</button>`;
}

function itemOffer(p) {
  const many = /^(?:Mix )?\d+ (?:stk\.?|for) [\d.,]+/i.exec(p.offer_text || "")?.[0];
  const saved = savingText(p.offer_text, p.before_price, 1, p.price);
  return `${p.offer ? `<span class="chip green">${saved || "tilbud"}</span>` : ""}${many ? `<span class="chip">${esc(many)}</span>` : ""}`;
}

const itemFacts = (p) => `${productPic(p.store, p, goodsIcon(p.name, p.category, "", p.drink))}<b class="item-name">${esc(calm(p.title))}</b>
      <small>${esc([p.brand, p.size?.split(" / ")[0]].filter(Boolean).join(" · "))}</small><span class="price">${shelfPrice(p)}</span>`;

/** One tap adds it, and the next adds one more. The bin takes all of them off. */
function itemTile(m, p, gluten = false) {
  const g = menuItem(p);
  const title = calm(p.title);
  const add = p.available || g;
  return `<div class="item ${g ? "on" : ""}">
    <button class="item-tap" ${add ? `data-good="menu-tap" data-key="${m.key}" data-store="${esc(p.store)}" data-id="${esc(p.id)}"` : "disabled"}
      aria-label="${g ? `Én mere ${esc(title)}, ${g.quantity} valgt` : `Tilføj ${esc(title)}, ${kr(p.price)}`}">
      ${itemFacts(p)}</button>
    ${gluten ? "" : heartButton(m.key, p)}
    <span class="tags">${gluten ? withGlutenChip : ""}${itemOffer(p)}${p.available ? "" : `<span class="chip red">udsolgt</span>`}
      ${!gluten && p.gluten?.status === "uncertain" ? `<button class="chip yellow" data-good="menu-info" data-key="${m.key}" data-store="${esc(p.store)}" data-id="${esc(p.id)}">⚠️ ${checkWords(p.gluten.allergens)} ›</button>` : ""}</span>
    ${g ? itemTools(g) : ""}
  </div>`;
}

/** Salt, oil and spices from the recipes, by name: the same line as "+" under a dish gives. */
function stapleTile(s, store) {
  const g = onList(s.name);
  const p = s.product;
  return `<div class="item ${g ? "on" : ""}">
    <button class="item-tap" data-good="staple" data-name="${esc(s.name)}" aria-label="${g ? `Én mere ${esc(s.name)}, ${g.quantity} valgt` : `Tilføj ${esc(s.name)}`}">
      ${p ? productPic(store, p, goodsIcon(s.name)) : `<span class="pic">${goodsIcon(s.name)}</span>`}<b class="item-name">${esc(s.name)}</b>
      <small>${p ? esc([p.brand, p.size?.split(" / ")[0]].filter(Boolean).join(" · ")) : "Vælges i kurven"}</small>${p ? `<span class="price">${shelfPrice(p)}</span>` : ""}</button>
    ${g ? itemTools(g) : ""}</div>`;
}

// A ready meal for one day of the plan -----------------------------------------------------------

/** The same field and products as under Færdigretter. One tap puts the meal on the day. */
const readyDay = { day: 0, on: "", next: null, products: [], updated: true, error: "", asked: 0 };

function readySheet(day) {
  Object.assign(readyDay, { day, on: "", plan: state.plan.id });
  openSheet(`<h2>Færdigret</h2><p class="muted" style="margin-top:0"><span style="text-transform:capitalize">${esc(state.plan.dinners[day].weekday)}</span> · fra ${esc(storeName(shopStore()))}</p><div id="ready-day"></div>`);
  return loadReady();
}

async function loadReady(more = false) {
  const asked = ++readyDay.asked;
  if (!more) Object.assign(readyDay, { products: null, next: null, error: "" });
  drawReady();
  try {
    menu.fields ||= await api("/menus");
    const ask = new URLSearchParams({ store: shopStore(), on: readyDay.on || menu.fields.faerdigretter.map((f) => f.key).join(","), offset: more ? readyDay.next : 0 });
    const found = await api(`/menus/faerdigretter?${ask}`);
    if (asked !== readyDay.asked) return; // another field meanwhile
    Object.assign(readyDay, { products: [...(more ? readyDay.products : []), ...found.products.filter((p) => p.available)], next: found.next, updated: found.updated });
  } catch (err) {
    if (err.status === 401 || asked !== readyDay.asked) return;
    readyDay.error = err.message;
  }
  drawReady();
}

function drawReady() {
  const el = $("#ready-day");
  if (!el) return;
  const { products, on, next, error, updated } = readyDay;
  redrawIn(el, `<div class="fields" role="group" aria-label="Vis">${menuFields({ key: "faerdigretter" }).map((f) => `<button data-good="ready-field" data-key="${esc(f.key)}" aria-pressed="${on === f.key}" class="${on === f.key ? "on" : ""}">${goodsIcon(f.icon, "", "s", null)}${esc(f.name)}</button>`).join("")}</div>
    <div aria-live="polite">${error ? `<div class="note">${esc(error)}</div>` : !products ? `<div class="center"><div class="spinner"></div></div>`
      : products.length ? `<div class="items">${products.map((p) => `<div class="item">
        <button class="item-tap" data-good="ready-pick" data-store="${esc(p.store)}" data-id="${esc(p.id)}" aria-label="Vælg ${esc(calm(p.title))}, ${kr(p.price)}">${itemFacts(p)}</button>
        <span class="tags">${itemOffer(p)}${p.gluten?.status === "uncertain" ? checkMark(p.gluten.allergens, glutenReason(p.gluten)) : ""}</span></div>`).join("")}</div>`
      : `<p class="muted">${updated ? "Ingen færdigretter her lige nu." : "Varerne er ikke hentet endnu. Det sker om natten."}</p>`}</div>
    ${next && products ? `<button class="btn" data-good="ready-more">Vis flere</button>` : ""}`);
}

const menuProduct = ({ key, store, id }) => {
  const a = MENUS.find((m) => m.key === key)?.answer;
  const found = (list) => list?.find((p) => p.store === store && p.id === id);
  return { p: found(a?.products) || found(a?.with_gluten), gluten: !found(a?.products) };
};

async function onMenu(action, data) {
  const m = MENUS.find((x) => x.key === data.id);
  switch (action) {
    case "menu-store":
      moveShopping(data.store);
      return state.tab === "indkob" && state.plan ? renderShop() : redrawGoods();
    case "menu-field": case "menu-kind": {
      const { key } = data;
      if (!m.on.delete(key)) m.on.add(key);
      else menuFields(m).find((f) => f.key === key)?.kinds.forEach((k) => m.on.delete(k.key));
      return redrawGoods();
    }
    case "menu-search": {
      const name = `menu-${m.key}`;
      const open = !m.search || !goods.open[name];
      Object.assign(m, { search: open, text: open ? m.text : "" });
      if (open) goods.open[name] = true;
      localStorage.setItem("madplan.sektioner", JSON.stringify(goods.open));
      redrawGoods();
      return void (open && $(`#menu-q-${m.key}`)?.focus()); // ready to type
    }
    case "menu-all": m.on.clear(); return redrawGoods();
    case "menu-name": return await addGood(data.name);
    case "ready-field": readyDay.on = readyDay.on === data.key ? "" : data.key; return await loadReady();
    case "ready-more": return await loadReady(true);
    case "ready-pick": return await swapDinner(readyDay.day, null, null, { store: data.store, id: data.id });
    case "menu-more": loadMenu(m, true); return redrawGoods();
    case "menu-info": return openProduct(menuProduct(data).p);
    case "menu-heart": return await toggleHeart(menuProduct(data).p);
    case "staple": {
      const g = onList(data.name);
      if (g) return await oneMore(g);
      const s = MENUS.flatMap((x) => x.answer?.staples || []).find((x) => x.name === data.name);
      return await addGood(data.name, 1, null, { query: s?.query });
    }
    case "menu-tap": {
      const { p, gluten } = menuProduct(data);
      if (!p) return; // another field meanwhile
      const g = menuItem(p);
      if (g) return await oneMore(g);
      moveShopping(p.store); // the shopping is where they chose it
      return await addGood(p.good, 1, { ...chosenGood(p), category: p.category }, { query: p.query, withGluten: gluten, drink: p.drink, apart: true });
    }
  }
}

async function oneMore(g) {
  if (g.quantity >= 20) return toast("Højst 20 stk.", true);
  await patchGood(g.id, { quantity: g.quantity + 1, was: g.quantity });
}

/** Shown at once. It stands first the next time the list is fetched, and not under their finger. */
async function toggleHeart(p) {
  const had = p.favourite;
  if (had) takeFavourites((await api(`/profile/favourite-products/${encodeURIComponent(had)}`, { method: "DELETE" })).favourite_products);
  else {
    const { store, id, name, brand, size } = p;
    takeFavourites((await api("/profile/favourite-products", { method: "POST", body: { good: p.good, heart: true,
      product: { store, id, name, brand: brand?.slice(0, 100), size: size?.slice(0, 200) } } })).favourite_products);
  }
  p.favourite = had ? null : wished().find((f) => f.pins[p.store]?.id === p.id)?.id;
  redrawGoods();
  toast(had ? "Ikke længere favorit" : "Favorit ♥ Står øverst næste gang");
}

document.addEventListener("input", (e) => {
  const m = MENUS.find((x) => x.key === e.target.dataset?.menuQ);
  if (!m) return;
  m.text = e.target.value;
  clearTimeout(m.timer);
  m.timer = setTimeout(() => loadMenu(m).then(() => drawMenu(m)), 250); // when they stop typing
});
document.addEventListener("submit", (e) => {
  if (!e.target.matches(".menu-search")) return;
  e.preventDefault();
  document.activeElement?.blur(); // the keyboard hides the answers
});
