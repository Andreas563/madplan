"""Every product, fetched at night: reading the stores' answers, searching, the gluten check on
what was read, and the pictures. The answers are cut down from real ones (December 2026)."""

import io
import itertools
import json
import time
from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from madplan import catalogue as cat
from madplan import night, offers, pictures, shelves
from madplan.api import create_app
from madplan.config import Settings
from madplan.declarations import Declaration, Declarations
from madplan.profile import Profile

ALL = Profile(stores=["nemlig", "bilkatogo", "rema1000"])
WHEAT = "HVEDEMEL, vand, salt"
REMA_PICTURE = "https://rema-product-images.digital.rema1000.dk/1/1-medium-a.webp"


def product(pid, name, store="rema1000", price="10.00", **more):
    return cat.Product(store, pid, name, price, **more)


@pytest.fixture
def goods(tmp_path):
    return cat.Catalogue(tmp_path / "catalogue.sqlite")


def names(answer):
    return [p.name for p in answer.products]


# Reading ------------------------------------------------------------------------------------


def rema(**more):
    period = {"starting_at": "2026-12-17T00:00:00+00:00", "ending_at": "2026-12-26T00:00:00+00:00"}
    later = {"starting_at": "2026-12-27T00:00:00+00:00", "ending_at": "2099-12-31T00:00:00+00:00"}
    return {
        "id": 100021, "name": "KIRSEBÆRSAUCE", "underline": "530 GR. / KLASSISK",
        "labels": [{"id": 9001, "name": "Avisvare"}], "images": [{"medium": REMA_PICTURE}],
        "declaration": "kirsebær, sukker, vand",
        "prices": [
            {"price": 20, "is_campaign": True, "max_quantity": 6, "price_over_max_quantity": 31.95, **period},
            {"price": 31.95, "is_campaign": False, **later},
        ], **more,
    }  # fmt: skip


def test_reading_rema():
    p = cat.from_rema(rema(), "Kolonial", "2026-12-24")
    assert (p.price, p.before_price, p.offer_until) == ("20.00", "31.95", "2026-12-26")
    assert (p.size, p.brand, p.image) == ("530 GR.", "KLASSISK", REMA_PICTURE)
    assert p.offer_text == "Avisvare, maks 6 stk. (derefter 31,95 kr)"
    after = cat.from_rema(rema(), "Kolonial", "2026-12-27")
    assert (after.price, after.offer_text, after.before_price) == ("31.95", None, None)
    assert cat.from_rema(rema(prices=[]), "Kolonial") is None


def nemlig(pid="5027568", **more):
    return {
        "id": pid, "title": "Hakket oksekød 4-7%", "description": "1 kg / Danish Crown",
        "price": 10500, "priceOriginal": 11469, "labelMaxQuantity": 3,
        "certificates": [{"text": "Køl"}], "campaignLines": [{"text": "Skarp pris"}],
        "availability": {"type": "Available"}, "tracking": {"item_category2": "Oksekoed"},
        "image": {"source": "https://product-images.nemlig.io/5027568.webp"}, **more,
    }  # fmt: skip


def test_reading_nemlig():
    p = cat.from_nemlig(nemlig(), "Kød")
    assert (p.price, p.before_price, p.available) == ("105.00", "114.69", True)
    assert p.offer_text == "Tilbud, før 114,69 kr (max 3 stk.)"
    mix = cat.from_nemlig(nemlig(campaignLines=[{"text": "Mix 2 stk. 35,-"}]), "Kød")
    assert mix.offer_text.startswith("Mix 2 stk. 35,-")
    dried = cat.from_nemlig(
        nemlig(tracking={"item_category2": "Toerret-frugt-og-noedder"}), "Frugt og grønt"
    )
    assert "grønt" not in dried.category  # else the gluten check takes it for fresh


def bilka(**more):
    def store(price, stock):
        return {"price": price, "inStock": stock, "offerDescription": "Skarp pris"}

    return {
        "objectID": "19753", "name": "Skyr m. vanilje", "brand": "Cheasy", "netcontent": "1 kg",
        "price": 3095, "deepestCategoryPath": "Mejeri & køl > Mejeri > Skyr",
        "images": ["https://digitalassets.sallinggroup.com/image/upload/f_auto,w_690,h_690/x"],
        "storeData": {"1": store(2400, False), "2": store(2400, True), "3": store(9900, True)},
        "infos": [{"code": "ingredients", "items": [{"value": "MÆLK, vand, stivelse"}]}], **more,
    }  # fmt: skip


