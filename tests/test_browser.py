"""Press every button in the menu in a real browser, with data like a household's. Needs a browser,
so it is skipped where there is none: ``uv run --group browser pytest tests/test_browser*.py``."""

import asyncio
import io
import os
import re
import socket
import threading
import time
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
import uvicorn
from PIL import Image

from madplan.api import WEB_DIR, create_app
from madplan.catalogue import Catalogue, Product
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.storage import Storage
from madplan.stores import StoreError

playwright = pytest.importorskip("playwright.sync_api")
TABS = {
    "indkob": "Indkøb", "tilbud": "Ugens tilbud", "os": "Indstillinger", "retter": "Opskrifter",
    "uge": "Madplan",
}  # fmt: skip
FAILED = "Siden kunne ikke vises"


@contextmanager
def serving(app):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(5)


@pytest.fixture(scope="module")
def gw():
    return DemoGateway()


@pytest.fixture(scope="module")
def site(tmp_path_factory, gw):
    settings = Settings(store_mode="demo", data_dir=tmp_path_factory.mktemp("data"), api_token="t")
    with serving(create_app(settings, gw)) as base:
        fill(base)
        yield base


def fill(base):
    auth = {"Authorization": "Bearer t"}
    with httpx.Client(base_url=base, headers=auth, timeout=60) as c:

        def post(path, **body):
            res = c.post(path, json=body)
            assert res.is_success, res.text
            return res.json()

        plan = post("/plans", seed=1, week_start=date.today().isoformat())["id"]
        post("/profile/favourite-products", good="toiletpapir", needs=["3-lags"], only=True)
        post("/profile/favourite-products", good="kaffe", brand="Merrild")
        post(f"/groceries?plan_id={plan}", name="Kaffe", quantity=1)
        post(f"/plans/{plan}/compare")
        post(f"/plans/{plan}/checkout", store="nemlig", confirm=True)


@pytest.fixture(scope="module")
def browser():
    own = Path("/opt/pw-browsers/chromium")
    path = os.environ.get("CHROMIUM") or (str(own) if own.exists() else None)
    with playwright.sync_playwright() as p:
        try:
            b = p.chromium.launch(executable_path=path)
        except playwright.Error as exc:
            if os.environ.get("BROWSER_REQUIRED"):  # on GitHub: a skipped test would look fine
                raise
            pytest.skip(f"no browser: {exc}")
        yield b
        b.close()


@pytest.fixture
def page(site, browser):
    context = browser.new_context(service_workers="block")
    context.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
    page = context.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.on("console", lambda m: m.type == "error" and page.errors.append(m.text))
    yield page
    context.close()


def broken_by(page):
    """A failed fetch is an answer the app shows. Anything else is a mistake."""
    return [e for e in page.errors if "Failed to load resource" not in e]


def press(page, tab):
    page.evaluate("document.querySelector('#main').innerHTML = '<i id=old></i>'")
    page.click(f"[data-tab={tab}]")
    page.wait_for_selector("#old", state="detached")  # stays when the screen is never drawn
    page.wait_for_selector("#main .spinner", state="detached")
    assert page.inner_text("#title") == TABS[tab]


def test_every_button_in_the_menu_opens_its_screen(site, page):
    page.goto(site)
    page.wait_for_selector("#tabs:not([hidden])")
    buttons = page.eval_on_selector_all(".tabs button", "bs => bs.map(b => b.dataset.tab)")
    assert sorted(buttons) == sorted(TABS)
    for tab in [*TABS, *reversed(TABS)]:
        press(page, tab)
        for _ in range(100):  # the screens that fetch first show a short text meanwhile
            if len(text := page.inner_text("#main")) > 100:
                break
            page.wait_for_timeout(100)
        assert len(text) > 100, text
        assert FAILED not in text
    # A 404 is an answer here: no cart is filled yet.
    assert broken_by(page) == []


def test_older_weeks_are_fetched_when_they_go_back(browser, tmp_path):
    from madplan.storage import Storage

    from .test_storage import add_plan

    monday = date.today() - timedelta(days=date.today().weekday())
    store = Storage(tmp_path)
    for n in range(60):
        add_plan(store, monday - timedelta(weeks=n), f"w{n}")
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    with serving(app) as base:
        page = browser.new_page()
        page.add_init_script("localStorage.setItem('madplan.kode', 't')")
        page.goto(base)
        page.wait_for_selector("#tabs:not([hidden])")
        weeks = page.locator("#sheet .week-line")
        page.click("[data-action=weeks]")
        assert weeks.count() == 26
        page.click("[data-action=older-weeks]")
        playwright.expect(weeks).to_have_count(52)
        page.click("[data-action=older-weeks]")
        playwright.expect(weeks).to_have_count(60)
        assert page.locator("[data-action=older-weeks]").count() == 0
        # The arrow back past the ones that were fetched
        page.reload()
        page.wait_for_selector("#tabs:not([hidden])")
        for n in range(1, 30):
            page.click("[data-action=week-step][data-d='-1']")
            week = (monday - timedelta(weeks=n)).isocalendar().week
            title = page.locator(".week-head h2")
            playwright.expect(title).to_have_text(re.compile(rf"^Uge {week}\b"))
            assert page.locator("#main .dayrow").count() == 7
        page.close()


def test_a_broken_screen_says_so_and_the_others_still_work(site, page):
    broken = (WEB_DIR / "groceries.js").read_text().replace("favouritesHtml", "gone")
    broken = broken.replace("favouritesMissing", "gone2")
    page.route("**/app/groceries.js*", lambda r: r.fulfill(
        body=broken, content_type="text/javascript"))  # fmt: skip
    page.goto(site)
    page.wait_for_selector("#tabs:not([hidden])")
    for tab in TABS:
        press(page, tab)
        assert (FAILED in page.inner_text("#main")) == (tab in ("indkob", "os"))
    assert page.is_visible(".tabs")


class SlowStores(DemoGateway):
    """The offers come when ``answer`` is set, and never from the stores in ``down``."""

    def __init__(self):
        super().__init__()
        self.answer, self.down, self.asked = threading.Event(), set(), 0

    async def call(self, tool, arguments):
        if tool != "list_offers":
            return await super().call(tool, arguments)
        self.asked += 1
        while not self.answer.is_set():
            await asyncio.sleep(0.02)
        out = await super().call(tool, arguments)
        return {s: {"error": "nede"} if s in self.down else v for s, v in out.items()}


def test_offers_are_fetched_before_the_tab_is_opened(browser, tmp_path):
    from madplan.storage import Storage

    from .test_storage import add_plan

    add_plan(Storage(tmp_path), date.today() - timedelta(days=date.today().weekday()), "w")
    gw = SlowStores()
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), gw)
    expect = playwright.expect
    with serving(app) as base:
        page = browser.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.add_init_script("localStorage.setItem('madplan.kode', 't')")
        page.goto(base)
        page.wait_for_selector("#tabs:not([hidden])")
        for _ in range(100):
            if gw.asked:
                break
            page.wait_for_timeout(50)
        assert gw.asked  # nobody opened the tab
        press(page, "retter")  # the app is not frozen
        page.click("[data-tab=tilbud]")
        expect(page.locator("#offer-list")).to_contain_text("Henter ugens tilbud")
        page.fill("#offer-search", "k")
        gw.answer.set()
        expect(page.locator("#offer-list .offer").first).to_be_visible(timeout=15000)
        status = page.locator("#offer-status")
        expect(status).to_have_text(
            re.compile(r"^\s*Opdateret i dag kl\. \d\d\.\d\d\s*$"), timeout=15000
        )
        assert page.evaluate("document.activeElement.id") == "offer-search"
        page.fill("#offer-search", "")

        asked = gw.asked
        page.reload()
        page.wait_for_selector("#tabs:not([hidden])")
        expect(page.locator("#offer-list .offer").first).to_be_visible()
        assert gw.asked == asked  # they are new enough

        # One store stops answering: its offers stay, with a word about it
        cache = app.state.open_home("Bearer t").offers
        cache.AGAIN, gw.down = 0, {"bilkatogo"}
        # The household goods are drawn after the food
        expect(page.locator("#offer-list")).not_to_contain_text("Henter sæbe")
        count = page.locator("#offer-list .offer").count()
        page.click("[data-action=reload-offers]")
        expect(status).to_contain_text(
            "BilkaToGo svarer ikke lige nu. Tilbuddene er fra i dag kl.", timeout=15000
        )
        assert page.locator("#offer-list .offer").count() == count
        assert page.errors == []
        page.close()


def open_cart(page):
    """The cart on Indkøb, and every dish in it."""
    # A redraw in the same instant as the tap can lose it, so tap until the app has noted it.
    wait_true(
        page,
        """() => {
            const cart = document.querySelector("[data-section=cart]");
            if (cart && !cart.open) cart.querySelector(":scope > summary").click();
            return !!cart && cart.open && !!goods.open.cart;
        }""",
    )
    page.wait_for_selector("[data-fold]")
    page.evaluate("""document.querySelectorAll("[data-fold]:not([open]) > summary")
        .forEach((s) => s.click())""")


def open_shop(site, page):
    page.goto("about:blank")  # else only the hash changes
    page.goto(f"{site}/#indkob")
    # A test before this one may have changed the plan, so its prices are gone.
    wait_true(page, "() => !!state.plan")
    if page.locator(".card.store").count() == 0:
        page.evaluate("compare()")
    page.wait_for_selector(".card.store")
    page.wait_for_timeout(500)


