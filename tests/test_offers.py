"""Matching and paging, with names from real nemlig offers (December 2026)."""

import asyncio

from madplan.gluten import classify
from madplan.matching import same_food
from madplan.offers import (
    PAGE,
    PLAN_CATEGORIES,
    OfferCache,
    fetch_plan_offers,
    offers_for,
    parse_offers,
    price_per_unit,
)
from madplan.profile import Profile
from madplan.recipes import Ingredient


def _offers(*products):
    raw = [
        {"id": str(n), "name": name, "size": size, "price": price}
        for n, (name, size, price) in enumerate(products)
    ]
    return parse_offers({"nemlig": raw}, Profile())[0]


def _names(shop_name, offers):
    ing = Ingredient(name=shop_name, amount=1, unit="stk", group="grønt")
    return [o.name for o in offers_for(ing, offers)]


def test_only_the_same_food_matches():
    offers = _offers(
        ("Hakket grisekød 8-12%", "1 kg", "37.52"),
        ("Hakket oksekød 4-7%", "1 kg", "105.00"),
        ("Flødeost m. hvidløg og urter", "125 g", "17.21"),
        ("Butter Chicken m. jasmin ris", "350 g / frost", "35.75"),
        ("Hakkede tomater", "400 g", "16.25"),
        ("Ekstra jomfru olivenolie", "0,50 l", "42.40"),
        ("Kyllingebrystfilet", "1,0 kg / Rose", "82.57"),
    )
    for absent in ("ris", "løg", "jasmin ris", "tomater", "oliven sorte"):
        assert _names(absent, offers) == [], absent
    assert _names("hakket oksekød 8-12%", offers) == ["Hakket oksekød 4-7%"]
    assert _names("hakkede tomater", offers) == ["Hakkede tomater"]
    assert _names("kyllingebryst", offers) == ["Kyllingebrystfilet"]


def test_best_offer_is_by_price_per_kilo():
    offers = _offers(("Kyllingebryst", "2 stk. / 230 g", "52.46"), ("Broccoli", "500 g", "10.00"))
    assert price_per_unit(offers[1]) < price_per_unit(offers[0])


async def test_every_page_of_offers_is_read():
    class Paged:
        async def call(self, tool, arguments):
            start = arguments.get("offset", 0)
            ids = range(start, min(start + arguments["limit"], PAGE + 5))
            return {"nemlig": [{"id": str(i), "name": "Broccoli", "price": "1"} for i in ids]}

        async def aclose(self): ...

    offers, errors = await fetch_plan_offers(Paged(), Profile(stores=["nemlig"]), ["frost"])
    assert len(offers) == PAGE + 5 and errors == []


def test_sweet_potatoes_are_not_potatoes():
    assert not same_food("kartofler", "SØDE KARTOFLER")
    assert same_food("søde kartofler", "SØDE KARTOFLER")
    assert same_food("kokosmælk", "Kokosmælk usødet")


def test_bilkatogo_names():
    assert not same_food("feta", "Kalamata oliventapanade m. feta")
    assert same_food("feta", "Græsk Feta 23% fedt øko")
    assert same_food("laksefilet", "Laksestykker")
    assert not same_food("laksefilet", "Røget laksestykke")
    for name in ("Letmælk 1,5% fedt", "Hakket grisekød 8-12% fedt"):
        assert classify(name).status == "safe", name
    assert classify("Pølse 20% fedt").status == "uncertain"


class _CountingGateway:
    """One offer per store; counts the calls and can fail."""

    def __init__(self):
        self.calls = 0
        self.fail = False
        self.down = set()
        self.asked = []
        self.answer = asyncio.Event()
        self.answer.set()

    async def call(self, tool, arguments):
        self.calls += 1
        self.asked.append(arguments["stores"])
        await asyncio.sleep(0)
        await self.answer.wait()
        if self.fail:
            return {s: {"error": "nede"} for s in arguments["stores"]}
        return {
            s: [{"id": "1", "name": "Hakkede tomater", "size": "400 g", "price": "9"}]
            if s not in self.down
            else {"error": "nede"}
            for s in arguments["stores"]
        }


