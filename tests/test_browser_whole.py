"""Two whole ways through the app on a phone, from the first tap to the store's cart. The store is
a made-up one that lies about its goods. By hand like ``test_browser.py``."""

from datetime import date

import pytest

from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.profile import Member, Profile
from madplan.storage import Storage

from .test_browser import broken_by, browser, playwright, serving, shot  # noqa: F401

expect = playwright.expect
WHEAT = "Vand, HVEDEMEL, solsikkeolie, salt."
UNCLEAR = "Vand, krydderiblanding, aroma, korn."


class Trap(DemoGateway):
    """For every line on the list the cheapest product has wheat in it, and only the ingredient list
    says so. With ``doubtful`` the first line has nothing but a product with that list."""

    doubtful: str | None = None
    line: str | None = None

    def _compare_basket(self, items, stores=None, images=False):
        answer = super()._compare_basket(items, stores, images)
        for quote in answer["stores"].values():
            for line in quote["lines"]:
                own = line["candidates"][0]
                if self.doubtful and (self.line or line["item"]) == line["item"]:
                    self.line = line["item"]
                    own["declaration"] = line["product"]["declaration"] = self.doubtful
                    continue
                trap = {**own, "id": f"hvede-{own['id']}", "price": "1.00", "declaration": WHEAT,
                        "line_total": str(own["quantity"])}  # fmt: skip
                self.products[trap["id"]] = trap
                line["candidates"].insert(0, trap)
                line["product"] = trap
        return answer


@pytest.fixture
def phone(browser, tmp_path):  # noqa: F811
    """(page, the store) for a household with a coeliac and no plan yet."""
    Storage(tmp_path).save_profile(
        Profile(members=[Member(name="Anna")], stores=["nemlig"], home_store="nemlig")
    )
    gw = Trap()
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), gw)
    with serving(app) as base:
        context = browser.new_context(
            service_workers="block", viewport={"width": 390, "height": 844}, has_touch=True,
            device_scale_factor=2,
        )  # fmt: skip
        context.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
        # Never the real store, whatever the app opens.
        context.route(
            lambda url: not url.startswith(base), lambda route: route.fulfill(body="butikken")
        )
        page = context.new_page()
        page.errors = []
        page.on("dialog", lambda d: d.accept())  # "Fylde kurven igen?"
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(base)
        yield page, gw
        assert not broken_by(page)
        context.close()


def make_a_plan(page):
    """From nothing to a confirmed plan with prices, as they would tap it."""
    page.click("[data-tab=uge]")
    page.locator("[data-action=new-plan]").first.click()
    page.click("[data-action=make-plan]")
    page.click("[data-action=confirm-plan]", timeout=60000)
    expect(page.locator("#cta [data-action=order]")).to_be_enabled(timeout=60000)
    assert page.evaluate("state.tab") == "indkob"


def bought(page):
    """{id: number} the app says that it has put in the cart."""
    plan = page.evaluate("state.plan.id")
    return page.evaluate("(id) => api(`/plans/${id}/checkout`)", plan)["added"]


def test_from_a_new_plan_to_a_full_cart_without_gluten(phone):
    page, gw = phone
    make_a_plan(page)
    assert gw.carts["nemlig"] == {}  # confirming the plan buys nothing
    dinners = page.evaluate("state.plan.dinners.map((d) => d.date)")
    assert dinners and dinners[0] >= date.today().isoformat()
    lines = page.evaluate("selectedQuote().lines")
    order(page)
    shot(page, "hele-forloebet")

    cart = gw.carts["nemlig"]
    assert len(cart) > 5 and cart == bought(page)
    assert not [pid for pid in cart if pid.startswith("hvede-")]
    assert set(cart) == {ln["product"]["id"] for ln in lines if ln["status"] == "ok"}


def test_a_doubtful_product_is_only_bought_once_they_have_read_the_label(phone):
    page, gw = phone
    gw.doubtful = UNCLEAR
    make_a_plan(page)
    line = page.evaluate("(item) => selectedQuote().lines.find((l) => l.item === item)", gw.line)
    pid, cart = line["product"]["id"], gw.carts["nemlig"]
    assert line["status"] == "tjek"
    order(page)  # they go on without looking at it
    assert len(cart) > 5 and pid not in cart
    page.click("#sheet button[data-action=close-sheet]")

    yes = page.locator(f"[data-action=approve][data-id='{pid}']")
    card = page.locator("#main .check", has=yes)
    expect(card).to_be_visible()
    card.locator("summary").click()
    expect(card).to_contain_text(UNCLEAR)  # what the store writes, before they say yes
    shot(page, "gluten-tjek")
    expect(page.locator("#main h3", has_text="Usikker på gluten")).to_be_visible()

    # A no is remembered, and can be taken back at once.
    card.locator("[data-action=block]").click()
    expect(page.locator("#toast")).to_contain_text("Varen købes ikke")
    expect(yes).to_have_count(0)
    page.click("#toast button")
    expect(yes).to_be_visible()
    assert page.evaluate("state.profile.blocked_products") == []

    yes.click()
    expect(page.locator("#toast")).to_contain_text("Godkendt")
    page.click("#cta [data-action=refill]")  # the app says itself that it is not in the cart yet
    finish(page)
    assert pid in cart and cart == bought(page)
    page.click("#sheet button[data-action=close-sheet]")

    # The store changes the recipe: the yes was for the old one.
    gw.doubtful = WHEAT
    page.evaluate("compare(true)")
    expect(page.locator("#main")).to_contain_text("Ingredienserne er ændret")
    page.click("#cta [data-action=refill]")
    finish(page)
    assert len(cart) > 5 and pid not in cart


def test_after_the_purchase_the_ingredients_stand_under_the_steps(phone):
    page, _ = phone
    make_a_plan(page)
    page.evaluate("markBought(state.plan.id, true, 'nemlig')")
    page.click("[data-tab=uge]")
    expect(page.locator("#main [data-action=skip-day]")).to_have_count(0)
    page.locator("#main [data-action=open-dinner][data-day='0']").first.click()
    head = page.locator("#recipe-body [data-action=cook-step]").first
    expect(head).to_have_attribute("aria-expanded", "false")
    head.click()
    expect(head).to_have_attribute("aria-expanded", "true")
    expect(page.locator("#recipe-body .step-body:visible .qty").first).to_be_visible()
    expect(page.locator("#recipe-body .step-body:visible .pic").first).to_be_visible()
    shot(page, "madlavning")


def order(page):
    page.click("#cta [data-action=order]")
    finish(page)


def finish(page):
    """Past the questions, without a yes to any of them, until the cart is filled."""
    fill = page.locator("#order-sheet [data-action=fill]")
    done = page.locator("#sheet .done-hero")
    expect(fill.or_(done)).to_be_visible()
    if fill.is_visible():
        fill.click()
    expect(done).to_contain_text("nemlig")