def test_the_cart_can_be_emptied_from_its_card_after_a_question(site, page, gw):
    open_shop(site, page)
    card = page.locator(".cart-card")
    playwright.expect(card).to_contain_text("Klar")  # after "Ser i kurven…"
    if not page.evaluate("goods.open.cart"):
        page.click("[data-section=cart] summary")
    playwright.expect(page.get_by_text("Tøm kurven")).to_have_count(1)  # one place only
    gw._real = gw._set_cart_quantities

    def broken(**_):
        raise StoreError("Butikken svarer ikke.")

    gw._set_cart_quantities = gw._clear_nemlig_cart = broken
    page.click("[data-action=empty-all]")
    page.wait_for_selector("text=Det kan ikke fortrydes")
    page.click("[data-what=both]")
    playwright.expect(page.locator("#toast")).to_contain_text("svarer ikke")
    assert not page.evaluate("state.plan.emptied")  # full at the store, so not empty here
    del gw._set_cart_quantities, gw._clear_nemlig_cart, gw._real
    page.click("[data-action=empty-all]")
    page.wait_for_selector("text=Det kan ikke fortrydes")
    assert gw.carts["nemlig"]  # nothing is removed before they say yes
    page.click("[data-what=both]")
    playwright.expect(page.locator("#emptied")).to_contain_text("Retterne står stadig")
    assert gw.carts["nemlig"] == {}
    playwright.expect(page.locator("#cta")).to_be_hidden()
    page.click("#toast button")  # undo, in the app only
    page.wait_for_selector(".card.store .radio", timeout=60000)
    wait_true(page, "() => !state.plan.emptied && goodsItems().length === 1")
    assert gw.carts["nemlig"] == {}


def test_goods_they_put_in_the_cart_themselves_are_accepted(site, page, gw):
    gw.carts["nemlig"] = {"egen-vare": 2}
    open_shop(site, page)
    text = page.inner_text("#main")
    assert "2 varer" in page.inner_text(".store-cart")
    assert "Fyld igen" not in text and "Har I købt" not in text and "Jeg har købt" not in text
    page.click("[data-action=order]")
    page.wait_for_selector("#order-sheet")
    warning = page.inner_text("#own-goods")
    assert "hører ikke til appens kurv" in warning and "Ikke tjekket for gluten" in warning
    fill_it = page.locator("[data-action=fill]")
    playwright.expect(fill_it).to_have_text("Behold dem, og læg oveni")
    page.click("[data-action=own-one]")
    playwright.expect(fill_it).to_have_text("Fjern 1 vare, og læg i kurv")
    page.click("[data-action=own-one]")  # they think again
    playwright.expect(fill_it).to_have_text("Behold dem, og læg oveni")
    assert gw.carts["nemlig"] == {"egen-vare": 2}  # told before anything happens
    page.click("[data-action=fill]")
    page.wait_for_selector("text=Se dette, før I går videre")  # the demo store lacks their coffee
    cart = gw.carts["nemlig"]
    assert cart["egen-vare"] == 2 and len(cart) > 10

    # Then they use the cart for something else: no question and no pushing.
    gw.carts["nemlig"] = {"egen-vare": 1}
    open_shop(site, page)
    page.wait_for_timeout(1000)
    assert page.is_hidden("#sheet")
    assert "ikke madplanens" in page.inner_text(".cart-card")
    assert "Fyld" not in page.inner_text(".cart-card") + page.inner_text("#cta")
    assert gw.carts["nemlig"] == {"egen-vare": 1}


def test_goods_that_do_not_belong_are_removed_when_they_say_so(site, page, gw):
    gw.carts["nemlig"] = {"egen-vare": 2, "anden": 1}
    open_shop(site, page)
    page.evaluate("order(true)")
    page.click("[data-action=own-all]")
    playwright.expect(page.locator("[data-action=fill]")).to_have_text(
        "Fjern 2 varer, og læg i kurv"
    )
    shot(page, "ikke-i-kurven")
    assert gw.carts["nemlig"] == {"egen-vare": 2, "anden": 1}
    page.click("[data-action=fill]")
    page.wait_for_selector("text=Se dette, før I går videre")
    assert len(gw.carts["nemlig"]) > 10 and not {"egen-vare", "anden"} & set(gw.carts["nemlig"])


def test_sold_out_at_the_store_is_sold_out_in_the_app(site, page, gw):
    pid = next(iter(gw.carts["nemlig"]))
    name = gw.products[pid]["name"]
    gw.short = {pid: 0}
    try:
        open_shop(site, page)
        card = page.locator(".cart-card")
        playwright.expect(card).to_contain_text("Udsolgt")
        playwright.expect(card).to_contain_text(name)
        playwright.expect(page.locator("#main")).to_contain_text(f"{name} er udsolgt")
        playwright.expect(page.locator("#cta")).to_contain_text("1 vare er udsolgt")
        shot(page, "udsolgt-i-kurven")
    finally:
        gw.short = {}
        page.evaluate("compare(true)")
        wait_true(page, "() => !findingPrices()")


def test_a_cart_that_is_not_filled_says_so_and_stays_in_the_app(site, page, gw):
    def broken(**_):
        raise StoreError("Butikken svarer ikke.")

    def takes_nothing(store, items):
        results = [
            {"product_id": p, "requested": q, "applied": 0, "ok": False} for p, q in items.items()
        ]
        return {"results": results, "cart": gw._cart(store)}

    try:
        for answer, title in (
            (broken, "Kurven hos nemlig.com blev ikke klar"),
            (takes_nothing, "Der kom ingen varer i kurven hos nemlig.com"),
        ):
            gw.carts["nemlig"] = {}
            gw._set_cart_quantities = answer
            open_shop(site, page)
            page.evaluate("fillCart()")
            alert = page.locator("#sheet [role=alert]")
            playwright.expect(alert).to_contain_text(title, timeout=30000)
            page.wait_for_timeout(7000 if answer is broken else 500)  # longer than a toast
            assert alert.is_visible() and page.url.startswith(site)
            assert page.locator("#sheet [data-leave]").count() == 0
    finally:
        del gw._set_cart_quantities
    page.click("[data-action=fill-again]")
    page.click("#order-sheet [data-action=fill]")
    page.wait_for_selector("text=Se dette, før I går videre")
    assert len(gw.carts["nemlig"]) > 10


def test_the_account_that_holds_the_cart_is_named_and_hidden(site, page, gw):
    login = {"logged_in": True, "email": "anna.hansen@example.dk"}
    page.route("**/store-logins", lambda route: route.fulfill(json={"nemlig": login}))
    gw.carts["nemlig"] = {}
    open_shop(site, page)
    wait_true(page, "() => state.storeLogins?.nemlig")
    page.evaluate("fillCart()")
    note = page.locator("#sheet [data-account]")
    playwright.expect(note).to_contain_text("a•••@example.dk", timeout=30000)
    assert "anna.hansen" not in page.content()
    # Every time: nemlig never opens by itself, so the reminder is read.
    page.evaluate("closeSheet(); fillCart()")
    playwright.expect(page.locator("#sheet [data-leave=nemlig]")).to_have_text(
        "Fortsæt til nemlig.com", timeout=30000
    )
    playwright.expect(note).to_contain_text("Log ind på nemlig.com først")
    assert page.url.startswith(site)
    # A link to the cart elsewhere shows the reminder first, then the same link.
    page.evaluate("closeSheet()")
    page.click("[data-cart-link=nemlig] >> visible=true")
    playwright.expect(note).to_contain_text("a•••@example.dk")
    link = page.locator("#sheet [data-cart-link=nemlig]")
    assert link.get_attribute("href") == "https://www.nemlig.com/kurv"
    # "Ikke vis igen" stays on this phone: the link then goes straight to nemlig.
    page.check("#sheet [data-no-remind]")
    assert page.evaluate("reminderOff()")
    page.screenshot(path="/tmp/husk.png")
    page.evaluate("closeSheet()")
    page.context.route("https://www.nemlig.com/**", lambda route: route.fulfill(body="ok"))
    with page.context.expect_page() as opened:
        page.click("[data-cart-link=nemlig] >> visible=true")
    opened.value.close()
    assert page.is_hidden("#sheet")
    login["email"] = "bo@example.dk"  # another account: the reminder is back
    page.evaluate("loadStoreLogins()")
    wait_true(page, "() => !reminderOff()")


def test_a_day_is_left_out_with_one_tap_and_taken_in_again(browser, tmp_path):
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    with serving(app) as base:
        monday = date.today() + timedelta(days=7 - date.today().weekday())
        with httpx.Client(base_url=base, headers={"Authorization": "Bearer t"}, timeout=60) as c:
            body = {"seed": 1, "week_start": monday.isoformat(), "leftover_dinners": 0}
            plan = c.post("/plans", json=body).json()["id"]
            c.put(f"/plans/{plan}/dinners/0/leftovers", json={"on": True})
            c.post(f"/plans/{plan}/compare")
            c.post(f"/plans/{plan}/checkout", json={"store": "nemlig", "confirm": True})
        page = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        page.add_init_script("localStorage.setItem('madplan.kode', 't')")
        page.goto(base)
        page.wait_for_selector("#tabs:not([hidden])")
        page.click("[data-action=week-step][data-d='1']")
        rows = page.locator(".dayrow")
        box = page.locator(".day-check")
        playwright.expect(rows.nth(1)).to_contain_text("Rester:")
        box.nth(0).click()
        playwright.expect(rows.nth(0)).to_contain_text("Fravalgt")
        playwright.expect(rows.nth(0)).to_contain_text("ingen rester tirsdag")
        playwright.expect(rows.nth(0)).to_contain_text("Kurven i butikken er ikke ændret")
        playwright.expect(rows.nth(1)).to_contain_text("Laves i dag")
        assert page.is_hidden("#sheet")  # the tick does not also open the recipe
        assert box.nth(0).get_attribute("aria-checked") == "false"
        if shots := os.environ.get("SHOTS"):
            page.wait_for_timeout(3000)
            page.locator(".card.days").evaluate("e => scrollTo(0, e.offsetTop - 70)")
            page.screenshot(path=f"{shots}/fravalgt.png")
        rows.nth(0).locator(".name").click()
        page.click("#sheet [data-action=skip-day]")
        playwright.expect(rows.nth(1)).to_contain_text("Rester:")
        playwright.expect(rows.nth(0)).not_to_contain_text("Fravalgt")
        page.close()


