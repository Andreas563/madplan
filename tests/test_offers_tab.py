"""The offers tab: real discounts only, and no allergy claims the store did not make."""

import time
from decimal import Decimal

import httpx
import pytest

from madplan import offers
from madplan import offers_tab as tab
from madplan.api import create_app
from madplan.brands import maker
from madplan.catalogue import Catalogue, Product
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.gluten import classify
from madplan.offers import (
    COLD_CATEGORIES,
    DRINK_CATEGORIES,
    HOME_CATEGORIES,
    PLAN_CATEGORIES,
    OfferCache,
    parse_offers,
)
from madplan.profile import Member, Profile
from madplan.shopping import ShoppingItem


def _offer(name="Vare", price="20", **fields):
    raw = {"id": name, "name": name, "price": price, **fields}
    return parse_offers({fields.pop("store", "nemlig"): [raw]}, Profile())[0][0]


def _percent(**fields):
    offer = _offer(**fields)
    return tab.percent_off(offer, tab.multi_buy(offer))


@pytest.mark.parametrize(
    ("fields", "percent"),
    [
        ({"price": "15", "before_price": "20"}, 25),
        ({"price": "20", "offer_text": "Avisvare"}, None),  # no normal price: no percentage
        ({"price": "20", "before_price": "20"}, None),
        ({"price": "0", "before_price": "20", "offer_text": "Gratis"}, None),
        ({"price": "20", "offer_text": "2 for 30"}, 25),
        ({"price": "20", "offer_text": "Mix 2 stk. 30,-"}, 25),
        ({"price": "5", "offer_text": "Mix 10 for 25,00 (avisen: Grønt)"}, 50),
        ({"price": "18", "before_price": "20", "offer_text": "2 for 30 kr"}, 25),
        ({"price": "15", "before_price": "20", "offer_text": "Tilbud (max 3 stk.)"}, 25),
        ({"price": "15", "offer_text": "2 stk. pr. kunde"}, None),
        ({"price": "20", "before_price": "39.95", "price_over_limit": "31.95"}, 37),
        ({"price": "10", "offer_text": "2 for 30"}, None),  # dearer than one by one
    ],
)
def test_percent(fields, percent):
    assert _percent(**fields) == percent


@pytest.mark.parametrize(
    ("name", "title"),
    [
        ("SØDE KARTOFLER", "Søde kartofler"),
        ("GULE LØG 1 KG", "Gule løg"),
        ("Hakket oksekød 4-7%", "Hakket oksekød 4-7%"),
        (
            "Græsk yoghurt 10% med honning, valnødder og et drys kanel",
            "Græsk yoghurt 10% med honning",
        ),
        ("Flødeost m. hvidløg og urter", "Flødeost m. hvidløg og urter"),
        ("CLEMENTIN LAND SE VARE", "Clementin"),
        ("FLÆSKESTEG 1200-1500G", "Flæskesteg"),
        ("500 g", "500 g"),
        ("", ""),
    ],
)
def test_short_title(name, title):
    assert tab.short_title(name) == title


@pytest.mark.parametrize(
    ("name", "size", "label"),
    [
        ("Håndsæbe uden parfume", None, "Uden parfume"),
        ("Opvasketabs", "40 stk / Parfumefri", "Uden parfume"),
        ("Vaskemiddel uden farve og parfume", None, "Uden parfume"),
        ("Shampoo", "250 ml / Den Blå Krans", "Den Blå Krans"),
        ("Bodywash AllergyCertified", None, "AllergyCertified"),
        ("Toiletpapir Svanemærket", None, None),
        ("Shampoo sensitive", None, None),
        ("Hypoallergen sæbe", None, None),
        ("Håndsæbe med parfume", None, None),
        ("Vaskemiddel uden farvestoffer, med parfume", None, None),
    ],
)
def test_allergy_is_only_what_the_store_says(name, size, label):
    assert tab.allergy_label(_offer(name, size=size)) == label