def test_reading_bilka_takes_the_price_most_stores_ask():
    p = cat.from_bilka(bilka())
    assert (p.price, p.before_price, p.offer_text) == ("24.00", "30.95", "Skarp pris")
    assert p.available and cat.section_of(p.category) == "Mejeri & æg"
    assert cat.from_bilka(bilka(storeData={})) is None


@pytest.mark.parametrize(
    ("aisle", "section"),
    [
        ("Mejeri & køl > Pålæg > Skinke", "Pålæg & ost"),
        ("Frost > Grøntsager", "Frost"),
        ("Køl", "Pålæg & ost"),
        ("Vin og spiritus", "Drikkevarer"),
        ("Kiosk", "Husholdning"),
        (None, "Andet"),
    ],
)
def test_aisles_get_one_name(aisle, section):
    assert cat.section_of(aisle) == section


# Keeping ------------------------------------------------------------------------------------


def test_an_answer_that_lost_most_products_is_refused(goods):
    goods.replace("rema1000", [product(str(n), f"Vare {n}") for n in range(10)])
    with pytest.raises(ValueError):
        goods.replace("rema1000", [product("1", "Vare 1")])
    with pytest.raises(ValueError):
        goods.replace("nemlig", [])
    assert len(goods.find(["rema1000"])) == 10 and "nemlig" not in goods.fetched()


def test_an_empty_list_does_not_clear_a_product_that_named_gluten(goods):
    goods.replace("rema1000", [product("1", "Sauce")])
    goods.put_lists("rema1000", {"1": (WHEAT, False)})
    goods.put_lists("rema1000", {"1": ("", False)})
    assert goods.lists("rema1000", ["1"])["1"].text == WHEAT
    goods.put_lists("rema1000", {"1": ("Tomat, vand, salt, sukker", False)})
    assert "Tomat" in goods.lists("rema1000", ["1"])["1"].text


def age_lists(goods, seconds):
    with goods._open() as db:
        db.execute("UPDATE lists SET read = read - ?", (seconds,))


def test_an_old_list_counts_only_against_the_product(goods):
    goods.replace("rema1000", [product("1", "Sauce brun"), product("2", "Sauce rød")])
    goods.put_lists(
        "rema1000", {"1": (WHEAT, False), "2": ("Tomat, vand, salt, sukker", False)}
    )  # fmt: skip
    found = shelves.browse(goods, ALL, "sauce")
    assert names(found) == ["Sauce rød"] and found.products[0].gluten.status == "safe"
    assert found.hidden == 1 and found.products[0].checked
    age_lists(goods, cat.FRESH + 60)
    found = shelves.browse(goods, ALL, "sauce")
    assert found.hidden == 1  # still
    assert found.products[0].gluten.status == "uncertain" and not found.products[0].checked


def test_prices_too_old_are_not_shown(goods):
    goods.replace("rema1000", [product("1", "Smør")])
    with goods._open() as db:
        db.execute("UPDATE stores SET fetched = fetched - ?", (cat.SHOWN,))
    assert goods.find(["rema1000"]) == []


def test_an_offer_that_ended_shows_the_normal_price(goods):
    goods.replace("rema1000", [product(
        "1", "Smør", before_price="20.00", offer_text="Avisvare", offer_until="2020-01-01",
    )])  # fmt: skip
    [p] = goods.find(["rema1000"])
    assert (p["price"], p["offer_text"], p["before_price"]) == ("20.00", None, None)
    assert goods.find(["rema1000"], offers=True) == []


def test_a_price_for_buying_more_is_not_an_offer(goods):
    """Most of nemlig has one: as offers they filled the filter, and every night's reading."""
    goods.replace("nemlig", [
        product("1", "Smør", "nemlig", offer_text="2 stk. 57,-"),
        product("2", "Ost", "nemlig", before_price="20.00", offer_text="Tilbud, før 20 kr"),
        product("3", "Mælk", "nemlig"),
        product("4", "Fløde", "nemlig", before_price="20.00", offer_text="2 stk. 15,-"),
    ])  # fmt: skip
    goods.replace("rema1000", [product("5", "Skyr", offer_text="2 stk. 30,-")])
    both = ["nemlig", "rema1000"]
    assert {p["id"] for p in goods.find(both, offers=True)} == {"2", "4", "5"}
    assert [p["id"] for p in goods.find(both, bulk=True)] == ["1"]
    assert names(shelves.browse(goods, ALL, bulk=True)) == ["Smør"]

    goods.put_lists("nemlig", {i: ("Mælk", False) for i in "124"})
    with goods._open() as db:
        db.execute("UPDATE lists SET read = CASE id WHEN '1' THEN 200 ELSE 300 END")
    order = [p["id"] for p in goods.to_read("nemlig", ["4"], time.time())]
    assert order == ["4", "2", "3", "1"]  # what they buy, the offer, the unread, the oldest