def test_another_recipe_can_be_chosen_under_a_dish(site, page):
    page.goto(site)
    page.wait_for_selector("#tabs:not([hidden])")
    page.click("[data-tab=retter]")
    page.fill("#ret-q", "lasagne kødsovs")
    page.click("[data-action=ret-open][data-id=it-lasagne]")
    row = "[data-ret=it-lasagne]"
    assert page.get_attribute(f"{row} .options-now a", "href").startswith("https://www.valdem")
    for key, source in [("arla", "arla.dk"), ("madplan", None)]:
        page.click(f"{row} [data-action=ret-options]")
        page.click(f"{row} [data-key={key}]")
        page.wait_for_selector(f"{row} [data-key={key}][aria-pressed=true]", state="attached")
        link = page.query_selector(f"{row} .options-now a")
        assert (source in link.get_attribute("href")) if source else link is None
    press(page, "os")
    page.click("[data-row=week] > summary")
    page.wait_for_selector("[name=recipe-source]")
    assert page.input_value("[name=recipe-source]:checked") == "valdemarsro"
    with page.expect_response(lambda r: r.request.method == "PATCH") as saved:
        page.click(".choices label:has([name=recipe-source][value=arla])")
    assert saved.value.json()["recipe_source"] == "arla"
    page.evaluate("renderSettings()")  # what they opened stays open, until they leave
    assert page.is_visible("[data-row=week] [data-key=plan_days] >> nth=0")
    press(page, "uge")
    press(page, "os")
    assert not page.is_visible("[data-row=week] [data-key=plan_days] >> nth=0")
    assert broken_by(page) == []


def test_a_recipe_can_be_changed_from_the_plan(site, page):
    auth = {"Authorization": "Bearer t"}
    page.goto(site)
    page.wait_for_selector("#tabs:not([hidden])")
    plan = page.evaluate("state.plan.id")
    day = page.evaluate("state.plan.dinners.findIndex(d => !d.leftover && d.date >= todayIso())")
    url = f"{site}/plans/{plan}/dinners/{day}/swap"
    body = {"recipe_id": "it-spaghetti-carbonara"}
    assert httpx.post(url, json=body, headers=auth, timeout=60).is_success
    page.reload()
    page.wait_for_selector("#tabs:not([hidden])")
    page.evaluate(f"openDinner({day})")
    page.click("#sheet [data-action=ret-options]")
    page.click("#sheet [data-key=valdemarsro2]")
    page.wait_for_selector("#sheet [data-key=valdemarsro2][aria-pressed=true]", state="attached")
    assert "piskefløde" in page.inner_text("#sheet").lower()
    kept = httpx.get(f"{site}/plans/{plan}", headers=auth).json()
    assert kept["variants"]["it-spaghetti-carbonara"] == "valdemarsro2"
    assert broken_by(page) == []


def test_one_tap_on_a_choice_saves_it(site, page):
    auth = {"Authorization": "Bearer t"}

    def profile():
        return httpx.get(f"{site}/profile", headers=auth).json()

    def saved(change):
        with page.expect_response(
            lambda r: r.url.endswith("/profile") and r.request.method == "PATCH"
        ):
            change()
        return profile()

    def picked(group):
        return page.input_value(f".choices input[name={group}]:checked")

    before = profile()
    # An answer the app does not offer is shown, not replaced.
    after = {**before, "rules": {**before["rules"], "weekend_max_cook_minutes": 50}}
    after["members"] = [{**before["members"][0], "age_group": "voksen", "madpakke": True}]
    after["members"] += before["members"][1:]
    body = {"before": before, "after": after}
    before = httpx.patch(f"{site}/profile", headers=auth, json=body).raise_for_status().json()
    page.set_viewport_size({"width": 320, "height": 700})
    page.goto("about:blank")
    page.goto(f"{site}/#os")
    page.wait_for_selector(".fold")
    page.evaluate("document.querySelectorAll('.fold').forEach((d) => { d.open = true; })")
    page.wait_for_selector(".choices")
    assert picked("weekend_max_cook_minutes") == "50"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    heights = page.eval_on_selector_all(
        ".choices label", "ls => ls.map(l => l.getBoundingClientRect().height)"
    )
    assert min(heights) >= 44
    for box in page.locator(".stepper button").all():  # − and +, also on a narrow phone
        size = box.bounding_box()
        assert min(size["width"], size["height"]) >= 44

    rule = ".choices label:has([name=max_cook_minutes][value='%s'])"
    now = saved(lambda: page.click(rule % 20))
    assert now == {**before, "rules": {**before["rules"], "max_cook_minutes": 20}}
    now = saved(lambda: page.keyboard.press("ArrowRight"))  # the keyboard goes on from there
    assert now["rules"]["max_cook_minutes"] == 30
    now = saved(lambda: page.click(rule % ""))
    assert now["rules"]["max_cook_minutes"] is None
    now = saved(lambda: page.click(".choices label:has([name=home_store][value=bilkatogo])"))
    assert now["home_store"] == "bilkatogo"
    # Past "baby" by mistake and back: the person is as before, and the keyboard keeps its place.
    people = now["members"]
    assert people[0]["madpakke"]
    page.focus("[name=age-0]:checked")
    page.keyboard.press("ArrowLeft")
    assert picked("age-0") == "baby"
    page.keyboard.press("ArrowRight")
    assert page.evaluate("saveProfile()") and profile()["members"] == people
    page.reload()
    page.wait_for_selector(".choices", state="attached")
    assert picked("max_cook_minutes") == "" and picked("home_store") == "bilkatogo"
    assert broken_by(page) == []


def test_a_dish_is_put_on_the_day_they_tap(site, page):
    page.goto("about:blank")
    page.goto(f"{site}/#retter")
    page.fill("#ret-q", "pandekager")
    page.locator(".ret:has(.ret-pick) [data-action=ret-open]").first.click()
    page.click("[data-action=ret-plan]")
    days = page.locator("#dish-day label")
    days.nth(2).click()
    day = int(page.input_value("#dish-day input:checked"))
    plan = page.evaluate("state.plan")
    assert plan["dinners"][day]["name"] in page.inner_text("#dish-day p")
    page.click("[data-action=dish-add]")
    page.wait_for_selector("#sheet", state="hidden")
    assert page.evaluate("state.plan.extras.at(-1).date") == plan["dinners"][day]["date"]
    assert broken_by(page) == []


def shopping(page):
    press(page, "indkob")
    page.wait_for_selector("[data-section=daily]")


def on_list(page):
    return page.evaluate("Object.fromEntries(goodsItems().map((g) => [g.name, g.quantity]))")


def wait_true(page, script, arg=None):
    """Ask again and again from here: the page's own rules refuse Playwright's waiting."""
    end = time.monotonic() + 10
    while not page.evaluate(script, arg):
        assert time.monotonic() < end, script
        time.sleep(0.05)


def wait_list(page, name, quantity):
    wait_true(
        page,
        "([n, q]) => (goodsItems().find((g) => g.name === n)?.quantity ?? 0) === q",
        [name, quantity],
    )


def test_a_good_no_store_has_is_added_by_name_and_undo_brings_it_back(site, page):
    asked = []
    page.on("dialog", lambda m: (asked.append(m.message), m.accept()))
    page.goto(f"{site}/")
    shopping(page)
    page.click("[data-good=menu-search][data-id=dagligvarer]")
    page.keyboard.type("Skummetmælk")
    page.click("[data-good=menu-name][data-name='Skummetmælk']")  # the whole word is read
    wait_list(page, "Skummetmælk", 1)
    more = ".good:has([aria-label='Fjern Skummetmælk']) [data-good=more]"
    page.click(more)
    page.click(more)  # quick taps all count
    wait_list(page, "Skummetmælk", 3)
    page.click('.good-bin[aria-label="Fjern Skummetmælk"]')
    wait_list(page, "Skummetmælk", 0)
    page.click("#toast button")
    wait_list(page, "Skummetmælk", 3)
    page.click('.good-bin[aria-label="Fjern Skummetmælk"]')
    wait_list(page, "Skummetmælk", 0)
    assert asked == [] and not broken_by(page)


def test_a_saving_is_a_percentage_or_whole_kroner(site, page):
    page.goto(f"{site}/")
    press(page, "indkob")
    say = "([t, n, c, p]) => savingText(t, n, c, p)"
    for args, text in [
        (["Spar 25%", "20", 1, "15"], "−25%"),
        (["Tilbud", "20", 1, "8.50"], "−12 kr"),
        ([None, "20", 1, "8"], "−12 kr"),
        (["2 for 30", "20", 2, "30"], "−10 kr"),
        (["Tilbud", None, 1, "15"], ""),
        (["Tilbud", "15", 1, "15"], ""),
    ]:
        assert page.evaluate(say, args) == text


