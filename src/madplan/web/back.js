// The phone's back button: closes what lies on top, then goes to the screen it came from, and only
// then leaves the app. Loaded before app.js, whose helpers are used only after both are loaded.
"use strict";

// How many steps back there are in each screen. "Alle varer" and "Administrator" lie under a tab.
const TAB_DEPTH = { uge: 0, tilbud: 1, indkob: 1, retter: 1, os: 1, varer: 2, admin: 2 };
const TAB_PARENT = { varer: "indkob", admin: "os" };

// The history survives a reload, so the number of our own entries is kept in it.
let backSteps = history.state?.back || 0;
if (!history.state) history.replaceState({ back: 0 }, "");
let backMoving = false; // the browser goes back a moment after it is asked
history.scrollRestoration = "manual";

/** A dish found by a search lies on top of the search, and that lies on the screen. */
function sheetDepth() {
  if ($("#sheet").hidden) return 0;
  return $("#sheet-body [data-action=find-back]") ? 2 : 1;
}

/** Give the browser as many entries as there are layers. Called when a layer opens or closes. */
function syncBack() {
  if (backMoving) return; // again when the browser is there
  const want = (guide.kind ? guideDepth() : $("#tabs").hidden ? 0 : TAB_DEPTH[state.tab] || 0) + sheetDepth();
  while (backSteps < want) history.pushState({ back: ++backSteps }, "");
  if (backSteps > want) {
    backMoving = true;
    history.go(want - backSteps);
  } else if (!$("#tabs").hidden && state.tab && !/=/.test(location.hash) && location.hash !== "#" + state.tab) {
    history.replaceState(history.state, "", "#" + state.tab); // an older entry has an older tab
  }
}

window.addEventListener("popstate", () => {
  backSteps = history.state?.back || 0;
  if (backMoving) { // we asked for it ourselves
    backMoving = false;
    return syncBack();
  }
  if (!history.state) return void history.replaceState({ back: 0 }, ""); // a link or an address they typed
  const over = $("#sheet-body [data-action=find-back]");
  if (sheetDepth() && over) over.click();
  else if (sheetDepth()) closeSheet();
  else if (guide.kind) guidePhoneBack();
  else if (!$("#tabs").hidden && TAB_DEPTH[state.tab]) show(TAB_PARENT[state.tab] || "uge");
  syncBack();
});