async def test_offers_are_kept_and_shared():
    gw = _CountingGateway()
    cache, profile = OfferCache(gw), Profile()
    first, second = await asyncio.gather(cache.get(profile), cache.get(profile))
    once = gw.calls
    assert first == second and len(first[0]) == len(profile.stores)
    assert once == len(PLAN_CATEGORIES)  # two phones at once: one fetch
    await cache.get(profile)
    assert gw.calls == once
    # Blocking a product counts at once, without asking the stores again.
    blocked = profile.model_copy(update={"blocked_products": [f"{profile.stores[0]}:1"]})
    assert len((await cache.get(blocked))[0]) == len(profile.stores) - 1
    assert gw.calls == once
    await cache.get(profile, refresh=True)
    assert gw.calls == 2 * once
    cache.clear()
    await cache.get(profile)
    assert gw.calls == 3 * once


async def test_a_store_is_asked_once_for_all_households():
    gw = _CountingGateway()
    cache = OfferCache(gw)
    both = Profile(stores=["nemlig", "rema1000"], home_store="nemlig")
    one = Profile(stores=["rema1000"], home_store="rema1000")
    products = (await asyncio.gather(cache.get(both), cache.get(one), cache.get(both)))[1][0]
    assert {p.store for p in products} == {"rema1000"}
    assert gw.calls == len(PLAN_CATEGORIES)
    more = Profile(stores=["nemlig", "rema1000", "bilkatogo"], home_store="nemlig")
    assert {p.store for p in (await cache.get(more))[0]} == {"nemlig", "rema1000", "bilkatogo"}
    assert gw.asked[len(PLAN_CATEGORIES) :] == [["bilkatogo"]] * len(PLAN_CATEGORIES)


async def test_a_store_that_fails_does_not_cost_the_others_theirs():
    gw = _CountingGateway()
    cache = OfferCache(gw)
    both = Profile(stores=["nemlig", "rema1000"], home_store="nemlig")
    gw.down = {"rema1000"}
    products, errors = await cache.get(both)
    assert {p.store for p in products} == {"nemlig"} and errors == ["nede"]
    gw.down = set()
    products, errors = await cache.get(both)
    assert {p.store for p in products} == {"nemlig", "rema1000"} and not errors
    assert gw.asked[len(PLAN_CATEGORIES) :] == [["rema1000"]] * len(PLAN_CATEGORIES)


async def test_offer_errors_are_not_kept():
    gw = _CountingGateway()
    cache, profile = OfferCache(gw), Profile()
    gw.fail = True
    assert (await cache.get(profile)) == ([], ["nede"])
    gw.fail = False
    products, errors = await cache.get(profile)
    assert products and not errors


async def test_old_offers_are_given_while_new_ones_are_fetched():
    gw = _CountingGateway()
    cache, profile = OfferCache(gw), Profile()
    await cache.get(profile)
    once = gw.calls
    cache.FRESH = 0
    gw.answer.clear()  # the stores are slow
    async with asyncio.timeout(5):
        assert (await cache.get(profile))[0]  # answered from what we had
    gw.answer.set()
    await asyncio.gather(*cache._running.values())
    assert gw.calls == 2 * once
    cache.USABLE = 0
    await cache.get(profile)
    assert gw.calls == 3 * once
    await cache.aclose()


def test_what_a_food_lies_in_or_is_flavoured_with_is_not_the_food():
    """Real offers from BilkaToGo that were shown as needed for tacos and chili sin carne."""
    assert not same_food("tomater", "Makrelfilet i tomat")
    assert not same_food("chili", "Chiliost 34% fedt")
    assert same_food("tomater", "Tomater i bakke")
    assert same_food("sorte bønner", "Sorte bønner i vand")
    assert same_food("feta", "Fetaost 45+")
    assert same_food("tun i vand", "Tun i vand")