def test_household_shows_labelled_goods_first_and_skips_the_rest():
    offers = [
        _offer("Toiletpapir", price="10", before_price="40"),
        _offer("Opvasketabs parfumefri"),
        _offer("Stearinlys"),
        _offer("Sæbedispenser"),
        _offer("Kleenex Balsam"),
        _offer("Plejebalsam t. læber", size="0,03 l / Parfumefri / ApoDerma"),
        _offer("Håndsæbe uden parfume", available=False),
    ]
    shown = tab.household(offers)
    assert [(o.name, o.kind) for o in shown] == [
        ("Opvasketabs parfumefri", "Opvask"),
        ("Toiletpapir", "Toiletpapir"),
    ]


@pytest.mark.parametrize(
    ("name", "aisle", "kind"),
    [
        ("Ekstra jomfru olivenolie", "kolonial", "Olie"),
        ("Rapsolie", "kolonial", "Olie"),
        ("Ekstra jomfru olivenolie øko.", "kolonial", "Olie"),
        ("Salt", "kolonial", "Salt"),
        ("Tun i olie", "kolonial", None),
        ("Chips m. salt", "kolonial", None),
        ("Olivenolie m. chili", "kolonial", None),
        ("Olivenolie", "frost", None),
    ],
)
def test_staples_pass_the_gluten_check(name, aisle, kind):
    assert tab.staple_kind(_offer(name, aisle=aisle)) == kind


def test_order_is_plan_then_largest_saving_then_the_rest():
    offers = [
        _offer("Skyr naturel", price="18", before_price="20"),
        _offer("Bananer"),
        _offer("Broccoli", price="9", before_price="10", size="500 g"),
        _offer("Broccoli øko", price="30", before_price="60", size="500 g"),
        _offer("Blåbær", price="10", before_price="20"),
        _offer("Jordbær", price="1", before_price="20", available=False),
    ]
    items = [
        ShoppingItem(name="broccoli", amount=1, unit="stk", line="broccoli 1 stk",
                     used_in=["Wok"], gluten=classify("broccoli"))
    ]  # fmt: skip
    shown = tab.food(offers, items)
    assert [o.name for o in shown] == [
        "Broccoli øko", "Broccoli", "Blåbær", "Skyr naturel", "Bananer", "Jordbær",
    ]  # fmt: skip
    assert [o.best_in_store for o in shown[:2]] == [False, True]
    assert shown[0].dishes == ["Wok"]
    assert shown[2].percent == 50 and shown[2].price == Decimal(10)


async def test_household_goods_wait_for_the_food():
    asked = []

    class Gateway:
        async def call(self, tool, arguments):
            asked.append(arguments["category"])
            return {s: [] for s in arguments["stores"]}

        async def aclose(self): ...

    cache = OfferCache(Gateway())
    cache.warm(Profile())
    cache.warm(Profile())
    await next(iter(cache._warming.values()))
    assert set(asked[: len(PLAN_CATEGORIES)]) == set(PLAN_CATEGORIES)
    rest = HOME_CATEGORIES + DRINK_CATEGORIES + COLD_CATEGORIES
    assert sorted(asked[len(PLAN_CATEGORIES) :]) == sorted(rest)
    await cache.aclose()


async def test_offers_that_come_while_the_answer_is_made_are_still_looked_for(
    tmp_path, monkeypatch
):
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    cache = app.state.open_home("Bearer t").offers
    parse = offers.parse_answers

    def slow(answers, profile, night=None):  # the stores answer while we sort what we had
        until = time.monotonic() + 5
        while (cache._running or cache._warming) and time.monotonic() < until:
            time.sleep(0.01)
        return parse(answers, profile)

    monkeypatch.setattr(offers, "parse_answers", slow)
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app),
        base_url="http://test",
        headers={"Authorization": "Bearer t"},
    )
    async with client:
        first = (await client.get("/offers/tab?wait=false")).json()
        assert first["offers"] == [] and all(s["updating"] for s in first["stores"].values())
        now = (await client.get("/offers/status")).json()
        assert now["marks"] != first["marks"]
        assert (await client.get("/offers/tab?wait=false")).json()["offers"]