# Searching ----------------------------------------------------------------------------------


def test_searching(goods):
    goods.replace("rema1000", [
        product("1", "KARTOFFELMEL", category="Kolonial"),
        product("2", "KARTOFLER", category="Frugt & grønt", image=REMA_PICTURE),
        product("3", "Wienerpølser", category="Køl", labels=("Køl",)),
        product("4", "Specialøl glutenfri", category="Drikkevarer"),
        product("5", "Rugbrød", category="Brød"),
    ])  # fmt: skip
    goods.replace("nemlig", [product("9", "Kartofler", "nemlig", category="Frugt og grønt")])
    assert names(shelves.browse(goods, ALL, "kartoffel"))[-1] == "KARTOFFELMEL"
    assert {p.store for p in shelves.browse(goods, ALL, "Kartofler").products} == {
        "rema1000", "nemlig",
    }  # fmt: skip
    assert names(shelves.browse(goods, ALL, "kartofler", "nemlig")) == ["Kartofler"]
    assert names(shelves.browse(goods, ALL, "øl")) == ["Specialøl glutenfri"]
    bread = shelves.browse(goods, ALL, "rugbrød")
    assert not bread.products and bread.hidden == 1
    assert names(shelves.browse(goods, ALL, section="Frugt & grønt")) == ["KARTOFLER", "Kartofler"]
    assert not shelves.browse(goods, ALL, "%' OR 1=1 --").products
    blocked = ALL.model_copy(update={"blocked_products": ["nemlig:9"], "stores": ["nemlig"]})
    assert not shelves.browse(goods, blocked, "kartofler").products


def test_every_page_is_new(goods):
    goods.replace("rema1000", [product(str(n), f"Banan {n:03}") for n in range(95)])
    seen, offset = [], 0
    while True:
        page = shelves.browse(goods, ALL, section="Andet", offset=offset)
        seen += names(page)
        if not page.more:
            break
        offset = page.next
    assert len(seen) == len(set(seen)) == 95


# The gluten check elsewhere uses the night's lists ------------------------------------------


async def test_a_list_from_the_night_needs_no_store(tmp_path, goods):
    asked = []

    def web(request):
        asked.append(request)
        return httpx.Response(200, json={"data": {"declaration": "Vand, salt, sukker"}})

    source = Declarations(tmp_path / "d.json", transport=httpx.MockTransport(web), night=goods)
    goods.put_lists("rema1000", {"1": (WHEAT, False)})
    assert await source.fetch("rema1000", ["1"]) == {"1": Declaration(WHEAT, False)}
    assert not asked
    age_lists(goods, cat.FRESH + 60)
    again = Declarations(tmp_path / "d.json", transport=httpx.MockTransport(web), night=goods)
    assert "salt" in (await again.fetch("rema1000", ["1"]))["1"].text and asked
    assert goods.lists("rema1000", ["1"])["1"].read > time.time() - 60  # kept for the others


def test_offers_are_rated_by_the_nights_lists(goods):
    goods.put_lists("rema1000", {"1": (WHEAT, False)})
    raw = {"rema1000": [{"id": "1", "name": "Tomatsauce", "price": "10"}]}
    assert offers.parse_offers(raw, ALL)[0][0].gluten.status != "contains"
    assert offers.parse_offers(raw, ALL, goods)[0][0].gluten.status == "contains"
    assert "declaration" not in raw["rema1000"][0]


# The night ----------------------------------------------------------------------------------


