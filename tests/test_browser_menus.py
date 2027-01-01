"""The menus in a real browser on a phone. Run by hand like ``test_browser.py``."""

import pytest

from madplan.api import create_app
from madplan.catalogue import Catalogue, Product
from madplan.config import Settings
from madplan.demo import DemoGateway

from .test_browser import broken_by, browser, fill, on_list, playwright, serving  # noqa: F401
from .test_menus import GOODS

expect = playwright.expect


@pytest.fixture
def page(tmp_path, browser):  # noqa: F811
    goods = Catalogue(tmp_path / "catalogue.sqlite")
    goods.replace("nemlig", GOODS)
    goods.replace("bilkatogo", [
        Product("bilkatogo", "9", "Fanta", "12.00", size="1.5 l", category="Drikkevarer > Sodavand",
                offer_text="Skarp pris", before_price="20.00"),
    ])  # fmt: skip
    settings = Settings(store_mode="demo", data_dir=tmp_path, api_token="t")
    with serving(create_app(settings, DemoGateway(), goods=goods)) as base:
        fill(base)
        context = browser.new_context(
            service_workers="block", viewport={"width": 360, "height": 740}
        )
        context.add_init_script("if (location.port) localStorage.setItem('madplan.kode', 't')")
        page = context.new_page()
        page.set_default_timeout(10_000)
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(f"{base}/#indkob")
        page.click(".card.store[data-store=nemlig] .radio")
        yield page
        assert page.evaluate("document.documentElement.scrollWidth") <= 360
        assert not broken_by(page)
        context.close()


def opened(page, key):
    page.click(f"[data-section=menu-{key}] > summary")
    return page.locator(f"[data-section=menu-{key}]")


def test_tap_adds_tap_again_gives_one_more_and_the_bin_takes_all(page):
    menu = opened(page, "drikkevarer")
    expect(menu.locator(".item")).to_have_count(1)  # the offer
    menu.locator("[data-key=sodavand]").click()
    cola = menu.locator(".item", has_text="Coca-Cola Zero")
    for n in (1, 2, 3):
        cola.locator(".item-tap").click()
        expect(cola.locator(".good-qty b")).to_have_text(str(n))
    assert on_list(page)["Coca-Cola Zero 1,50 l"] == 3
    cola.locator(".item-bin").click()
    expect(cola.locator(".item-bin")).to_have_count(0)
    assert "Coca-Cola Zero 1,50 l" not in on_list(page)


def test_beer_with_gluten_stands_apart_and_stays_marked(page):
    menu = opened(page, "drikkevarer")
    menu.locator("[data-key=ol]").click()
    expect(menu.locator(".item")).to_have_count(1)
    expect(menu.locator(".chip.red")).to_have_count(0)
    menu.locator("[data-key=ol-ipa]").click()
    marked = menu.locator(".item", has_text="med gluten")
    expect(marked).to_have_count(1)
    expect(marked.locator(".heart")).to_have_count(0)
    marked.locator(".item-tap").click()
    row = page.locator("[data-section=daily] .good", has_text="Mosaic IPA")
    expect(row.locator(".chip.red").first).to_have_text("med gluten")
    assert "(med gluten)" in next(n for n in on_list(page) if "Mosaic" in n)


def test_a_heart_stands_first_the_next_time(page):
    menu = opened(page, "drikkevarer")
    menu.locator("[data-key=sodavand]").click()
    menu.locator(".item", has_text="Pepsi Max").locator(".heart").click()
    expect(menu.locator(".heart.on")).to_have_count(1)
    page.reload()
    menu.locator("[data-key=sodavand]").click()
    expect(menu.locator(".item").first).to_contain_text("Pepsi Max")


def test_the_store_above_decides_what_they_all_show(page):
    menu = opened(page, "drikkevarer")
    page.click(".card.store[data-store=bilkatogo] .radio")
    expect(page.locator(".menu-stores")).to_have_count(0)  # the cards choose
    expect(menu.locator(".item")).to_have_count(1)
    expect(menu.locator(".item")).to_contain_text("Fanta")