def test_days_that_passed_before_the_purchase_are_empty(browser, tmp_path, monkeypatch):
    from madplan import planner

    start = date.today() - timedelta(days=2)
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    with serving(app) as base:
        monkeypatch.setattr(planner, "today", lambda: start)
        with httpx.Client(base_url=base, headers={"Authorization": "Bearer t"}, timeout=60) as c:
            body = {"seed": 1, "week_start": start.isoformat(), "days": 7, "leftover_dinners": 0}
            plan = c.post("/plans", json=body).json()
            c.put(f"/plans/{plan['id']}/dinners/1/leftovers", json={"on": True})
        monkeypatch.setattr(planner, "today", date.today)
        page = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("localStorage.setItem('madplan.kode', 't')")
        page.goto(base)
        rows = page.locator(".dayrow")
        playwright.expect(rows).to_have_count(5)  # the two that passed are not shown
        playwright.expect(rows.nth(0)).to_contain_text("Laves i dag")
        assert page.locator(".day-check").count() == 5
        playwright.expect(page.locator(".week-head .sub")).to_contain_text("5 af 7 dage")
        if shots := os.environ.get("SHOTS"):
            page.locator(".card.days").evaluate("e => scrollTo(0, e.offsetTop - 70)")
            page.screenshot(path=f"{shots}/gaaet.png")
        page.click("[data-action=new-plan]:has-text('Lav planen om')")
        assert page.locator("#sheet input[type=checkbox]").count() == 4  # none for the dishes
        playwright.expect(page.locator("#sheet")).to_contain_text("får nye retter")
        if shots:
            page.wait_for_timeout(500)
            page.screenshot(path=f"{shots}/lav-om.png")
        page.reload()
        text = page.locator(".dayrow").first.locator("xpath=../..").inner_text()
        for gone in ("Fjern fluebenet", "er taget ud", "i har købt", "Rester og holdbarhed"):
            assert gone not in text
        page.evaluate(
            "api(`/plans/${state.plan.id}/purchase`, { method: 'PUT', body: { all_days: true } })"
        )
        page.reload()
        playwright.expect(rows).to_have_count(5)
        playwright.expect(rows.nth(0)).to_contain_text("Rester:")
        assert errors == []
        page.close()


def test_two_phones_share_the_ticks_also_after_a_time_without_internet(site, page, browser):
    other = browser.new_context(service_workers="block")
    other.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
    phones = [page, other.new_page()]
    for p in phones:
        open_shop(site, p)
        open_cart(p)
        p.wait_for_selector("[data-section=cart] [data-buy]")
    first, second = phones
    ticked = "(n) => document.querySelectorAll('[data-section=cart] [data-buy]')[n].checked"
    first.locator("[data-section=cart] [data-buy]").nth(0).check()
    second.locator("[data-section=cart] [data-buy]").nth(1).check()
    for p in phones:
        wait_true(p, ticked, 0)
        wait_true(p, ticked, 1)
    other.set_offline(True)
    second.locator("[data-section=cart] [data-buy]").nth(2).check()
    wait_true(second, "() => document.querySelector('[data-ticks]').textContent.includes('sendes')")
    first.locator("[data-section=cart] [data-buy]").nth(0).uncheck()
    other.set_offline(False)
    wait_true(first, ticked, 2)
    wait_true(second, f"() => !({ticked})(0) && ({ticked})(2)")
    assert not broken_by(page)
    other.close()


def test_what_one_phone_changes_shows_on_the_other(site, page, browser):
    other = browser.new_context(service_workers="block")
    other.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
    second = other.new_page()
    for p in (page, second):
        p.goto(f"{site}/#uge")
        p.wait_for_selector(".day-check")
        p.evaluate("lookAtHousehold()")
    was, stale = page.evaluate("[state.plan.dinners[1].recipe_id, state.plan.dinners[2].recipe_id]")
    page.evaluate("swapDinner(1)")
    wait_true(page, "(id) => state.plan.dinners[1].recipe_id !== id", was)
    dish = page.evaluate("state.plan.dinners[1].name")
    playwright.expect(second.locator("#main")).to_contain_text(dish, timeout=15000)
    playwright.expect(second.locator("#toast")).to_contain_text("på en anden telefon")
    assert page.locator("#toast").inner_text().find("anden telefon") < 0  # its own change

    # both change the same day before they have seen the other's: the last one is told
    second.evaluate("household.look = Promise.resolve()")  # does not look for now
    page.evaluate("swapDinner(2)")
    wait_true(page, "(id) => state.plan.dinners[2].recipe_id !== id", stale)
    kept = page.evaluate("state.plan.dinners[2].name")
    second.evaluate("swapDinner(2).catch((e) => { window.refused = e.status; }); 0")
    wait_true(second, "() => window.refused === 409")
    second.evaluate("household.look = null; lookAtHousehold()")
    playwright.expect(second.locator("#main")).to_contain_text(kept)
    assert not broken_by(page)
    other.close()


def test_a_sold_out_product_is_replaced_with_one_tap(browser, tmp_path):
    from .test_shared import SoldOut, substitutes

    gateway = SoldOut()
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), gateway)
    with serving(app) as base:
        auth = {"Authorization": "Bearer t"}
        with httpx.Client(base_url=base, headers=auth, timeout=60) as c:
            plan = c.post("/plans", json={"seed": 1, "week_start": date.today().isoformat()})
            pid = plan.json()["id"]
            names = [i["name"] for i in c.get(f"/plans/{pid}/shopping-list").json()["items"]]
            # Not aubergine: the demo store has no stand-in for it.
            gateway.gone = next(n for n in names if substitutes.near(n) and n != "aubergine")
            c.post(f"/plans/{pid}/compare")
        context = browser.new_context(
            service_workers="block", viewport={"width": 390, "height": 844}, device_scale_factor=2
        )
        context.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
        page = context.new_page()
        page.goto(f"{base}/#indkob")
        tap = page.locator("[data-good=instead]").first
        shots = os.environ.get("SHOTS")
        if shots:
            tap.scroll_into_view_if_needed()
            page.screenshot(path=f"{shots}/udsolgt.png")
        tap.click()  # scrolls to it by itself, also when the page is drawn again meanwhile
        playwright.expect(page.locator("#toast")).to_contain_text("i stedet for")
        open_cart(page)
        line = page.locator(".line.bought", has_text="valgt af jer")
        playwright.expect(line).to_be_visible()
        prices = "[...document.querySelectorAll('[data-fold]')].map((f) => [...f.querySelectorAll('.price')].map((e) => parseFloat(e.textContent.replace('.', '').replace(',', '.'))))"
        page.click("[data-tab=uge]")
        page.click("[data-tab=indkob]")
        page.wait_for_selector(".line.bought")
        shown = page.evaluate(prices)
        assert sum(map(len, shown)) > 5 and len(shown) > 2
        assert all(fold == sorted(fold, reverse=True) for fold in shown)
        nth = next(i for i, fold in enumerate(shown) if len(set(fold)) > 1)
        # new prices do not move the lines while the cart is open
        names = (
            f"[...document.querySelectorAll('[data-fold]')[{nth}].querySelectorAll('[data-buy]')]"
            ".map((e) => e.dataset.buy)"
        )
        before = page.evaluate(names)
        page.evaluate(
            """(item) => { inCart(selectedQuote()).find((l) => l.item === item)
                .product.line_total = '9999'; renderShop(); }""",
            before[-1],
        )
        assert page.evaluate(names) == before
        page.evaluate("show('uge'); show('indkob')")
        wait_true(
            page, f"(old) => ({names})[0] === old && ({prices})[{nth}][0] === 9999", before[-1]
        )
        cart = page.locator("[data-section=cart]").inner_text()
        assert " 1 stk" not in cart
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        page.click("[data-cart-search]")
        page.click("[data-shelf=page]")
        page.keyboard.type("spinat")  # the field is ready
        found = page.locator("#cart-found")
        playwright.expect(found).to_contain_text(f"til {gateway.gone}")
        playwright.expect(page.locator("#shelf-list")).to_contain_text("Alle varer")
        if shots:
            page.screenshot(path=f"{shots}/soeg.png")
        page.click("[data-shelf=close]")
        if shots:
            line.scroll_into_view_if_needed()
            page.wait_for_timeout(4000)
            page.screenshot(path=f"{shots}/kurv.png")
        context.close()


PHONE = """
  const phone = { endpoint: 'https://fcm.googleapis.com/fcm/send/abc',
    toJSON: () => ({ endpoint: phone.endpoint, keys: { p256dh: '%s', auth: '%s' } }),
    unsubscribe: async () => { window.on = null; } };
  const worker = { pushManager: { getSubscription: async () => window.on,
    subscribe: async () => (window.on = phone) } };
  Object.defineProperty(navigator, 'serviceWorker', { value: { register: async () => worker,
    getRegistration: async () => worker, ready: Promise.resolve(worker) } });
  Notification.requestPermission = async () => 'granted';
"""


def test_reminders_are_turned_on_changed_and_off(browser, tmp_path):
    from madplan import push

    from .test_push import AUTH, KEY

    settings = Settings(store_mode="demo", data_dir=tmp_path, api_token="t")
    sender = push.Sender(tmp_path / "key.pem", "https://madplan.example")
    with serving(create_app(settings, DemoGateway(), sender=sender)) as base:
        fill(base)
        context = browser.new_context(viewport={"width": 390, "height": 844})
        context.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
        context.add_init_script(PHONE % (KEY, AUTH))
        page = context.new_page()
        page.goto(f"{base}/#os")
        page.click("[data-row=push] > summary")
        page.click("[data-action=push-on]")
        page.wait_for_selector("[data-push=thaw]:checked")
        page.locator("[data-push=plan]").uncheck()
        page.click(".choices label:has([data-push-hour][value='8'])")
        book = push.PhoneBook(Storage(tmp_path))
        end = time.monotonic() + 5
        while (saved := book.load()[0]).hour != 8 and time.monotonic() < end:
            time.sleep(0.05)
        assert (saved.hour, saved.kinds) == (8, ["thaw", "shop"])
        page.wait_for_selector("[data-row=push] > summary:has-text('kl. 8')")
        if shots := os.environ.get("SHOTS"):
            page.locator("[data-row=push]").screenshot(path=f"{shots}/push.png")
        page.click("[data-action=push-off]")
        page.wait_for_selector("[data-action=push-on]")
        assert not book.load() and not page.evaluate("window.on")
        context.close()


