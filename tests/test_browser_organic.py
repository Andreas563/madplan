"""The cart with and without øko on a phone. By hand like ``test_browser.py``."""

from datetime import date

import httpx

from madplan import basket
from madplan.api import create_app
from madplan.catalogue import Catalogue, Product
from madplan.config import Settings
from madplan.demo import DemoGateway

from .test_browser import browser, playwright, serving, shot  # noqa: F401

expect = playwright.expect


def test_one_tap_changes_the_cart_to_organic_and_back(browser, tmp_path):  # noqa: F811
    goods = Catalogue(tmp_path / "catalogue.sqlite")
    app = create_app(
        Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway(), goods=goods
    )
    with serving(app) as base:
        auth = {"Authorization": "Bearer t"}
        with httpx.Client(base_url=base, headers=auth, timeout=60) as c:
            plan = c.post("/plans", json={"seed": 1, "week_start": date.today().isoformat()})
            pid = plan.json()["id"]
            stores = c.post(f"/plans/{pid}/compare").json()["stores"]
            lines = next(q for q in stores if q["store"] == "nemlig")["lines"]
            names = [basket.item_name(ln["item"]).capitalize() for ln in lines]
            goods.replace("nemlig", [
                Product("nemlig", str(n), f"{name} øko.", "40", size="500 g", category="Kolonial")
                for n, name in enumerate(names[:12], 1)
            ])  # fmt: skip
        context = browser.new_context(
            service_workers="block", viewport={"width": 390, "height": 844}, device_scale_factor=2
        )
        context.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{base}/#indkob")
        page.click("[data-action=pick-store][data-store=nemlig]")
        off, on = page.locator(".organic [data-on='']"), page.locator(".organic [data-on='1']")
        expect(off).to_have_class("on")
        box = page.locator(".organic-box")
        expect(box.locator("summary")).to_contain_text("+")
        box.locator("summary").click()
        expect(box.locator(".line").first).to_contain_text("→")
        off.scroll_into_view_if_needed()
        shot(page, "oeko-pris")
        before = page.locator(".card.store.sel .total").inner_text()
        on.click()
        missing = page.locator("#organic-missing")
        expect(missing).to_contain_text("Ingen øko fundet")
        shot(page, "oeko-mangler")
        missing.locator("[data-good=organic-find]").first.click()
        assert page.locator("#goods-q").input_value().startswith("øko ")
        page.keyboard.press("Escape")
        page.evaluate("closeSheet()")
        expect(on).to_have_class("on")
        assert page.locator(".card.store.sel .total").inner_text() != before
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        assert not errors
        context.close()
