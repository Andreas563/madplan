from decimal import Decimal

from madplan import basket
from madplan.profile import ApprovedProduct, PlanRules, Profile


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


def cand(pid, name, total, qty=1, size=None, offer=None):
    return {
        "id": pid,
        "name": name,
        "line_total": total,
        "price": total,
        "quantity": qty,
        "size": size,
        "offer_text": offer,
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