class Stores:
    """Plays the three stores."""

    def __init__(self, broken=()):
        self.asked, self.broken, self.read = [], broken, []

    def __call__(self, request):
        self.asked.append(request)
        host, path = request.url.host, request.url.path
        if any(b in host for b in self.broken):
            return httpx.Response(429)
        if path.endswith("/departments"):
            return httpx.Response(200, json={"data": [{"id": 80, "name": "Kolonial"}]})
        if "rema" in host:
            page = int(request.url.params["page"])
            hit = rema(id=page, name=f"Sauce {page}")
            period = {"starting_at": "2020-01-01", "ending_at": "2099-12-31"}
            hit["prices"] = [{"price": 12, **period}]
            return httpx.Response(
                200, json={"data": [hit], "meta": {"pagination": {"last_page": 2}}}
            )
        if path == "/webapi/Token":
            return httpx.Response(200, json={"access_token": "t"})
        if "categories" in path:
            koed = request.url.params["categoryPath"] == "koed"
            items = [{"type": "product", "product": nemlig(str(n))} for n in range(1, 4)]
            return httpx.Response(200, json={
                "requestedCategory": {"items": [{"type": "adCard"}, *items] if koed else []}
            })  # fmt: skip
        if "productDetails" in path:
            self.read.append(path.rsplit("/", 1)[-1])
            return httpx.Response(200, json={
                "product": {"detailGeneral": "", "detailDeclaration": [{"content": WHEAT}]}
            })  # fmt: skip
        hits = (
            [bilka()] if "Kolonial" in json.loads(request.content)["requests"][0]["params"] else []
        )
        return httpx.Response(200, json={"results": [{"hits": hits, "nbPages": 1}]})


def fetcher(goods, stores, first=dict):
    return night.NightFetch(
        goods, None, first, httpx.MockTransport(stores), pauses=(0.0, 0.0)
    )  # fmt: skip


async def test_the_night_fetches_all_three_stores_and_reads_what_they_buy_first(goods):
    stores = Stores()
    await fetcher(goods, stores, lambda: {"nemlig": ["3"]}).all()
    assert set(goods.fetched()) == {"nemlig", "rema1000", "bilkatogo"}
    assert len(goods.find(["rema1000"])) == 2 and len(goods.find(["nemlig"])) == 3
    assert "kirsebær" in goods.lists("rema1000", ["1"])["1"].text
    assert stores.read[0] == "3" and sorted(stores.read) == ["1", "2", "3"]
    assert goods.lists("nemlig", ["1"])["1"].text == WHEAT
    assert not any("cookie" in r.headers for r in stores.asked)
    stores.read.clear()
    await fetcher(goods, stores).lists()
    assert stores.read == []  # read a moment ago


async def test_a_store_that_says_stop_keeps_what_we_had(goods):
    await fetcher(goods, Stores()).all()
    before = goods.fetched()
    age_lists(goods, night.REREAD + 60)
    stores = Stores(broken=("nemlig",))
    await fetcher(goods, stores).all()
    assert goods.fetched()["nemlig"] == before["nemlig"] and len(goods.find(["nemlig"])) == 3
    assert sum("nemlig" in r.url.host for r in stores.asked) <= 2  # it did not go on asking


def states(goods):
    return {s.store: s.state for s in night.report(goods)}


async def test_the_administrator_can_see_how_the_night_went(goods, caplog):
    assert set(states(goods).values()) == {"warn"}  # nothing fetched yet
    caplog.set_level("INFO", "madplan.night")
    await fetcher(goods, Stores()).all()
    assert set(states(goods).values()) == {"ok"}
    assert "nemlig: 3 products" in caplog.text
    assert "nemlig: 3 ingredient lists, finished" in caplog.text
    [nemlig] = [s for s in night.report(goods) if s.store == "nemlig"]
    assert (nemlig.products, nemlig.missing) == (3, 0) and nemlig.lists_at

    # The next night nemlig says stop: seen at once, and when it last went well is still there.
    age_lists(goods, night.REREAD + 60)
    await fetcher(goods, Stores(broken=("nemlig",))).all()
    after = {s.store: s for s in night.report(goods)}
    assert after["nemlig"].state == "warn" and after["rema1000"].state == "ok"
    assert not after["nemlig"].products_ok and not after["nemlig"].lists_ok
    assert after["nemlig"].products_at == nemlig.products_at
    assert after["nemlig"].lists_at == nemlig.lists_at
    age_lists(goods, cat.FRESH)
    assert {s.store: s.missing for s in night.report(goods)}["nemlig"] == 3


