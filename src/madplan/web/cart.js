"use strict";
// The list in the cart on Indkøb: a fold for each dish, − and + on the goods, and a search that
// greys what does not fit. Nothing here changes the store's own cart: that is "Læg i kurv".

const SHARED = "Flere retter";
const RYE = "Rugbrød";
const ADDED = "Tilføjet af jer";
const cartFind = { open: false, q: "" };
const openDishes = new Set(); // the folds they have opened

/** Three packs of rye bread are three goods. */
const packs = (lines) => lines.reduce((n, l) => n + Math.max(1, Number(l.product?.quantity ?? l.quantity) || 1), 0);
const linesPrice = (lines) => lines.reduce((s, l) => s + Number(l.product?.line_total || 0), 0);

/** The dishes a line on the list is for. All rye bread days count as one. */
function dishesFor(line) {
  const used = state.list?.plan_id === state.plan?.id ? state.list.items.find((i) => i.line === line)?.used_in : null;
  return [...new Set((used || []).filter((d) => !d.startsWith("rester fra")).map((d) => (/^(glutenfrit )?rugbrød/i.test(d) ? RYE : d)))];
}

/** One fold for each dish, in the order they are eaten. `rows`: {item, good, html, count, price}. */
function dishFolds(rows) {
  const groups = new Map();
  const put = (name) => groups.get(name) || groups.set(name, { rows: [], shared: [] }).get(name);
  for (const row of rows) {
    const dishes = row.good ? [ADDED] : dishesFor(row.item);
    put(dishes.length > 1 ? SHARED : dishes[0] || "Andet").rows.push(row);
    if (dishes.length > 1) dishes.forEach((d) => put(d).shared.push(lineName(row.item)));
  }
  const eaten = state.plan.dinners.map((d) => d.name);
  const last = [RYE, SHARED, "Andet", ADDED];
  const place = (name) => (last.includes(name) ? 1000 + last.indexOf(name) : eaten.includes(name) ? eaten.indexOf(name) : 900);
  return [...groups].sort(([a], [b]) => place(a) - place(b)).map(([name, g]) => {
    const price = g.rows.reduce((s, r) => s + r.price, 0);
    const facts = [g.rows.length && plural(g.rows.reduce((n, r) => n + r.count, 0)), price && kr(price)].filter(Boolean).join(" · ");
    return `<details class="dish-fold" data-fold="${esc(name)}" ${openDishes.has(name) ? "open" : ""}><summary><span>${esc(name)}</span><small>${facts}</small></summary>
      ${g.rows.map((r) => r.html).join("")}
      ${g.shared.length ? `<p class="muted small">Under ${SHARED}: ${esc(listed(g.shared))}</p>` : ""}</details>`;
  }).join("");
}

/** What the search looks in. */
const lineWords = (...words) => `data-words="${esc(words.filter(Boolean).join(" ").toLowerCase())}"`;

/** − 2 + on something the plan buys. The app's own number stands under it when they chose another. */
function countStepper(store, l) {
  const g = l.grocery && goodsHere() && goodsItems().find((x) => x.id === l.grocery);
  if (g) return goodStepper(g);
  const p = l.product;
  if (l.grocery || !p?.price || state.offline || state.plan.purchase || weekOver(state.plan)) return "";
  const button = (step, sign, says) => `<button data-count="${step}" data-store="${esc(store)}" data-line="${esc(l.item)}" aria-label="${says} ${esc(calm(p.name))}" ${p.quantity + step < 1 || p.quantity + step > 20 ? "disabled" : ""}>${sign}</button>`;
  return `<span class="good-qty">${button(-1, "−", "Én færre")}<b>${p.quantity}</b>${button(1, "+", "Én mere")}</span>`;
}

/** A line in the cart, when the store's prices are known. */
function cartRow(store, l, ticked) {
  const p = l.product;
  const name = calm(p?.name) || lineName(l.item);
  const stepper = countStepper(store, l);
  const swap = swapButton(store, l);
  return { item: l.item, good: !!l.grocery, count: packs([l]), price: linesPrice([l]), html: `<div class="line bought" ${lineWords(p?.name, p?.brand, lineName(l.item))}>
    ${tickBox(l.grocery ? `daglig:${l.grocery}` : l.item, name, ticked, packs([l]))}${productPic(store, p, goodsIcon(lineName(l.item)))}
    <div>${esc(name)} ${!stepper && p?.quantity > 1 ? `<b>× ${p.quantity}</b>` : ""}
      ${l.with_gluten ? withGlutenChip : ""}${anywayChip(l)}${choiceChip(l)} ${productSaving(p)}
      ${traceChip(l.gluten)}
      <div class="p">${esc([p?.brand, shownSize(p?.size), p?.planned && `appen foreslog ${p.planned.quantity}`].filter(Boolean).join(" · "))}</div>${declarationHtml(p, store)}</div>
    <span class="price">${kr(p?.line_total)}</span>
    ${stepper || swap ? `<div class="line-tools">${stepper || "<span></span>"}<span><span data-organic="${esc(l.item)}">${organicButton(l)}</span> ${swap}</span></div>` : ""}</div>` };
}