def test_a_staple_already_on_the_list_is_chosen_and_not_added_twice(page):
    page.evaluate("addGood('rapsolie')")  # as "+" under a dish does
    menu = opened(page, "dagligvarer")
    menu.locator("[data-key=basisvarer]").click()
    oil = menu.locator(".item", has_text="Rapsolie")
    expect(oil.locator(".good-qty b")).to_have_text("1")
    oil.locator(".item-tap").click()
    expect(oil.locator(".good-qty b")).to_have_text("2")
    assert [n for n in on_list(page) if n.lower() == "rapsolie"] == ["rapsolie"]


def test_ready_meals_are_a_menu_of_their_own(page):
    menu = opened(page, "faerdigretter")
    menu.locator("[data-key=ret-middag]").click()
    expect(menu.locator(".item")).to_have_count(1)
    expect(menu.locator(".item")).to_contain_text("Glutenfri lasagne")


def test_a_slow_answer_never_hides_what_was_just_added(page):
    """The list is fetched while they tap: the older answer comes last and must be thrown away."""
    page.evaluate("""async () => {
        const real = window.fetch;
        window.fetch = async (url, options) => {
            const res = await real(url, options);
            const slow = String(url).includes("/groceries?") && (options?.method || "GET") === "GET";
            if (slow) await new Promise((r) => setTimeout(r, 1500));
            return res;
        };
        const old = loadGoods();
        await new Promise((r) => setTimeout(r, 500));
        await addGood("rapsolie");
        await old;
        window.fetch = real;
    }""")
    assert page.evaluate("goodsItems().map((g) => g.name)").count("rapsolie") == 1


def test_a_ready_meal_on_a_day_of_the_plan(page):
    page.click("[data-tab=uge]")
    page.locator(".dayrow:not(.gone)").first.click()
    page.click("[data-action=ready]")
    sheet = page.locator("#sheet")
    expect(sheet.locator(".item")).to_have_count(1)
    expect(sheet.locator(".item")).to_contain_text("Glutenfri lasagne")
    sheet.locator(".item-tap").click()
    expect(page.locator("#toast")).to_contain_text("lasagne")
    row = page.locator(".dayrow:has-text('Glutenfri lasagne'):not(.gone)")
    expect(row).to_have_count(1)
    row.click()
    expect(sheet.locator("[data-action=ready]")).to_contain_text("Anden færdigret")


def test_days_with_ready_meals_are_asked_for_with_the_plan(page):
    page.click("[data-tab=uge]")
    page.click("[data-action=new-plan]:has-text('Lav planen om')")
    page.click("[data-target=np-ready][data-d='1']")
    page.click("[data-action=make-plan]")
    expect(page.locator("#toast")).to_contain_text("Ny madplan klar")
    expect(page.locator(".dayrow:has-text('Glutenfri lasagne'):not(.gone)")).to_have_count(1)


def test_the_store_they_prefer_is_also_one_they_get_prices_from(page):
    page.click("[data-tab=os]")
    page.click("[data-row=stores] > summary")
    expect(page.locator("[name=home_store][value=nemlig]")).to_be_checked()
    page.click(".choices label:has([name=home_store][value=rema1000])")
    expect(page.locator("[data-store-toggle=rema1000]")).to_be_checked()
    expect(page.locator("[name=home_store][value=rema1000]")).to_be_checked()
    page.click("[data-tab=indkob]")
    expect(page.locator(".menu-stores .on")).to_have_text("REMA 1000")  # no prices yet


def test_a_tap_on_the_mark_says_why_and_other_allergens_are_not_called_gluten(page):
    marks = page.evaluate(
        """() => [checkWords([]), checkWords(["mælk"]), checkMark([], "Fordi <b>")]"""
    )
    assert marks[:2] == ["Gluten tjek", "Tjek etiketten"] and "<b>" not in marks[2]
    page.evaluate("""() => document.body.insertAdjacentHTML("afterbegin",   // #main is redrawn
        `<label id="why"><input type="checkbox">Farin ${checkMark([], "Ukendt vare: læs den.")}</label>`)""")
    page.click("#why .chip")
    expect(page.locator("#toast")).to_contain_text("Ukendt vare: læs den.")
    assert not page.is_checked("#why input")