async def test_a_night_cut_short_or_long_ago_is_not_in_order(goods):
    await fetcher(goods, Stores()).all()
    goods.started("nemlig", "lists")
    assert states(goods)["nemlig"] == "running"
    goods.interrupted()  # the server was started again
    assert states(goods)["nemlig"] == "warn"
    await fetcher(goods, Stores()).all()
    assert states(goods)["nemlig"] == "ok"
    age_lists(goods, night.REREAD + 60)
    assert await fetcher(goods, Stores()).lists(until=0) == 0  # out of time
    assert states(goods)["nemlig"] == "warn"
    with goods._open() as db:
        db.execute("UPDATE stores SET fetched = fetched - ?", (night.LATE,))
    assert set(states(goods).values()) == {"warn"}


async def test_a_few_left_when_the_time_is_out_is_no_alarm(goods, monkeypatch):
    goods.replace("nemlig", [product(str(n), f"Sauce {n}", "nemlig") for n in range(100)])
    for seconds, ok in ((98, True), (90, False)):  # one list is read each second
        clock = SimpleNamespace(monotonic=itertools.count().__next__, time=time.time)
        monkeypatch.setattr(night, "time", clock)
        assert await fetcher(goods, Stores()).lists(until=seconds) == seconds
        assert goods.nights()["nemlig", "lists"].ok is ok
        age_lists(goods, night.REREAD + 60)


def test_the_night_starts_after_midnight_in_denmark():
    from datetime import UTC, datetime

    start = night.next_night(datetime(2026, 12, 24, 12, tzinfo=UTC)).astimezone(offers.DENMARK)
    assert start.date() == date(2026, 12, 25) and start.time() == night.START


# Pictures -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "link",
    [
        "http://rema-product-images.digital.rema1000.dk/1.webp",
        "https://rema-product-images.digital.rema1000.dk.evil.dk/1.webp",
        "https://evil.dk/rema-product-images.digital.rema1000.dk/1.webp",
        "https://x@rema-product-images.digital.rema1000.dk/1.webp",
        "https://rema-product-images.digital.rema1000.dk:8443/1.webp",
        "https://product-images.nemlig.io/1.webp",  # another store's
        "https://127.0.0.1/1.webp",
        "https://[::1/1.webp",
        "file:///etc/passwd",
    ],
)
def test_only_the_stores_own_picture_servers_are_asked(link):
    assert pictures.small_link("rema1000", link) is None


def drawn(size=(900, 600), kind="PNG", mode="RGBA"):
    out = io.BytesIO()
    Image.new(mode, size, (200, 30, 30, 255) if mode == "RGBA" else 1).save(out, kind)
    return out.getvalue()


def test_a_picture_is_made_small_and_anything_else_is_refused():
    small = pictures.make_small(drawn())
    with Image.open(io.BytesIO(small)) as im:
        assert im.format == "WEBP" and im.size == (240, 160)
    for bad in (b"<svg onload=alert(1)>", b"", drawn(kind="GIF", mode="P")):
        with pytest.raises(Exception):  # noqa: B017 - Pillow has many of its own
            pictures.make_small(bad)


@pytest.fixture
def shop(tmp_path, goods):
    """The app with a few products, and a picture server that counts."""
    goods.replace("rema1000", [
        product("1", "Kartofler", category="Frugt & grønt", image=REMA_PICTURE),
        product("2", "Gulerødder", category="Frugt & grønt", image="https://evil.dk/x.webp"),
        product("3", "Smør", category="Mejeri", image=REMA_PICTURE + "x"),
        product("4", "Toast", category="Brød"),
    ])  # fmt: skip
    goods.put_lists("rema1000", {"1": ("Kartofler, vand, salt", False)})
    asked = []

    def web(request):
        asked.append(str(request.url))
        if request.url.path.endswith("x"):
            return httpx.Response(302, headers={"location": "http://169.254.169.254/"})
        return httpx.Response(200, content=drawn())

    app = create_app(
        Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), goods=goods,
        picture_transport=httpx.MockTransport(web),
    )  # fmt: skip
    client = TestClient(app, headers={"Authorization": "Bearer t"})
    profile = client.get("/profile").json()
    assert client.put("/profile", json={**profile, "stores": ["rema1000"]}).is_success
    return client, asked, TestClient(app)


