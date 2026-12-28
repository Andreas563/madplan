"""The pop-up for a product they chose, that the app stopped. By hand like ``test_browser.py``."""

from datetime import date

import httpx
import pytest

from madplan import favourites
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.storage import Storage

from .test_browser import browser, playwright, serving, shot  # noqa: F401

expect = playwright.expect
BREAD = {"id": "nemlig-rugbrød-0", "name": "Solsikkerugbrød", "brand": "Bageren", "size": "900 g"}


class Listed(DemoGateway):
    """The store's own name for the bread names the grain."""

    declaration: str | None = "RUGMEL, vand, solsikkekerner, salt."

    def _search_products(self, query, stores=None, **more):
        found = super()._search_products(query, stores, **more)
        if "rugbrød" in query.lower() and isinstance(found.get("nemlig"), list):
            found["nemlig"] = [
                {**BREAD, "price": "20.00", "available": True, "category": "Brød > Rugbrød",
                 "declaration": self.declaration},
                {"id": "free", "name": "Glutenfrit rugbrød", "price": "30.00", "available": True,
                 "category": "Brød > Rugbrød", "size": "500 g", "brand": "Schär"},
            ]  # fmt: skip
        return found


@pytest.fixture
def page(browser, tmp_path, request):  # noqa: F811
    storage, gateway = Storage(tmp_path), Listed()
    gateway.declaration = getattr(request, "param", Listed.declaration)
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), gateway)
    with serving(app) as base:
        auth = {"Authorization": "Bearer t"}
        with httpx.Client(base_url=base, headers=auth, timeout=60) as c:
            plan = c.post("/plans", json={"seed": 1, "week_start": date.today().isoformat()})
            pid = plan.json()["id"]
            profile = storage.load_profile()
            profile.favourite_products = favourites.remember([], "Rugbrød", "nemlig", BREAD)
            storage.save_profile(profile)
            c.post(f"/groceries?plan_id={pid}", json={"name": "Rugbrød", "plan_id": pid})
            assert c.post(f"/plans/{pid}/compare").is_success
        context = browser.new_context(
            service_workers="block", viewport={"width": 390, "height": 844}, device_scale_factor=2
        )
        context.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(f"{base}/#indkob")
        page.click("[data-action=pick-store][data-store=nemlig]")
        yield page
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        assert not page.errors
        context.close()


def test_why_it_was_stopped_and_added_anyway(page):
    page.locator("[data-good=doubt]").first.click()
    sheet = page.locator("#doubt-sheet")
    expect(sheet).to_contain_text("rug")
    expect(sheet).to_contain_text("RUGMEL, vand")
    shot(page, "tvivl")
    page.click("[data-good=doubt-anyway]")
    expect(page.locator("#toast")).to_contain_text("kun denne gang")
    expect(page.locator("#main")).to_contain_text("med gluten")
    assert page.evaluate("state.profile.approved_products.length") == 0


def test_marking_it_gluten_free_asks_again_when_the_list_names_gluten(page):
    page.locator("[data-good=doubt]").first.click()
    page.click("[data-good=doubt-free]")
    expect(page.locator("#doubt-buttons")).to_contain_text("Er I helt sikre")
    shot(page, "tvivl-sikker")
    assert page.evaluate("state.profile.approved_products.length") == 0
    page.click("[data-good=doubt-sure]")
    expect(page.locator("#toast")).to_contain_text("Markeret som glutenfri")
    expect(page.locator("[data-good=doubt]")).to_have_count(0)
    [saved] = page.evaluate("state.profile.approved_products")
    assert saved["despite"] and saved["known_gluten"] == "rug" and saved["list_seen"]


@pytest.mark.parametrize(
    ("page", "asks"),
    [
        (
            None,
            "Butikken viser ingen varedeklaration. Har I læst på pakken, at varen er glutenfri?",
        ),
        ("Vand, solsikkekerner, salt.", "Er I helt sikre på, at varen er glutenfri?"),
    ],
    indirect=["page"],
)
def test_marking_it_gluten_free_always_asks_again(page, asks):
    page.locator("[data-good=doubt]").first.click()
    page.click("[data-good=doubt-free]")
    expect(page.locator("#doubt-buttons")).to_contain_text(asks)
    expect(page.locator("#doubt-buttons")).not_to_contain_text("nævner")
    assert page.evaluate("state.profile.approved_products.length") == 0
    page.click("[data-good=doubt-back]")
    page.click("[data-good=doubt-free]")
    page.click("[data-good=doubt-sure]")
    expect(page.locator("#toast")).to_contain_text("Markeret som glutenfri")
    assert page.evaluate("state.profile.approved_products.length") == 1


def test_every_product_shows_its_declaration(page):
    page.evaluate("goods.open.cart = true; renderShop()")
    lines = page.locator(".line.bought")
    expect(lines.locator("details.decl")).to_have_count(lines.count())
    page.locator("[data-fold]", has=lines).first.locator("> summary").click()
    first = lines.first.locator("details.decl")
    first.locator("summary").click()
    expect(first).to_contain_text("Butikken viser ingen varedeklaration. Se på pakken.")
    shot(page, "varedeklaration")
