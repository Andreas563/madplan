// What taps and typing do, and the start. Loaded last.
"use strict";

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
  if (remindLogin(e)) return;
  if (e.target.closest("[data-cart-link]")) return; // the link opens by itself, and the card under it is not chosen
  const leaving = e.target.closest("[data-leave]");
  if (leaving && state.plan) return void rememberSent(leaving.dataset.leave, !!leaving.dataset.pay); // the link opens by itself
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
        return el.dataset.reopen ? newPlanSheet(state.npStart) : show("uge");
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
          return void rememberSent(savedCheckout().store, true);
        }
        e.preventDefault();
        return await payCheck();
      case "empty-yes": return await emptyCart(el.dataset.store, !!el.dataset.reset);
      case "empty-all": return await emptyAllSheet();
      case "empty-all-yes": return await emptyAll(el.dataset.what, el.dataset.stores);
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
        showLoader();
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
        showLoader();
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
      case "read-key-new": {
        const { key } = await busy("Laver nøgle…", () => api("/households/me/read-key", { method: "POST" }));
        return renderReadKey(key);
      }
      case "read-key-del":
        if (!confirm("Slette nøglen? Home Assistant holder op med at vise aftensmaden.")) return;
        await api("/households/me/read-key", { method: "DELETE" });
        return renderReadKey();
      case "consent":
        await busy("Gemmer…", () => api("/households/me/consent", { method: "POST" }));
        state.me.consent = true;
        return state.tab === "guide" ? renderGuide() : renderSettings();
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