def test_a_shopping_is_only_from_one_store(page):
    """All products, the search and the offers follow the store of the shopping, or move all of it."""
    asked = []
    page.on("request", lambda r: asked.append(r.url))
    picked = lambda: page.evaluate("[shopStore(), state.plan.store]")
    page.click("[data-cart-search]")
    page.click("[data-shelf=page]")
    expect(page.locator("[data-shelf=store].on")).to_have_text("nemlig.com")
    expect(page.locator("[data-shelf=store][data-value='']")).to_have_count(0)
    page.fill("#shelf-q", "fanta")
    page.click("[data-shelf=store][data-value=bilkatogo]")
    page.locator(".shelf-row", has_text="Fanta").locator("[data-shelf=add]").click()
    expect(page.locator(".shelf-row [data-good=more]")).to_have_count(1)
    assert picked() == ["bilkatogo", "bilkatogo"]
    assert not [u for u in asked if "/products?" in u and "store=" not in u]

    page.click("[data-tab=tilbud]")
    page.click("[data-action=offer-store][data-store=alle]")
    page.locator("[data-action=open-offer][data-store=nemlig]").first.click()
    expect(page.locator("#sheet-body")).to_contain_text("flytter hele indkøbet til nemlig.com")
    page.click("[data-good=offer]")
    page.wait_for_function("shopStore() === 'nemlig'")
    assert picked() == ["nemlig", "nemlig"]
    page.locator("[data-good=double-no]").click()  # the plan buys it already
    page.click("[data-tab=indkob]")
    expect(page.locator(".card.store.sel b")).to_have_text("nemlig.com")


def test_the_list_without_a_store_login_is_for_one_store(page):
    page.evaluate("state.me = { ...state.me, main: false }")
    page.click("[data-tab=uge]")
    page.click("[data-tab=indkob]")
    expect(page.locator("[data-leave]")).to_have_count(1)
    expect(page.locator("[data-leave]")).to_have_text("Åbn nemlig.com")
    page.click(".menu-stores [data-store=bilkatogo]")
    expect(page.locator("[data-leave]")).to_have_attribute("data-leave", "bilkatogo")


def test_the_icon_at_a_store_only_opens_its_cart(page):
    """It must not choose the store, nor make the app ask whether they bought."""
    page.context.route(
        "https://www.bilkatogo.dk/**", lambda r: r.fulfill(body="", content_type="text/html")
    )
    before = page.evaluate("shopStore()")
    assert before == "nemlig"
    page.evaluate("state.comparison = null; renderShop()")
    for place in (".menu-stores", ".card.store"):
        if place == ".card.store":
            page.evaluate("compare()")
        link = page.locator(f"{place} [data-cart-link=bilkatogo]")
        link.wait_for()
        expect(page.locator("[data-cart-link=bilkatogo]")).to_have_count(1)
        # Asked in one step until it holds: the page may be drawn again between two looks.
        page.wait_for_function(
            """(sel) => { const r = document.querySelector(sel)?.getBoundingClientRect();
                          return r && r.width >= 44 && r.height >= 44; }""",
            arg=f"{place} [data-cart-link=bilkatogo]",
        )
        assert "BilkaToGo" in link.get_attribute("aria-label")
        with page.context.expect_page() as opened_page:
            link.click()
        assert opened_page.value.url == "https://www.bilkatogo.dk/kurv"
        opened_page.value.close()
        assert page.evaluate("[shopStore(), sentTo()]") == [before, None]