// The number ------------------------------------------------------------------------------------

// Every tap counts, one after the other, and each is counted from what the server answered last.
let countRun = Promise.resolve();
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-count]");
  if (!el || !state.plan) return;
  const { store, line } = el.dataset;
  const step = Number(el.dataset.count);
  const plan = state.plan.id;
  countRun = countRun.then(async () => {
    const p = state.plan?.id === plan && state.comparison?.stores.find((q) => q.store === store)?.lines.find((l) => l.item === line)?.product;
    const quantity = p ? p.quantity + step : 0;
    if (quantity < 1 || quantity > 20) return;
    try {
      const fresh = await api(`/plans/${plan}/counts`, { method: "PUT", body: { line, store, quantity } });
      if (state.plan?.id !== plan) return;
      state.comparison = fresh;
      await loadOrder(); // a filled cart may be out of date now
    } catch (err) {
      if (err.status !== 401) toast(err.message, true);
      return;
    }
    redrawPrices();
    document.querySelector(`[data-count="${step}"][data-line="${CSS.escape(line)}"]`)?.focus({ preventScroll: true });
  });
});

// The folds and the search ------------------------------------------------------------------------

document.addEventListener("click", (e) => { // also the keyboard: Enter on a summary is a click
  const fold = e.target.closest("[data-fold] > summary")?.parentElement;
  if (fold) openDishes[fold.open ? "delete" : "add"](fold.dataset.fold);
});

const cartSearchAttrs = () => `data-cart-search aria-expanded="${cartFind.open && !!goods.open.cart}"`;
const cartSearchField = () => (cartFind.open ? `<form class="menu-search" role="search"><input type="search" id="cart-q" maxlength="60" enterkeyhint="search" autocomplete="off"
  aria-label="Søg i kurven" placeholder="Søg i kurven" value="${esc(cartFind.q)}"></form>
  <p id="cart-none" class="muted small" role="status" hidden>Ikke i kurven.</p>
  <button class="btn ghost small" data-shelf="page">Søg i alle varer</button>` : "");

/** Grey what does not fit, and open the dishes with something that does. No words: as before. */
function showCartFound() {
  const words = cartFind.open ? cartFind.q.toLowerCase().split(/\s+/).filter(Boolean) : [];
  const card = document.querySelector("[data-section=cart]");
  if (!card) return;
  const fits = (el) => words.every((w) => el.dataset.words.includes(w));
  const lines = [...card.querySelectorAll("[data-words]")];
  for (const el of lines) el.classList.toggle("grey", !fits(el));
  for (const fold of card.querySelectorAll("[data-fold]")) {
    const hit = [...fold.querySelectorAll("[data-words]")].some(fits);
    fold.classList.toggle("grey-fold", words.length > 0 && !hit);
    fold.open = words.length ? hit : openDishes.has(fold.dataset.fold);
  }
  const none = $("#cart-none");
  if (none) none.hidden = !words.length || lines.some(fits);
}

/** The page is drawn again while they type, here or in a menu: the words and the place in them stay,
    and so does the phone's keyboard. */
function keepSearchField(draw) {
  const typing = document.activeElement?.matches("#cart-q, [data-menu-q]") ? document.activeElement : null;
  const at = typing && [typing.id, typing.selectionStart, typing.selectionEnd];
  draw();
  showCartFound();
  const field = at && document.getElementById(at[0]);
  if (!field || field === document.activeElement) return;
  field.focus({ preventScroll: true });
  field.setSelectionRange(at[1], at[2]);
}

document.addEventListener("click", (e) => {
  if (!e.target.closest("[data-cart-search]")) return;
  cartFind.open = !cartFind.open || !goods.open.cart;
  cartFind.q = "";
  if (cartFind.open) goods.open.cart = true;
  localStorage.setItem("madplan.sektioner", JSON.stringify(goods.open));
  redrawPrices();
  if (cartFind.open) $("#cart-q")?.focus(); // ready to type
});
document.addEventListener("input", (e) => {
  if (e.target.id !== "cart-q") return;
  cartFind.q = e.target.value.trim();
  showCartFound();
});