def test_the_time_of_year_can_be_turned_off_and_is_remembered(browser, tmp_path):
    from madplan.storage import Storage

    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    with serving(app) as base:
        fill(base)
        page = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        page.add_init_script("localStorage.setItem('madplan.kode', 't')")
        page.goto(base)
        again = "[data-action=new-plan]:has-text('Lav planen om')"
        page.click(again)
        season = page.locator("#np-season")
        assert season.is_checked()
        season.uncheck()
        page.click("[data-action=make-plan]")
        playwright.expect(page.locator("#toast")).to_contain_text("Ny madplan klar")
        assert Storage(tmp_path).load_profile().rules.seasonal is False
        page.reload()
        page.click(again)
        assert not season.is_checked()
        page.close()


def shot(page, name):
    """A picture to look at, when SHOTS says where."""
    if shots := os.environ.get("SHOTS"):
        page.wait_for_timeout(500)
        page.screenshot(path=f"{shots}/{name}.png")


def test_a_dish_is_changed_from_suggestions_or_a_search(phone):
    page, _ = phone
    expect = playwright.expect
    page.click("[data-tab=uge]")
    page.evaluate("openDinner(1)")
    page.click("#sheet [data-action=choose]")
    rows = page.locator("#find-list h3:has-text('Forslag') ~ .pick")
    expect(rows.first).to_be_visible()
    assert page.evaluate("state.find.suggested.length") >= 3
    shot(page, "byt")
    page.fill("#find-q", "kartoffel")
    expect(page.locator("#find-list h3")).to_have_count(0)
    page.fill("#find-q", "")
    name = rows.first.locator("b").inner_text().removeprefix("❤️ ")
    rows.first.click()
    page.click("[data-action=dish-swap]")
    expect(page.locator(".dayrow[data-day='1'] .name")).to_contain_text(name)
    assert broken_by(page) == []


def test_days_with_rye_bread_are_chosen_and_shown(browser, tmp_path):
    from madplan import rye
    from madplan.storage import Storage

    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    with serving(app) as base:
        fill(base)
        page = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        page.add_init_script("localStorage.setItem('madplan.kode', 't')")
        page.goto(base)
        page.click("[data-action=new-plan]:has-text('Lav planen om')")
        more = page.locator("[data-target=np-rye][data-d='1']")
        for _ in range(20):
            more.click()
        days = page.locator("#np-days").inner_text()
        assert page.locator("#np-rye").inner_text() == days  # never more than the plan has
        for _ in range(int(days) - 2):
            page.locator("[data-target=np-rye][data-d='-1']").click()
        shot(page, "rygbroed-valg")
        page.click("[data-action=make-plan]")
        playwright.expect(page.locator("#toast")).to_contain_text("Ny madplan klar")
        assert Storage(tmp_path).load_profile().rules.rye_dinners == 2
        rows = page.locator(".dayrow:has-text('Glutenfrit rugbrød med'):not(.gone)")
        shot(page, "rygbroed-uge")
        plan = Storage(tmp_path).list_plans()[0]
        n = next(n for n, d in enumerate(plan.dinners) if rye.is_rye(d.recipe_id))
        assert rows.count() >= 1
        page.click(f".dayrow[data-day='{n}'] .name")
        swap = page.locator("[data-action=swap]:not([data-rye])")
        playwright.expect(swap).to_contain_text("Andet pålæg")
        assert not page.locator("[data-action=fav], input[data-action=leftovers]").count()
        shot(page, "rygbroed-dag")
        swap.click()
        playwright.expect(page.locator("#toast")).to_contain_text("rugbrød med")
        row = page.locator(f".dayrow[data-day='{n}'] .name")
        for button, bread in (("Varm mad i stedet", False), ("Rugbrød i stedet", True)):
            row.click()
            shot(page, f"skift-{int(bread)}")
            page.click(f"[data-action=swap]:has-text('{button}')")
            has = playwright.expect(row)
            (has.to_contain_text if bread else has.not_to_contain_text)("rugbrød med")
        page.close()


def test_a_product_is_swapped_and_remembered(browser, tmp_path):
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    with serving(app) as base:
        fill(base)
        context = browser.new_context(
            service_workers="block", viewport={"width": 390, "height": 844}, device_scale_factor=2
        )
        context.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        swap_and_back(base, page)
        context.close()


def swap_and_back(base, page):
    open_shop(base, page)
    open_cart(page)
    row = page.locator("[data-section=cart] .line", has=page.locator("[data-good=swap]")).first
    line = row.locator("[data-good=swap]").get_attribute("data-line")
    row.locator("[data-good=swap]").click()
    page.wait_for_selector("#swap-now >> text=Valgt nu")
    page.fill("#goods-q", "rugbrød")
    page.press("#goods-q", "Enter")
    page.locator("[data-good=take]", has_text="Glutenfri rugbrød").click()
    page.wait_for_selector("text=Skal appen huske det?")
    shot(page, "skift-husk")
    page.click("[data-remember='1']")
    page.wait_for_selector("#sheet", state="hidden")
    mine = page.locator(f'[data-section=cart] .line:has([data-line="{line}"])')
    playwright.expect(mine).to_contain_text("Glutenfri rugbrød")
    playwright.expect(mine).to_contain_text("favorit")
    mine.scroll_into_view_if_needed()
    shot(page, "skift-kurv")

    mine.locator("[data-good=swap]").click()  # and back again
    page.wait_for_selector("[data-good=take]")
    shot(page, "skift-liste")
    page.click("[data-good=swap-back]")
    page.wait_for_selector("#sheet", state="hidden")
    playwright.expect(mine).not_to_contain_text("favorit")
    assert not broken_by(page)


def test_every_product_can_be_searched_and_added(tmp_path, browser):
    """Search, open a product, put it on the list. The picture is the store's own, or our icon."""
    goods = Catalogue(tmp_path / "catalogue.sqlite")
    link = "https://product-images.nemlig.io/{}.webp"
    goods.replace("nemlig", [
        Product("nemlig", "1", "Bagekartofler", "18.00", size="1 kg", category="Frugt og grønt", image=link.format(1)),
        Product("nemlig", "2", "Perlekartofler", "20.00", size="1 kg", category="Frugt og grønt", image=link.format(2),
                offer_text="2 stk. 30,-"),
        Product("nemlig", "3", "Rugbrød", "20.00", category="Brød, kiks og kager"),
    ])  # fmt: skip
    drawn = io.BytesIO()
    Image.new("RGB", (400, 400), "red").save(drawn, "PNG")

    def pictures(request):
        ok = request.url.path == "/1.webp"
        return httpx.Response(200 if ok else 404, content=drawn.getvalue() if ok else b"")

    app = create_app(
        Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway(), goods=goods,
        picture_transport=httpx.MockTransport(pictures),
    )  # fmt: skip
    expect = playwright.expect
    with serving(app) as base:
        fill(base)
        context = browser.new_context(
            service_workers="block", viewport={"width": 360, "height": 740}
        )
        context.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{base}/#varer")
        expect(page.locator("#title")).to_have_text("Søg")
        page.fill("#shelf-q", "kartofler")
        rows = page.locator(".shelf-row")
        expect(rows).to_have_count(2)
        shown = rows.filter(has_text="Bagekartofler").locator(".pic img")
        expect(shown).to_have_js_property("naturalWidth", 240)
        expect(rows.filter(has_text="Perlekartofler").locator(".pic img")).to_have_count(0)
        page.click("[data-shelf=bulk]")
        expect(rows).to_have_count(1)
        page.click("[data-shelf=offers]")  # the one or the other
        expect(page.locator("[data-shelf=bulk]")).to_have_attribute("aria-pressed", "false")
        expect(rows).to_have_count(0)
        page.click("[data-shelf=offers]")
        expect(rows).to_have_count(2)
        rows.filter(has_text="Bagekartofler").locator("[data-shelf=open]").click()
        page.click("#shelf-sheet [data-shelf=add]")
        expect(rows.locator("[data-good=more]")).to_have_count(1)
        if page.locator(".sheet-x").is_visible():
            page.click(".sheet-x")
        page.fill("#shelf-q", "rugbrød")
        expect(page.locator("#shelf-list")).to_contain_text("1 vare med gluten")
        assert page.evaluate("document.documentElement.scrollWidth") <= 360
        page.click("[data-shelf=close]")
        good = page.locator("#goods .good", has_text="Bagekartofler")
        expect(good.locator(".pic img")).to_have_js_property("naturalWidth", 240)
        # An offer shows the same picture, in the list and when opened
        page.evaluate("""() => { state.offers = [{ store: "nemlig", id: "1", name: "Bagekartofler",
            title: "Bagekartofler", price: "18.00", dishes: [], section: "other", available: true }];
            document.body.insertAdjacentHTML("beforeend", `<div id="t">${offerRow(state.offers[0])}</div>`);
            openOffer("nemlig", "1"); }""")
        for spot in ("#t .offer", "#sheet-body"):
            expect(page.locator(f"{spot} .pic img")).to_have_js_property("naturalWidth", 240)
        assert errors == []
        context.close()


