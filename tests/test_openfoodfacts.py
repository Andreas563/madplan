"""Open Food Facts may only rule a product out, and is asked once per product."""

import asyncio

import httpx

from madplan import allergy
from madplan.declarations import Declarations, add_to
from madplan.gluten import GlutenStatus
from madplan.profile import Member, Profile


def stores(tags, seen):
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "openfoodfacts" in request.url.host:
            return httpx.Response(200, json={"product": tags})
        if request.url.params.get("include") == "barcodes":
            return httpx.Response(200, json={"data": {"barcodes": ["5701234567890", "x/../1"]}})
        return httpx.Response(200, json={"data": {"declaration": "Vand, krydderiblanding."}})

    return httpx.MockTransport(answer)


def found(tmp_path, tags, seen):
    source = Declarations(tmp_path / "declarations.json", transport=stores(tags, seen))
    product = {"id": "7", "name": "Gryderet"}
    asyncio.run(add_to(source, "rema1000", [product]))
    return product


def test_only_a_barcode_is_sent_and_only_once(tmp_path):
    seen: list[httpx.Request] = []
    tags = {"allergens_tags": ["en:milk"], "ingredients_analysis_tags": ["en:non-vegan"]}
    assert found(tmp_path, tags, seen)["off"] == ["mælk", "vegansk"]
    asked = [r for r in seen if "openfoodfacts" in r.url.host]
    assert [r.url.path for r in asked] == ["/api/v2/product/5701234567890"]
    assert asked[0].headers["user-agent"] == "madplan/1.0"
    seen.clear()
    assert found(tmp_path, tags, seen)["off"] == ["mælk", "vegansk"]
    assert not any("openfoodfacts" in r.url.host for r in seen)


def test_nothing_found_is_remembered_and_approves_nothing(tmp_path):
    seen: list[httpx.Request] = []
    assert "off" not in found(tmp_path, {}, seen)
    seen.clear()
    assert "off" not in found(tmp_path, {}, seen)
    assert not any("openfoodfacts" in r.url.host for r in seen)


def test_it_rules_out_only_for_those_who_avoid_it():
    product = {"id": "7", "name": "Gryderet", "off": ["mælk"]}
    milk = Profile(members=[Member(name="A", allergies=["mælk"])])
    rated = allergy.rate("rema1000", product, milk)
    assert rated.status == GlutenStatus.CONTAINS and "Open Food Facts" in rated.reason
    other = Profile(members=[Member(name="A", celiac=True)])
    assert allergy.rate("rema1000", product, other) == allergy.rate(
        "rema1000", {"id": "7", "name": "Gryderet"}, other
    )