def test_the_page_needs_a_login_and_the_picture_a_signature(shop):
    client, asked, stranger = shop
    for path in ("/products?q=smør", "/products/rema1000/1", "/product-pictures?keys=rema1000:1"):
        assert stranger.get(path).status_code == 401
    [p] = client.get("/products?q=kartofler").json()["products"]
    assert p["gluten"]["status"] == "safe" and "evil" not in str(p)
    got = stranger.get(p["picture"])  # a browser sends no login for a picture
    assert got.status_code == 200 and got.headers["content-type"] == "image/webp"
    stranger.get(p["picture"])
    assert asked == [REMA_PICTURE]  # once
    wrong = p["picture"].replace(p["picture"].split("/")[-1], "0" * 32 + ".webp")
    assert stranger.get(wrong).status_code == 404
    assert stranger.get(p["picture"].replace("/1/", "/3/")).status_code == 404


def test_a_picture_from_elsewhere_or_with_a_redirect_is_not_fetched(shop):
    client, asked, _ = shop
    found = client.get("/product-pictures?keys=rema1000:2,rema1000:3,x:1,../:1").json()
    assert list(found) == ["rema1000:3"]
    assert client.get(found["rema1000:3"]).status_code == 404
    assert len(asked) == 1 and client.get(found["rema1000:3"]).status_code == 404
    assert len(asked) == 1  # left alone for a while


def test_one_product_and_its_ingredient_list(shop):
    client, _, _ = shop
    p = client.get("/products/rema1000/1").json()
    assert p["declaration"] == "Kartofler, vand, salt" and p["checked"]
    assert client.get("/products/rema1000/99").status_code == 404
    assert client.get("/products/rema1000/..%2F1").status_code in (404, 422)
    assert client.get("/products/nemlig/1").status_code == 422  # not one of their stores


def test_a_product_with_gluten_in_the_nights_list_cannot_be_added(shop, goods):
    client, _, _ = shop
    goods.put_lists("rema1000", {"3": (WHEAT, False)})
    asked = {"name": "Smør", "product": {"store": "rema1000", "id": "3", "name": "Smør"}}
    assert client.post("/groceries", json=asked).status_code == 422


def test_unused_pictures_are_removed(tmp_path, goods):
    kept = pictures.Pictures(tmp_path / "p", goods)
    for n in range(4):
        (tmp_path / "p" / f"{n}.webp").write_bytes(b"x" * 100)
    import os

    os.utime(tmp_path / "p" / "0.webp", (1, 1))
    assert kept.tidy() == 100
    assert kept.tidy(room=250) == 100
    assert len(list((tmp_path / "p").glob("*.webp"))) == 2 and (tmp_path / "p" / "key").exists()


def test_any_product_has_its_ingredient_list_or_none(shop):
    client, _, stranger = shop
    assert stranger.get("/products/rema1000/1/declaration").status_code == 401
    for pid, text in (("1", "Kartofler, vand, salt"), ("999", None), ("demo-x", None)):
        assert client.get(f"/products/rema1000/{pid}/declaration").json() == {"declaration": text}
    assert client.get("/products/nemlig/1/declaration").status_code == 422


def test_a_compound_no_product_has_is_searched_as_two_words(goods):
    goods.replace("nemlig", [
        product("1", "Kyllingebryst i skiver", "nemlig", category="Pålæg"),
        product("2", "Kyllingelår", "nemlig", category="Kød"),
        product("3", "Ost i skiver", "nemlig", category="Mejeri"),
        product("4", "Pasta med skruer", "nemlig", category="Kolonial"),
    ])  # fmt: skip
    goods.replace("rema1000", [product("5", "KYLLINGEFILET SKIVER", category="Køl")])
    nemlig = ALL.model_copy(update={"stores": ["nemlig"]})
    for word, found in (("kyllingepålæg", ["Kyllingebryst i skiver"]),
                        ("Osteskiver", ["Ost i skiver"]), ("kyllinge pålæg", ["Kyllingebryst i skiver"]),
                        ("enhjørningekød", [])):  # fmt: skip
        assert names(shelves.browse(goods, nemlig, word)) == found, word
    assert names(shelves.browse(goods, ALL, "kyllingepålæg", "rema1000")) == [
        "KYLLINGEFILET SKIVER"
    ]


async def test_a_dropped_connection_is_tried_again(goods):
    calls = []

    def web(request):
        calls.append(request)
        if len(calls) < night.TRIES:
            raise httpx.ReadError("dropped", request=request)
        return httpx.Response(200, json={"ok": True})

    fetch = fetcher(goods, web)
    got = await fetch._json(fetch._direct, "GET", "https://www.nemlig.com/x")
    assert got == {"ok": True} and len(calls) == night.TRIES
