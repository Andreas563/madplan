import asyncio
from decimal import Decimal

import pytest

from madplan import basket
from madplan.declarations import Declaration
from madplan.demo import DemoGateway
from madplan.gluten import classify
from madplan.profile import ApprovedProduct, PlanRules, Profile
from madplan.shopping import ShoppingItem, ShoppingList


def raw_quote(lines, missing=(), fees=None, store="nemlig"):
    return {
        "stores": {
            store: {
                "lines": lines,
                "missing": list(missing),
                "fees": fees or {"levering": "35.00"},
                "minimum_order": None,
                "notes": [],
            }
        }
    }


def line(item, *candidates, sure=True):
    return {"item": item, "sure": sure, "candidates": list(candidates)}


def cand(pid, name, total, qty=1, size=None, offer=None, category=None):
    return {
        "id": pid,
        "name": name,
        "line_total": total,
        "price": str(Decimal(total) / qty),
        "quantity": qty,
        "size": size,
        "offer_text": offer,
        "category": category,
    }


def test_picks_gluten_free_candidate_over_suggestion():
    raw = raw_quote(
        [
            line(
                "pasta 500 g",
                cand("1", "Spaghetti", "10.00"),
                cand("2", "Glutenfri pasta", "25.00"),
            )
        ]
    )
    c = basket.analyse(raw, Profile())
    ln = c.stores[0].lines[0]
    assert ln.status == "ok" and ln.product.id == "2"


def test_only_gluten_is_flagged():
    raw = raw_quote([line("brød", cand("1", "Hvedebrød", "10.00"))])
    ln = basket.analyse(raw, Profile()).stores[0].lines[0]
    assert ln.status == "ikke_glutenfri" and ln.product is None


def test_uncertain_needs_check_until_approved():
    raw = raw_quote([line("leverpostej 200 g", cand("9", "Leverpostej", "12.00"))])
    assert basket.analyse(raw, Profile()).stores[0].lines[0].status == "tjek"
    profile = Profile(
        approved_products=[ApprovedProduct(store="nemlig", product_id="9", name="Leverpostej")]
    )
    assert basket.analyse(raw, profile).stores[0].lines[0].status == "ok"


def test_blocked_product_is_skipped():
    raw = raw_quote([line("kartofler 1000 g", cand("5", "Kartofler", "15.00"))])
    profile = Profile(blocked_products=["nemlig:5"])
    assert basket.analyse(raw, profile).stores[0].lines[0].status == "mangler"


def test_missing_is_out_of_stock():
    raw = raw_quote([], missing=["tamari 60 ml"])
    q = basket.analyse(raw, Profile()).stores[0]
    assert q.missing == ["tamari 60 ml"]


def test_pack_tolerance_drops_last_pack():
    raw = raw_quote([line("kartofler 2050 g", cand("5", "Kartofler", "30.00", qty=3, size="1 kg"))])
    ln = basket.analyse(raw, Profile()).stores[0].lines[0]
    assert ln.product.quantity == 2
    assert ln.product.line_total == Decimal("20.00")


def test_recommends_cheapest_complete_store_and_budget():
    raw = {
        "stores": {
            "nemlig": raw_quote([line("æg 10 stk", cand("a", "Æg 10 stk", "30.00"))])["stores"][
                "nemlig"
            ],
            "bilkatogo": raw_quote(
                [line("æg 10 stk", cand("b", "Æg 10 stk", "20.00"))], fees={"levering": "49.00"}
            )["stores"]["nemlig"],
            "rema1000": {"error": "rema1000: ikke logget ind"},
        }
    }
    c = basket.analyse(raw, Profile(rules=PlanRules(budget_per_week=Decimal(50))))
    assert c.recommended == "nemlig"  # 65 vs 69 with delivery
    assert c.within_budget is False
    assert any(not q.ok for q in c.stores)


def pick(item, *candidates):
    return basket.analyse(raw_quote([line(item, *candidates)]), Profile()).stores[0].lines[0]


def test_wrong_food_on_offer_is_never_picked():
    ln = pick(
        "cashewnødder 40 g",
        cand("1", "Yoghurt naturel 3,5% øko.", "7.95", size="150 g", offer="5 for 37 kr"),
        cand("2", "Cashewnødder", "12.00", size="80 g"),
    )
    assert ln.product.id == "2"