def test_the_back_button_closes_a_dish_and_stays_in_the_app(site, page):
    page.goto("about:blank")
    page.goto(site)
    dish = page.locator('[data-action="open-dinner"]').first
    sheet = playwright.expect(page.locator("#sheet"))
    title = playwright.expect(page.locator("#title"))
    for _ in range(2):  # closed with the cross in between, which must not leave a dead step
        dish.click()
        sheet.to_be_visible()
        page.click("#sheet .sheet-x")
        sheet.to_be_hidden()
        page.wait_for_function("backSteps === 0 && !backMoving")
        dish.click()
        sheet.to_be_visible()
        page.go_back()
        sheet.to_be_hidden()
        title.to_have_text("Madplan")

    # A dish found by a search goes back to the search, and then to the plan.
    page.click("[data-action=find-dish]")
    page.click("[data-action=find-open] >> nth=0")
    page.wait_for_selector("#dish-body")
    page.go_back()
    page.wait_for_selector("[data-action=find-open]")
    page.go_back()
    sheet.to_be_hidden()

    # From a page under a tab: first the tab, then the plan. Also after a reload.
    press(page, "indkob")
    page.evaluate("show('varer')")
    title.to_have_text("Søg")
    page.go_back()
    title.to_have_text("Indkøb")
    page.reload()
    title.to_have_text("Indkøb")
    page.go_back()
    title.to_have_text("Madplan")
    assert page.url.endswith("#uge")
    assert broken_by(page) == []
    page.go_back()  # nothing is open: now it leaves
    page.wait_for_url("about:blank")


def test_a_dish_shows_one_list_with_portions_and_basics(phone):
    page, _ = phone
    expect = playwright.expect
    page.click("[data-tab=uge]")
    day, dish = page.evaluate("""() => { const n = state.plan.dinners.findIndex((d) =>
        !d.leftover && d.offers.length); return [n, state.plan.dinners[n]]; }""")
    page.evaluate("(n) => openDinner(n)", day)
    page.wait_for_selector("#recipe-body ul.ing")
    text = page.inner_text("#sheet-body")
    for gone in (
        "Hovedingrediensen",
        "har I",
        "skal være glutenfri",
        "ifølge butikken",
        "Person 3",
    ):
        assert gone not in text
    assert page.locator("#recipe-body li", has_text="Tilbud").count() >= 1
    order = [t.split(" ·")[0] for t in page.locator("#sheet-body h3").all_text_contents()]
    assert order.index("Ingredienser") < order.index("Sådan gør du") < order.index("Skift retten")

    # Whole portions, up and down. What they tap quickly is saved once, and the list follows.
    number = page.locator("#recipe-body .portions b")
    cook = int(dish["cook_portions"])
    expect(number).to_have_text(re.compile(rf"^{cook} portion"))
    amounts = page.locator("#recipe-body li").all_inner_texts()
    with page.expect_response(lambda r: r.url.endswith("/portions")) as saved:
        page.click("[data-action=portions][data-d='1']")
        page.click("[data-action=portions][data-d='1']")
    expect(number).to_have_text(f"{cook + 2} portioner")
    assert saved.value.json()["dinners"][day]["cook_portions"] == cook + 2
    assert page.locator("#recipe-body li").all_inner_texts() != amounts

    # Something they are expected to have is not bought, until they choose it.
    basis = page.locator("#recipe-body li", has_text="Basisvare").locator(".buy-check").first
    name = basis.get_attribute("data-name")
    expect(basis).to_have_attribute("aria-checked", "false")
    basis.click()
    expect(basis).to_have_attribute("aria-checked", "true")
    assert page.evaluate("(n) => !!onList(n)", name)
    page.wait_for_timeout(300)
    shot(page, "ret")
    basis.click()
    expect(basis).to_have_attribute("aria-checked", "false")
    assert not page.evaluate("(n) => !!onList(n)", name)

    # What goes with it is only suggested, and one tap puts it on the list.
    sides = page.locator("#sheet h3:has-text('Forslag til tilbehør') + ul .buy-check")
    planned = page.evaluate(
        "() => api(`/plans/${state.plan.id}/shopping-list`).then((l) => l.items.map((i) => i.name))"
    )  # one the plan buys already is asked about: twice?
    names = [sides.nth(n).get_attribute("data-name") for n in range(sides.count())]
    side = sides.nth(next(n for n, name in enumerate(names) if name.split()[0] not in planned))
    expect(side).to_have_attribute("aria-checked", "false")
    side.click()
    expect(side).to_have_attribute("aria-checked", "true")
    assert page.evaluate("(n) => !!onList(n)", side.get_attribute("data-name"))
    side.click()
    expect(side).to_have_attribute("aria-checked", "false")

    # Everything else is chosen from the start, and can be left out when they have it.
    bought = (
        "() => api(`/plans/${state.plan.id}/shopping-list`).then((l) => l.items.map((i) => i.name))"
    )
    first = page.locator("#recipe-body li:not(:has-text('Basisvare')) .buy-check").first
    name = first.get_attribute("data-name")
    count = len(page.evaluate(bought))
    expect(first).to_have_attribute("aria-checked", "true")
    with page.expect_response(lambda r: r.url.endswith("/ingredients")):
        first.click()
    expect(page.locator("#recipe-body li.off")).to_contain_text(re.compile(name, re.IGNORECASE))
    assert len(page.evaluate(bought)) <= count
    with page.expect_response(lambda r: r.url.endswith("/ingredients")):
        first.click()
    expect(page.locator("#recipe-body li.off")).to_have_count(0)
    assert len(page.evaluate(bought)) == count
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    assert broken_by(page) == []


def test_the_app_asks_whether_they_bought_only_after_the_store(browser, tmp_path):
    """REMA's orders cannot be seen, so the household is asked when it is back, and only once."""
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    expect = playwright.expect
    with serving(app) as base:
        auth = {"Authorization": "Bearer t"}
        with httpx.Client(base_url=base, headers=auth, timeout=60) as c:
            body = {"seed": 1, "week_start": date.today().isoformat()}
            plan = c.post("/plans", json=body).json()["id"]

            def phone():
                context = browser.new_context(
                    service_workers="block", viewport={"width": 390, "height": 844}
                )
                context.add_init_script("localStorage.setItem('madplan.kode', 't')")
                page = context.new_page()
                page.errors = []
                page.on("pageerror", lambda e: page.errors.append(str(e)))
                page.goto(base)
                page.wait_for_selector(".dayrow")
                return page

            mine, partner = phone(), phone()
            question = "Har I købt hos REMA 1000?"
            expect(mine.locator("#main")).not_to_contain_text("købt")
            press(mine, "indkob")
            expect(mine.locator("#main [data-action=bought]")).to_have_count(0)

            # Leaving: nothing is asked before they are back. The other phone is not asked at once.
            mine.evaluate("rememberSent('rema1000')")
            wait_true(mine, "() => sentTo().saved")
            assert mine.evaluate("askState()") == ""
            mine.goto(base + "/#indkob")
            mine.reload()
            expect(mine.locator("#main")).to_contain_text(question)
            shot(mine, "bekraeft-koeb")
            partner.reload()
            partner.wait_for_selector(".dayrow")
            expect(partner.locator("#main")).not_to_contain_text(question)

            # Not yet: only a small button in Indkøb, also after a reload. It asks again tomorrow.
            mine.click("[data-action=sent-no]")
            expect(mine.locator("#main")).not_to_contain_text(question)
            expect(mine.locator("#main [data-action=bought]")).to_have_count(1)
            press(mine, "uge")
            expect(mine.locator("#main [data-action=bought]")).to_have_count(0)
            mine.evaluate("""() => { state.plan.sent.later = new Date(Date.now() - 864e5).toISOString();
                render(); }""")
            expect(mine.locator("#main")).to_contain_text(question)

            # One answers, and the question is gone on both phones.
            partner.evaluate(
                "() => { state.plan.sent.at = '2020-01-01T00:00:00Z'; "
                "state.plan.sent.later = null; render(); }"
            )
            expect(partner.locator("#main")).to_contain_text(question)
            mine.click("[data-action=bought]")
            expect(mine.locator("#main")).to_contain_text("✓ Købt")
            partner.evaluate("lookAtHousehold()")
            expect(partner.locator("#main")).to_contain_text("✓ Købt")
            expect(partner.locator("#main")).not_to_contain_text(question)
            assert c.get(f"/plans/{plan}").json()["purchase"]["store"] == "rema1000"
            assert mine.errors == partner.errors == []


def test_back_from_paying_they_are_asked_and_see_a_week_without_prices(browser, tmp_path):
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    expect = playwright.expect
    with serving(app) as base:
        with httpx.Client(base_url=base, headers={"Authorization": "Bearer t"}, timeout=60) as c:
            c.post("/plans", json={"seed": 1, "week_start": date.today().isoformat()})
        page = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("localStorage.setItem('madplan.kode', 't')")
        page.goto(base)
        page.wait_for_selector(".dayrow")

        def pay():
            page.evaluate("rememberSent('nemlig', true)")
            wait_true(page, "() => sentTo().saved")
            page.reload()

        pay()
        sheet = page.locator("#sheet-body")
        expect(sheet).to_contain_text("Har I købt varerne?")
        sheet.locator("[data-action=sent-no]").click()
        expect(page.locator("#sheet")).to_be_hidden()
        pay()  # also after "not yet", when they go to pay again
        sheet.locator("[data-action=bought]").click()
        expect(page.locator("#main")).to_contain_text("✓ Købt")
        for gone in ("Lav planen om", "Tilføj ret"):
            assert gone not in page.locator("#main").text_content()
        # Thumbs on the dish itself: a tap rates it and does not open it.
        thumb = page.locator(".row-taste [data-list=favourite_recipes]").first
        thumb.click()
        expect(thumb).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#sheet")).to_be_hidden()
        if shots := os.environ.get("SHOTS"):
            page.locator("#toast").evaluate("e => e.hidden = true")
            page.screenshot(path=f"{shots}/koebt-uge.png")
        page.locator(".dayrow:not(:has-text('Rester')) .name").first.click()
        expect(sheet).to_contain_text("Portioner")
        for gone in ("Skift retten", "Byt", "Skift opskrift", "Lav dobbelt til i morgen", "kr."):
            assert gone not in sheet.text_content()
        expect(sheet.locator(".price")).to_have_count(0)
        # "Nulstil uge": the dishes can be chosen again, and the whole way can be gone once more.
        page.click(".sheet-x")
        page.locator("#main [data-action=not-bought]").click()
        expect(page.locator("#main")).to_contain_text("Lav planen om")
        expect(page.locator("#toast button")).to_have_text("Fortryd")
        pay()
        sheet.locator("[data-action=bought]").click()
        expect(page.locator("#main")).to_contain_text("✓ Købt")
        assert errors == []
        page.close()


