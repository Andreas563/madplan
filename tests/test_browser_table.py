"""Tilbehør and Morgenmad among the offers on a phone. By hand like ``test_browser.py``."""

from datetime import date

import httpx

from madplan.api import create_app
from madplan.catalogue import Catalogue, Product
from madplan.config import Settings
from madplan.demo import DemoGateway

from .test_browser import browser, playwright, serving, shot  # noqa: F401

expect = playwright.expect


def test_extras_and_breakfast_have_their_own_place(browser, tmp_path):  # noqa: F811
    goods = Catalogue(tmp_path / "catalogue.sqlite")
    deal = {"before_price": "30", "offer_text": "Tilbud", "category": "Kolonial"}
    names = ("Thousand island dressing glutenfri", "Mango chutney", "Hindbærmarmelade", "Ketchup")
    goods.replace("nemlig", [
        Product("nemlig", f"t{n}", name, "20", **deal) for n, name in enumerate(names)
    ])  # fmt: skip
    app = create_app(
        Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway(), goods=goods
    )
    with serving(app) as base:
        auth = {"Authorization": "Bearer t"}
        with httpx.Client(base_url=base, headers=auth, timeout=60) as c:
            c.post("/plans", json={"seed": 1, "week_start": date.today().isoformat()})
        context = browser.new_context(
            service_workers="block", viewport={"width": 390, "height": 844}, device_scale_factor=2
        )
        context.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{base}/#tilbud")
        extras = page.locator("h3", has_text="Tilbehør")
        expect(extras).to_be_visible(timeout=30000)
        expect(page.locator("h3:text-is('Tilbehør') + .offers")).to_contain_text("Mango chutney")
        expect(page.locator("h3:text-is('Morgenmad') + .offers")).to_contain_text(
            "Hindbærmarmelade"
        )
        # One step: the page may be drawn again between finding the heading and scrolling to it.
        page.evaluate(
            "[...document.querySelectorAll('h3')].find((h) => h.textContent.includes('Tilbehør'))?.scrollIntoView()"
        )
        shot(page, "tilbehoer")
        assert not errors


def test_three_offers_under_each_heading_until_they_ask(browser, tmp_path):  # noqa: F811
    goods = Catalogue(tmp_path / "catalogue.sqlite")
    deal = {"before_price": "30", "offer_text": "Tilbud", "category": "Kolonial"}
    goods.replace("nemlig", [
        Product("nemlig", f"k{n}", f"Ketchup {n}", "20", **deal) for n in range(5)
    ])  # fmt: skip
    app = create_app(
        Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway(), goods=goods
    )
    with serving(app) as base:
        auth = {"Authorization": "Bearer t"}
        with httpx.Client(base_url=base, headers=auth, timeout=60) as c:
            c.post("/plans", json={"seed": 1, "week_start": date.today().isoformat()})
        phone = {"width": 360, "height": 800}
        context = browser.new_context(service_workers="block", viewport=phone)
        context.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
        page = context.new_page()
        page.goto(f"{base}/#tilbud")
        first = page.locator("#offer-list .offers", has_text="Ketchup").first
        expect(first.locator(".offer")).to_have_count(3, timeout=30000)
        first.get_by_role("button", name="Vis flere").click()
        expect(first.locator(".offer")).to_have_count(5)