def test_fresh_before_cans_and_enough_of_it():
    ln = pick(
        "tomater 2 stk",
        cand("1", "Flåede tomater", "6.25", size="400 g", category="Kolonial"),
        cand("2", "Tomater øko.", "16.00", size="400 g", category="Grønt"),
    )
    assert (ln.product.id, ln.product.quantity) == ("2", 1)
    ln = pick(
        "kyllingebryst 550 g",
        cand("1", "Gul kyllingebryst", "52.46", size="2 stk. / 230 g", offer="-25 %"),
        cand("2", "Kyllingebrystfilet", "82.57", size="1,0 kg / Rose"),
    )
    assert ln.product.id == "2"  # three small packs cost more


def test_cold_cuts_are_not_plain_meat():
    ln = pick("kyllingebryst 200 g", cand("1", "Kyllingebryst", "14.03", 2, "130 g", None, "Køl"))
    assert ln.status == "mangler"  # not the raw meat the recipe needs, whatever its label says


def test_herbs_are_one_pack():
    assert pick("rosmarin 1 stk", cand("1", "Rosmarin", "6.95", size="5 g")).product.quantity == 1


def test_food_by_weight_that_is_sold_by_the_piece():
    """800 g of apples was one apple, and 800 g of sweet potatoes was one."""
    apple = cand("1", "Æble", "2.50", size="1 stk")
    assert pick("æbler 800 g", apple).product.quantity == 5  # 750 g is enough
    assert (
        pick(
            "søde kartofler 800 g", cand("1", "Søde kartofler", "7", size="1 stk")
        ).product.quantity
        == 3
    )
    assert (
        pick("æbler 800 g", cand("1", "Æbler", "15", size="6 stk. / 900 g")).product.quantity == 1
    )


def test_names_that_only_share_a_word():
    assert pick("honning 10 g", cand("1", "HONNING MELON", "25", size="1 stk")).status == "mangler"
    assert pick("ærter 300 g", cand("1", "Aubergine ærter", "30", size="100 g")).status == "mangler"
    assert (
        pick("ærter 300 g", cand("1", "Ærter", "12", size="450 g", category="Frost")).status == "ok"
    )


def test_nothing_that_fits_is_missing_with_alternatives():
    ln = pick("rejer 200 g", cand("1", "Edamame bønner", "17.50", size="350 g"))
    assert ln.status == "mangler" and ln.alternatives[0].id == "1"


async def test_second_search_finds_gluten_free_and_long_lists_are_split():
    calls = []

    class Store:
        async def call(self, tool, arguments):
            calls.append(tool)
            if tool == "search_products":
                assert arguments["query"] == "glutenfri pasta"
                found = {"id": "7", "name": "Fusilli øko.", "size": "250 g / glutenfri"}
                return {"nemlig": [{**found, "price": "24.25", "available": True}]}
            assert len(arguments["items"]) <= 50
            lines = [
                line(i, cand("1", "Pasta radiatori" if "pasta" in i else "Broccoli", "9.00"))
                for i in arguments["items"]
            ]
            return raw_quote(lines)

        async def aclose(self): ...

    names = ["glutenfri pasta 200 g"] + ["broccoli 1 stk"] * 59
    raw = await basket._raw_comparison(Store(), names, ["nemlig"])
    await basket._search_again(Store(), raw, Profile())
    lines = basket.analyse(raw, Profile()).stores[0].lines
    assert len(lines) == 60 and calls == ["compare_basket"] * 3 + ["search_products"]
    assert (lines[0].status, lines[0].product.id) == ("ok", "7")


def test_home_delivery_is_recommended_before_a_cheaper_pickup():
    def store(price, mode):
        q = raw_quote([line("æg 10 stk", cand("a", "Æg 10 stk", price))])["stores"]["nemlig"]
        return {**q, "delivery_mode": mode}

    raw = {"stores": {"nemlig": store("30.00", "home"), "bilkatogo": store("10.00", "pickup")}}
    assert basket.analyse(raw, Profile()).recommended == "nemlig"