@pytest.mark.parametrize(
    ("store", "size", "brand", "short", "made_by"),
    [
        ("nemlig", "44 stk. / All in 1 / Neophos", None, "44 stk.", "Neophos"),
        ("nemlig", "300 g / glutenfri / frost", None, "300 g", None),
        ("nemlig", "1,70-2,10 kg / Sidste anv. 31-12-2026", None, "1,70-2,10 kg", None),
        ("nemlig", "0,25 l / Parfumefri", None, "0,25 l", None),
        ("rema1000", "1.45 KG.", "REMA 1000, DANSKE", "1,45 kg", "REMA 1000"),
        ("rema1000", "0.5 LTR.", "KAROLINES KØKKEN", "0,5 l", "Karolines Køkken"),
        ("rema1000", "0.5 LTR.", None, "0,5 l", None),
        ("rema1000", None, None, None, None),
        ("rema1000", None, "DANMARK KL. 1", None, None),
        ("rema1000", None, "STR. M/L", None, None),
        ("rema1000", None, "FEDTREDUCEREDE, HUMLUM", None, "Humlum"),
        ("rema1000", None, "REMA 1000 M/KRYDDERI", None, "REMA 1000"),
    ],
)
def test_size_and_brand(store, size, brand, short, made_by):
    assert (tab.short_size(size), maker(store, brand, size)) == (short, made_by)


@pytest.mark.parametrize(
    ("name", "size", "brand", "label"),
    [
        ("Showergel", "0,90 l / sensitive skin / Neutral", None, "Mærke: Neutral"),  # nemlig
        ("Håndsæbe", "250 ml", "NEUTRAL", "Mærke: Neutral"),
        ("Showergel", "0,90 l / Parfumefri / Neutral", None, "Uden parfume"),
        ("Neutral shampoo", "250 ml", None, None),  # only the brand counts, not the name
        ("Shampoo pH neutral", "250 ml", "Sanex", None),
    ],
)
def test_neutral_is_suggested_for_its_brand(name, size, brand, label):
    assert tab.allergy_label(_offer(name, size=size, brand=brand)) == label


@pytest.mark.parametrize(
    ("name", "section"),
    [
        ("Thousand island dressing", "extras"),
        ("DIPMIX M. DILD", "extras"),
        ("Mango chutney (stærk)", "extras"),
        ("Hummus m. chili", "extras"),
        ("Glutenfri rundstykker", "breakfast"),
        ("Hindbærmarmelade cremet", "breakfast"),
        ("Pålægschokolade (mørk)", "breakfast"),
        ("Havregryn (finvalsede) øko.", "breakfast"),
        ("Kellogg's Corn Flakes", "breakfast"),
        ("Dijon sennep m. honning", "extras"),
        ("Pasta m. rød pesto", None),
        ("Chips m. barbecue", None),
        ("Müslibar m. kokos", None),
        ("Honningskinke i skiver", None),
        ("Muslinger i vand", None),
        ("Vådfoder i sovs m. okse", None),
    ],
)
def test_extras_and_breakfast_are_known_by_what_they_are(name, section):
    assert tab.table_kind(name) == section
    assert (tab.food([_offer(name)], [])[0].section in tab.ALWAYS) == bool(section)


def test_bread_and_jam_come_from_the_night_without_asking_the_store(tmp_path):
    goods = Catalogue(tmp_path / "c.sqlite")
    deal = {"before_price": "30", "offer_text": "Tilbud", "category": "Brød & kager"}
    goods.replace("nemlig", [
        Product("nemlig", "1", "Glutenfri rundstykker", "20", **deal),
        Product("nemlig", "2", "Rundstykker m. hvede", "20", **deal),  # gluten
        Product("nemlig", "3", "Glutenfri rundstykker fuld pris", "20", category="Brød & kager"),
        Product("nemlig", "4", "Glutenfri croissant", "20", **deal),  # have it already
        Product("nemlig", "5", "Glutenfri toiletpapir", "20", **deal),
    ])  # fmt: skip
    have = _offer("Glutenfri croissant", id="4")
    assert [o.id for o in tab.more_for_table(goods, [have], Profile())] == ["1"]
    assert tab.more_for_table(goods, [], Profile()) == []  # the store's offers are not here yet
    assert tab.more_for_table(None, [have], Profile()) == []


def test_a_disliked_offer_is_not_shown():
    offers = [_offer("Jordskokkesuppe"), _offer("Tomatsuppe")]
    profile = Profile(members=[Member(name="A", dislikes=["jordskok"])])
    assert [o.name for o in tab.food(offers, [], profile)] == ["Tomatsuppe"]
