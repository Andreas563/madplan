"""Matching and paging, with names from real nemlig offers (December 2026)."""

from madplan.gluten import classify
from madplan.matching import same_food
from madplan.offers import PAGE, fetch_plan_offers, offers_for, parse_offers, price_per_unit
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