def _stock_cubes(chosen, *others):
    """Two brands with the same name, as REMA 1000 sells them."""
    names = {"1": "KNORR", "2": "REMA 1000"}
    cands = [{**cand(i, "HØNSEBOUILLON", "10.00"), "brand": names[i]} for i in (chosen, *others)]
    return raw_quote([line("hønsebouillon 1 stk", *cands)], store="rema1000")


async def _fill(comparison, profile, **kwargs):
    gw = DemoGateway()
    result = await basket.fill_cart(gw, comparison, "rema1000", profile, **kwargs)
    return result.added


async def test_approval_is_for_one_brand_only():
    knorr = ApprovedProduct(store="rema1000", product_id="1", name="HØNSEBOUILLON", brand="Knorr")
    profile = Profile(approved_products=[knorr])
    own = basket.analyse(_stock_cubes("2"), profile)
    chosen = own.stores[0].lines[0]
    assert chosen.status == "tjek" and chosen.product.brand == "REMA 1000"
    for checked in ([], ["1"], ["hønsebouillon 1 stk"]):  # neither the other brand nor the line
        with pytest.raises(ValueError):
            await _fill(own, profile, include_checked=checked)
    assert await _fill(own, profile, include_checked=["2"]) == {"2": 1}

    both = basket.analyse(_stock_cubes("2", "1"), profile)  # the approved one wins
    assert both.stores[0].lines[0].status == "ok"
    assert await _fill(both, profile) == {"1": 1}
    with pytest.raises(ValueError):  # and swapping to the other brand needs its own check
        await _fill(both, profile, swaps={"hønsebouillon 1 stk": "2"})


async def test_approval_and_block_count_when_the_cart_is_filled():
    saved = basket.analyse(_stock_cubes("1"), Profile())
    knorr = ApprovedProduct(store="rema1000", product_id="1", name="HØNSEBOUILLON")
    assert await _fill(saved, Profile(approved_products=[knorr])) == {"1": 1}
    approved = basket.analyse(_stock_cubes("1"), Profile(approved_products=[knorr]))
    for later in (Profile(), Profile(blocked_products=["rema1000:1"])):  # changed our mind
        with pytest.raises(ValueError):
            await _fill(approved, later)


def test_added_flavour_in_the_brand_text_needs_a_check():
    plain = {**cand("1", "HAKKEDE TOMATER", "10.00"), "brand": "REMA 1000"}
    spiced = {**cand("2", "HAKKEDE TOMATER", "8.00"), "brand": "REMA 1000 M/KRYDDERI"}
    raw = raw_quote([line("hakkede tomater 1 stk", spiced)], store="rema1000")
    assert basket.analyse(raw, Profile()).stores[0].lines[0].status == "tjek"
    raw = raw_quote([line("hakkede tomater 1 stk", spiced, plain)], store="rema1000")
    assert basket.analyse(raw, Profile()).stores[0].lines[0].product.id == "1"


def test_fresh_prices_are_not_thrown_away():
    """ "Chili mix" is only plain because of its aisle. Without the aisle in the saved prices they
    looked outdated at once, and the cart could not be filled."""
    fresh = cand("1", "Chili mix øko.", "15", size="100 g", category="Frugt & grønt")
    comparison = basket.analyse(raw_quote([line("chili 1 stk", fresh)]), Profile())
    comparison.check = basket.CHECK
    assert comparison.stores[0].lines[0].status == "ok"
    saved = basket.Comparison.model_validate_json(comparison.model_dump_json())
    assert not basket.rules_changed(saved, Profile())
    saved.stores[0].lines[0].product.name = "Chili mix m. brød"
    assert basket.rules_changed(saved, Profile())


def test_a_text_that_cleared_frozen_fish_is_kept_with_the_price():
    """Else the saved prices would be thrown away each time they are checked again."""
    fish = {"id": "7", "name": "Torskefilet", "size": "400 g", "category": "Frost",
            "declaration": "Torskefileter (Gadus morhua) uden skind og ben."}  # fmt: skip
    kept = basket.evidence(fish)
    assert kept["check"] == "safe" and kept["declaration"]