def test_their_preferred_store_is_listed_first_and_says_so(browser, tmp_path):
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    with serving(app) as base:
        with httpx.Client(base_url=base, headers={"Authorization": "Bearer t"}, timeout=60) as c:
            c.post("/plans", json={"seed": 1, "week_start": date.today().isoformat()})
        page = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
        page.add_init_script("localStorage.setItem('madplan.kode', 't')")
        page.goto(f"{base}/#indkob")
        page.wait_for_selector(".dayrow, #main .hero, #main h3")
        page.evaluate("() => compare()")
        page.wait_for_selector(".card.store.sel")
        page.evaluate("""() => { state.profile.home_store = 'bilkatogo';
            state.profile.guide_step = null; renderShop(); }""")
        first = page.locator(".card.store").first
        playwright.expect(first).to_contain_text("BilkaToGo")
        playwright.expect(first).to_contain_text("Foretrukken")
        assert "Anbefalet" not in page.locator("#main").text_content()
        page.close()


WAKE_LOCK = """
window.locks = [];
Object.defineProperty(navigator, "wakeLock", { value: { request: async () => {
  const lock = { released: false, release: async () => { lock.released = true; } };
  window.locks.push(lock);
  return lock;
} } });
"""


def test_the_screen_stays_on_while_a_dish_is_open(site, browser):
    page = browser.new_page()
    page.clock.install()
    page.add_init_script(WAKE_LOCK)
    page.add_init_script("localStorage.setItem('madplan.kode', 't')")
    page.goto(site)
    held = "() => locks.filter((l) => !l.released).length"
    page.wait_for_selector('[data-action="open-dinner"]')
    assert page.evaluate(held) == 0
    page.locator('[data-action="open-dinner"]').first.click()
    page.wait_for_selector("#sheet-body ol.steps")
    page.wait_for_function(f"({held})() === 1")
    assert page.locator('[data-action="cook"]').count() == 0
    # The browser takes the lock away when the app is hidden. Back again, it is taken again.
    page.evaluate("() => { locks.at(-1).released = true; }")
    page.evaluate("() => { document.dispatchEvent(new Event('visibilitychange')); }")
    page.wait_for_function(f"({held})() === 1 && locks.length === 2")
    # Two hours without a touch: it may go dark. A touch starts the time again.
    page.clock.fast_forward("01:59:00")
    page.locator("#sheet-body h2").click()
    page.clock.fast_forward("01:59:00")
    assert page.evaluate(held) == 1
    page.clock.fast_forward("00:02:00")
    page.wait_for_function(f"({held})() === 0")
    page.locator("#sheet-body h2").click()
    page.wait_for_function(f"({held})() === 1")
    page.evaluate("() => { closeSheet(); }")
    page.wait_for_function(f"({held})() === 0")
    page.close()


class SlowPrices(DemoGateway):
    """The price look waits until ``answer`` is set, like a store that takes its time."""

    def __init__(self):
        super().__init__()
        self.answer = threading.Event()
        self.answer.set()

    async def call(self, tool, arguments):
        if tool == "compare_basket":
            while not self.answer.is_set():
                await asyncio.sleep(0.02)
        return await super().call(tool, arguments)


@pytest.fixture
def phone(browser, tmp_path):
    """A phone at Indkøb, with a plan that has no prices yet."""
    gw = SlowPrices()
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), gw)
    with serving(app) as base:
        auth = {"Authorization": "Bearer t"}
        body = {"seed": 1, "week_start": date.today().isoformat()}
        assert httpx.post(f"{base}/plans", json=body, headers=auth, timeout=60).is_success
        context = browser.new_context(
            service_workers="block", viewport={"width": 390, "height": 844},
            device_scale_factor=2, has_touch=True,
        )  # fmt: skip
        context.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(base)
        page.wait_for_selector("[data-action=confirm-plan]")
        yield page, gw
        gw.answer.set()
        context.close()


def test_the_shop_can_be_used_while_the_stores_answer(phone):
    page, gw = phone
    expect = playwright.expect
    gw.answer.clear()
    page.click("[data-action=confirm-plan]")
    button = page.locator("#cta .btn")
    expect(button).to_be_disabled()
    expect(button).to_contain_text("Læg i kurv")
    assert page.locator("#busy").is_hidden()
    shot(page, "lager-hentes")

    # Everything else still answers: a good is put on the list, and another tab is opened.
    page.click("[data-good=menu-search][data-id=dagligvarer]")
    page.keyboard.type("kaffefiltre")
    page.click("[data-good=menu-name][data-name='kaffefiltre']")  # the whole word is read
    wait_list(page, "kaffefiltre", 1)
    press(page, "tilbud")
    press(page, "indkob")
    expect(button).to_be_disabled()

    gw.answer.set()
    page.wait_for_selector(".card.store")
    expect(button).to_be_enabled()
    expect(button).to_have_attribute("data-action", "order")
    wait_true(page, "() => goodsPriced() && goodsItems().length > 0")

    # Prices that are fetched again stay in sight, and only the button waits.
    gw.answer.clear()
    page.click("#main [data-action=compare]")
    expect(button).to_be_disabled()
    assert page.locator(".card.store").count() and page.locator("#busy").is_hidden()
    shot(page, "lager-opdateres")
    gw.answer.set()
    expect(button).to_be_enabled()
    assert not broken_by(page)


def test_the_button_is_free_again_when_the_stores_never_answer(phone):
    page, gw = phone
    # The app's own limit, only shorter.
    page.evaluate(
        "() => { const t = AbortSignal.timeout; AbortSignal.timeout = () => t.call(AbortSignal, 300); }"
    )
    gw.answer.clear()
    page.click("[data-action=confirm-plan]")
    playwright.expect(page.locator("#toast")).to_contain_text("svarer ikke")
    button = page.locator("#cta .btn")
    playwright.expect(button).to_be_enabled()
    playwright.expect(button).to_contain_text("Find priser")
    assert not broken_by(page)


def test_confirm_lies_after_the_dishes_on_a_phone(phone):
    page, _ = phone
    where = """() => { const b = document.querySelector('#cta .btn').getBoundingClientRect(),
        m = document.querySelector('#main').getBoundingClientRect(),
        t = document.querySelector('#tabs').getBoundingClientRect();
        return [b.top - m.bottom, t.top - b.bottom]; }"""
    shot(page, "madplan-top")
    assert page.evaluate(where)[0] >= 0  # never over the dishes
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(200)
    after, above_tabs = page.evaluate(where)
    shot(page, "madplan-bund")
    assert after >= 0 and above_tabs >= 0  # and not behind the menu
    page.click("[data-tab=indkob]")
    playwright.expect(page.locator("#cta")).to_have_css("position", "fixed")


def test_the_nights_prices_are_shown_while_the_stores_answer(browser, tmp_path):
    gw, auth = SlowPrices(), {"Authorization": "Bearer t"}
    goods = Catalogue(tmp_path / "catalogue.sqlite")
    names = [
        "Kartofler",
        "Gulerødder",
        "Løg",
        "Hvidløg",
        "Tomater",
        "Broccoli",
        "Ris",
        "Æg",
        "Citron",
    ]
    for store in ("nemlig", "bilkatogo"):
        goods.replace(store, [
            Product(store, str(n), name, "12.00", size="1 kg", category="Frugt & grønt")
            for n, name in enumerate(names)
        ])  # fmt: skip
        goods.put_lists(store, {str(n): ("", False) for n in range(1, len(names))})
    settings = Settings(store_mode="demo", data_dir=tmp_path, api_token="t")
    with serving(create_app(settings, gw, goods=goods)) as base:
        body = {"seed": 1, "week_start": date.today().isoformat()}
        assert httpx.post(f"{base}/plans", json=body, headers=auth, timeout=60).is_success
        context = browser.new_context(
            service_workers="block", viewport={"width": 390, "height": 844}, device_scale_factor=2
        )
        context.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(base)
        gw.answer.clear()
        page.click("[data-action=confirm-plan]")
        expect = playwright.expect
        night, button = page.locator("#night-prices"), page.locator("#cta .btn")
        expect(night).to_contain_text("Foreløbige priser")
        page.click("#night-prices summary >> nth=0")
        expect(night.locator(".line").first).to_be_visible()
        expect(button).to_be_disabled()  # only to look at
        assert not night.locator("button").count()
        shot(page, "foreloebige-priser")
        gw.answer.set()
        expect(night).to_have_count(0)
        expect(button).to_have_attribute("data-action", "order")
        assert not broken_by(page)
        context.close()


def updating(page, calls):
    """The proxy's own answer, as while the app restarts: the first call to ``/plans`` and one
    look at whether the app is back."""

    def answer(route):
        calls.append(f"{route.request.method} {route.request.url.split('/', 3)[3]}")
        if calls.count(calls[-1]) == 1:
            route.fulfill(status=502, content_type="text/html", body="<h1>502 Bad Gateway</h1>")
        else:
            route.continue_()

    return answer


def test_a_plan_made_during_an_update_waits_for_the_app(tmp_path, page):
    settings = Settings(store_mode="demo", data_dir=tmp_path, api_token="t")
    with serving(create_app(settings, DemoGateway())) as base:
        fill(base)
        page.goto(base)
        page.wait_for_selector("#tabs:not([hidden])")
        calls = []
        page.route("**/plans", updating(page, calls))
        page.route("**/health", updating(page, calls))
        page.click("[data-action=new-plan]:has-text('Lav planen om')")
        page.click("[data-action=make-plan]")
        page.wait_for_selector("#busy-text:has-text('Appen opdateres')")
        page.wait_for_selector("#toast:has-text('Ny madplan klar')")
        assert calls.count("POST plans") == 2
        assert calls.count("GET health") == 2