def test_sweets_are_last_and_can_be_hidden(page):
    menus = page.locator("[data-section^=menu-]")
    expect(menus).to_have_count(5)  # the demo household has a baby or a child
    expect(menus.last.locator("summary")).to_have_text("Sødt og salt")
    expect(opened(page, "soedtogsalt").locator(".item")).to_have_count(1)  # the offer
    page.click("[data-tab=os]")
    page.click("[data-row=goods] > summary")
    page.locator("label", has=page.locator("#show-treats")).click()
    expect(page.locator(".toast", has_text="Gemt")).to_be_visible()
    page.click("[data-tab=indkob]")
    expect(menus).to_have_count(4)


def test_the_cart_and_every_menu_have_a_search(page):
    icons = page.locator(".search-btn")
    expect(icons).to_have_count(6)
    baby = "Søg i " + page.locator("[data-section=menu-boern] summary").first.inner_text().strip()
    assert {i.get_attribute("aria-label") for i in icons.all()} == {
        "Søg i kurven", "Søg i Drikkevarer", "Søg i Dagligvarer", baby, "Søg i Færdigretter",
        "Søg i Sødt og salt",
    }  # fmt: skip
    # All sizes in one look: the page is drawn again when prices arrive.
    sizes = icons.evaluate_all(
        "(all) => all.map((e) => e.getBoundingClientRect()).map((r) => [r.width, r.height])"
    )
    assert len(sizes) == 6 and all(w >= 44 and h >= 44 for w, h in sizes)
    page.click("[data-cart-search]")
    page.keyboard.type("glutenfri")
    page.click("[data-shelf=page]")  # everything the store has, with the same word
    expect(page.locator("#shelf-q")).to_have_value("glutenfri")
    expect(page.locator(".shelf-row")).to_have_count(2)


def test_a_menu_searches_only_its_own_goods(page):
    menu = page.locator("[data-section=menu-drikkevarer]")
    icon = page.locator("[data-good=menu-search][data-id=drikkevarer]")
    icon.click()
    field = menu.locator("input[type=search]")
    expect(field).to_be_focused()
    page.keyboard.type("glutenfri", delay=60)
    items = menu.locator(".item")
    expect(items).to_have_count(1)  # not the lasagne
    expect(items).to_contain_text("American Ale")
    expect(field).to_have_value("glutenfri")
    items.locator(".item-tap").click()  # the page is drawn again, and the words stay
    expect(items.locator(".good-qty b")).to_have_text("1")
    expect(field).to_have_value("glutenfri")
    field.focus()
    page.evaluate("renderShop()")  # new prices while they type: the keyboard stays
    expect(field).to_be_focused()
    field.fill("lasagne")
    expect(menu).to_contain_text('Ingen drikkevarer passer til "lasagne"')
    expect(menu.locator(".fields button")).to_have_count(0)  # room for what was found
    field.fill("")
    menu.locator("[data-key=sodavand]").click()
    field.fill("glutenfri")
    expect(menu.locator(".fields:not(.kinds) button")).to_have_count(1)
    menu.locator("[data-good=menu-all]").click()  # it was only not among the sodas
    expect(items).to_have_count(1)
    assert page.evaluate("state.tab") == "indkob"
    icon.click()
    expect(field).to_have_count(0)
    expect(menu).to_contain_text("På tilbud")


def test_baby_and_child_has_a_menu_only_with_one_at_home(page):
    menu = page.locator("[data-section=menu-boern]")
    for ages, name in (
        ([], None),
        (["baby"], "Baby"),
        (["barn"], "Barn"),
        (["baby", "småbarn"], "Baby og barn"),
    ):
        page.evaluate(
            """(ages) => {
            state.profile.members = ["voksen", ...ages].map((a, i) => ({ ...state.profile.members[0], name: `${i}`, age_group: a }));
            redrawGoods();
        }""",
            ages,
        )
        if not name:
            expect(menu).to_have_count(0)
            continue
        expect(menu.locator("summary").first).to_have_text(name)
    opened(page, "boern")
    expect(menu.locator("[data-key=barn-bleer]")).to_be_visible()
    expect(menu.locator("[data-key=barn-yoghurt]")).to_be_visible()
    menu.locator("[data-key=barn-bleer]").click()
    expect(menu.locator("[data-found=boern]")).to_contain_text("Ingen varer her")