def test_a_cream_without_wheat_is_found():
    """REMA 1000's own cooking creams all have wheat (December 2026), and Cremefine does not."""
    wheat = {"id": "1", "name": "MADLAVNINGSFLØDE 8%", "size": "250 ML.", "price": 9,
             "category": "Mejeri", "available": True}  # fmt: skip
    clean = wheat | {"id": "2", "name": "CREMEFINE 7%", "price": 12}
    lists = {
        "1": Declaration("FLØDE 8% fedt, HVEDEMEL (indeholder gluten)."),
        "2": Declaration("Vand, skummetmælk, rapsolie, modificeret stivelse, sukker, aroma"),
    }

    class Shop:
        async def call(self, tool, args):
            if tool == "compare_basket":
                line = {"item": args["items"][0], "candidates": [wheat]}
                return {"stores": {"rema1000": {"lines": [line], "missing": []}}}
            return {"rema1000": [clean if args["query"] == "cremefine" else wheat]}

    class Lists:
        async def fetch(self, store, ids):
            return {i: lists[i] for i in ids}

    raw = asyncio.run(_priced(Shop(), Lists()))
    assert raw.status == "ok" and raw.product.name == "CREMEFINE 7%"


async def _priced(shop, source):
    item = ShoppingItem(
        name="madlavningsfløde 9%", amount=250, unit="ml", line="madlavningsfløde 9% 250 ml",
        used_in=[], gluten=classify("madlavningsfløde 9%"),
    )  # fmt: skip
    wanted = ShoppingList(plan_id="p", items=[item], skipped_pantry=[], pantry_gluten_check=[])
    result = await basket.compare(shop, wanted, Profile(stores=["rema1000"]), source=source)
    return result.stores[0].lines[0]


async def test_lines_without_a_safe_product_are_searched_for_side_by_side():
    class Store:
        now = most = 0

        async def call(self, tool, arguments):
            self.now += 1
            self.most = max(self.most, self.now)
            await asyncio.sleep(0)
            self.now -= 1
            return {arguments["stores"][0]: []}

    store = Store()
    raw = {"stores": {s: {"missing": ["2 stk løg", "500 g ris"]} for s in ("nemlig", "rema1000")}}
    await basket._search_again(store, raw, Profile())
    assert store.most == 4
    assert [ln["item"] for ln in raw["stores"]["nemlig"]["lines"]] == ["2 stk løg", "500 g ris"]


async def test_a_list_is_priced_in_parts_and_keeps_every_line_in_order():
    parts = []

    class Store:
        async def call(self, tool, arguments):
            parts.append(arguments["items"])
            await asyncio.sleep(0.01 if len(parts) == 1 else 0)  # the first answers last
            lines = [{"item": i} for i in arguments["items"]]
            down = "vare 20" in arguments["items"]
            rema = {"error": "nede"} if down else {"lines": lines, "missing": []}
            return {"stores": {"nemlig": {"lines": lines, "missing": []}, "rema1000": rema}}

    items = [f"vare {n}" for n in range(31)]
    raw = await basket._raw_comparison(Store(), items, ["nemlig", "rema1000"])
    assert [len(p) for p in parts] == [11, 11, 9]
    assert [ln["item"] for ln in raw["stores"]["nemlig"]["lines"]] == items
    assert raw["stores"]["rema1000"] == {"error": "nede"}  # never half a list as a cheap store


def test_another_product_than_the_line_chose_does_not_wear_its_gluten_verdict():
    def product(pid, check, **more):
        return basket.ChosenProduct(
            id=pid, name="Pasta", quantity=1, line_total=Decimal(10), check=check, **more
        )

    safe, unsure = product("a", "safe"), product("b", "uncertain")
    line = basket.LineChoice(
        item="pasta 500 g", status="ok", product=safe, alternatives=[unsure],
        gluten=classify("glutenfri pasta"), anyway=True,
    )  # fmt: skip
    assert basket.as_bought(line, safe).status == "ok"
    assert basket.as_bought(line, safe).gluten == line.gluten
    other = basket.as_bought(line, unsure)
    assert (other.product.id, other.status, other.gluten, other.anyway) == (
        "b",
        "tjek",
        None,
        False,
    )
    assert basket.as_bought(line, product("c", "safe")).status == "ok"
    assert basket.as_bought(line, product("d", "safe", allergens=["mælk"])).status == "tjek"
    assert basket.as_bought(line, product("e", "contains")).status == "tjek"