def test_what_is_not_safe_to_send_twice_is_sent_once(site, page):
    page.goto(site)
    page.wait_for_selector("#tabs:not([hidden])")
    calls = []
    page.route("**/groceries", updating(page, calls))
    said = page.evaluate(
        "api('/groceries', {method: 'POST', body: {name: 'x'}}).catch((e) => e.message)"
    )
    assert "blev opdateret imens" in said
    assert calls == ["POST groceries"]


def test_rema_says_login_is_blocked_and_the_list_opens_each_product(phone):
    """No password is asked for in vain, and every product is one tap away."""
    page, _ = phone
    logins = {s: {"logged_in": False, "email": None} for s in ("nemlig", "bilkatogo", "rema1000")}
    logins["rema1000"]["blocked"] = True
    page.route("**/store-logins", lambda route: route.fulfill(json=logins))
    press(page, "os")
    row = page.locator('[data-login-row="rema1000"]')
    playwright.expect(row).to_contain_text("Login er spærret af REMA 1000")
    assert row.locator("button").count() == 0
    assert page.locator('[data-login-row="nemlig"] [data-action=store-login]').count() == 1
    row.evaluate(
        "(el) => { const d = el.closest('details'); if (d) d.open = true; el.scrollIntoView({ block: 'center' }); }"
    )
    shot(page, "login-spaerret")

    link = page.evaluate("""() => {
      const product = { id: "304020", quantity: 2 };
      const line = (over) => ({ status: "ok", product: { ...product, ...over } });
      return [remaLink({ store: "rema1000" }, line({})), remaLink({ store: "nemlig" }, line({})),
        remaLink({ store: "rema1000" }, line({ id: '1" onclick="x' }))];
    }""")
    assert 'href="https://shop.rema1000.dk/varer/304020"' in link[0] and "(2 stk.)" in link[0]
    assert link[1:] == ["", ""]
    assert not page.errors


def test_the_cart_is_folded_by_dish_counts_packs_and_greys_what_the_search_does_not_fit(site, page):
    page.set_viewport_size({"width": 390, "height": 1500})
    open_shop(site, page)
    # A test before this one may have changed the plan, so its prices are gone.
    page.evaluate("api(`/plans/${state.plan.id}/compare`, { method: 'POST' })")
    open_shop(site, page)
    expect = playwright.expect
    if not page.evaluate("goods.open.cart"):
        page.locator("[data-section=cart] > summary").click()
    folds = page.locator("[data-fold]")
    names = [f.get_attribute("data-fold") for f in folds.all()]
    dishes = page.evaluate("state.plan.dinners.map((d) => d.name)")
    assert len(names) == len(set(names)) and set(names) & set(dishes)
    assert not [n for n in names if n.startswith(("rester", "Rester"))]
    assert page.locator("[data-fold][open]").count() == 0
    assert "til " not in " ".join(page.locator("[data-section=cart] .line .p").all_inner_texts())
    page.locator("[data-section=cart]").evaluate("(e) => e.scrollIntoView()")
    shot(page, "folder-lukket")
    open_cart(page)
    shot(page, "folder")

    more = page.locator("[data-count='1']:enabled").first
    line = more.get_attribute("data-line")
    row = page.locator(".line.bought", has=page.locator(f'[data-count="1"][data-line="{line}"]'))
    head = page.locator("[data-section=cart] > summary")
    was = int(row.locator(".good-qty b").inner_text())
    count = int(head.inner_text().split()[0])
    more.click()
    more.click()  # both count
    expect(row.locator(".good-qty b")).to_have_text(str(was + 2))
    expect(head).to_contain_text(f"{count + 2} varer")
    expect(row).to_contain_text(f"appen foreslog {was}")
    page.reload()
    expect(row.locator(".good-qty b")).to_have_text(str(was + 2))
    page.wait_for_selector("[data-fold]")
    # Newer prices may still be on their way, and change which product a line names.
    page.wait_for_load_state("networkidle")
    wait_true(page, "() => state.comparisonLoaded && !findingPrices()")
    page.click("[data-cart-search]")
    word = page.evaluate("document.querySelector('[data-section=cart] [data-words]').dataset.words")
    page.keyboard.type(word)
    shown = page.locator("[data-section=cart] [data-words]:not(.grey)")
    # The same product can be in the cart for two dishes, so count what has all the typed words.
    fits = page.locator("[data-section=cart] [data-words]").evaluate_all(
        "(els, typed) => els.filter((e) => typed.split(/\\s+/).every((w) => e.dataset.words.includes(w))).length",
        word,
    )
    expect(shown).to_have_count(fits)
    expect(shown.first).to_be_visible()  # its dish opened
    assert page.locator("[data-section=cart] .grey").count() > 3
    page.evaluate("renderShop()")  # new prices while they type
    expect(page.locator("#cart-q")).to_be_focused()
    expect(shown).to_have_count(fits)
    shot(page, "kurvsoeg")
    page.fill("#cart-q", "enhjørning")
    expect(page.locator("#cart-none")).to_be_visible()
    page.fill("#cart-q", "")
    expect(page.locator("[data-section=cart] .grey")).to_have_count(0)
    expect(page.locator("[data-fold][open]")).to_have_count(0)  # as before the search
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    assert not broken_by(page)


def test_thumbs_teach_the_taste(site, page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(site)
    page.click("[data-action=new-plan] >> nth=0")
    page.click("[data-action=make-plan]")
    page.wait_for_selector('[data-action="open-dinner"]')
    page.locator('[data-action="open-dinner"] .name').first.click()
    up = page.locator("[data-action=taste][data-list=favourite_recipes]")
    down = page.locator("[data-action=taste][data-list=excluded_recipes]")
    for button, other in ((up, down), (down, up)):  # one takes the other away
        button.click()
        playwright.expect(button).to_have_attribute("aria-pressed", "true")
        playwright.expect(other).to_have_attribute("aria-pressed", "false")
    page.locator(".sheet-actions.taste").scroll_into_view_if_needed()
    shot(page, "smag")
    down.click()  # and again undoes it
    playwright.expect(down).to_have_attribute("aria-pressed", "false")
    playwright.expect(page.locator("#toast")).to_contain_text("Fortrudt")


def fill_again(site):
    auth = {"Authorization": "Bearer t"}
    with httpx.Client(base_url=site, headers=auth, timeout=60) as c:
        plan = c.get("/plans").json()[0]["id"]
        c.post(f"/plans/{plan}/cart/restore", json={})
        c.post(f"/plans/{plan}/compare")
        assert c.post(
            f"/plans/{plan}/checkout", json={"store": "nemlig", "confirm": True}
        ).is_success


def test_each_cart_can_be_emptied_alone(site, page, gw):
    fill_again(site)
    open_shop(site, page)
    # Not before the app has read what is in the store's cart: else there is no card to follow.
    playwright.expect(page.locator(".cart-card")).to_contain_text("Klar")
    if not page.evaluate("goods.open.cart"):
        page.click("[data-section=cart] summary")
    page.click("[data-action=empty-all]")
    page.click("[data-what=app]")
    playwright.expect(page.locator("#emptied")).to_contain_text("Retterne står stadig")
    assert gw.carts["nemlig"]  # the store's cart is left alone, and can still be seen
    playwright.expect(page.locator(".cart-card")).to_contain_text("stadig i kurven")
    page.click("#toast button")
    wait_true(page, "() => !state.plan.emptied")
    page.wait_for_selector("[data-section=cart]")
    playwright.expect(page.locator(".cart-card")).to_contain_text("Klar")
    if not page.evaluate("goods.open.cart"):
        page.click("[data-section=cart] summary")
    page.click("[data-action=empty-all]")
    page.click("[data-what=store]")
    playwright.expect(page.locator("#toast")).to_contain_text("Butikkens kurv er tømt")
    assert gw.carts["nemlig"] == {} and not page.evaluate("state.plan.emptied")
    fill_again(site)


def test_without_goods_at_the_store_only_the_plans_cart_goes_and_nothing_is_asked(site, page, gw):
    gw.carts["nemlig"] = {}
    open_shop(site, page)
    if not page.evaluate("goods.open.cart"):
        page.click("[data-section=cart] summary")
    page.click("[data-action=empty-all]")
    playwright.expect(page.locator("#emptied")).to_contain_text("Retterne står stadig")
    playwright.expect(page.locator("[data-what]")).to_have_count(0)
    page.click("#toast button")
    wait_true(page, "() => !state.plan.emptied")


def test_the_other_ingredients_stand_under_the_steps(phone):
    page, _ = phone
    page.click("[data-tab=uge]")
    page.evaluate(
        "api(`/plans/${state.plan.id}/purchase`, { method: 'PUT', body: { all_days: true } })"
        ".then((p) => { state.plan = p; })"
    )
    # The first dinner with steps and something no step names.
    day = page.evaluate("""async () => { for (const [n, d] of state.plan.dinners.entries()) {
        if (d.leftover || !d.recipe_id) continue;
        const r = await api(`/plans/${state.plan.id}/cooking/${encodeURIComponent(d.recipe_id)}`);
        const used = new Set(r.steps.flat());
        if (!used.size) continue;
        openDinner(n);
        await new Promise((done) => setTimeout(done, 500));
        if ([...document.querySelectorAll("#recipe-body h3")].some((h) =>
            h.textContent === "Øvrige ingredienser")) return n; } return null; }""")
    assert day is not None
    titles = page.locator("#recipe-body h3").all_text_contents()
    assert titles.index("Sådan gør du") < titles.index("Øvrige ingredienser")
