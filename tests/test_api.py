import re

import pytest
from fastapi.testclient import TestClient

from madplan import api, stores
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.recipes import Ingredient


@pytest.fixture
def client(tmp_path):
    settings = Settings(store_mode="demo", data_dir=tmp_path, api_token="hemmelig")
    app = create_app(settings, DemoGateway())
    with TestClient(app, headers={"Authorization": "Bearer hemmelig"}) as c:
        yield c


def test_requires_token(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, api_token="x"), DemoGateway())
    with TestClient(app) as c:
        assert c.get("/profile").status_code == 401
        assert c.get("/health").status_code == 200


def test_full_flow(client):
    profile = client.get("/profile").json()
    profile["likes"] = ["laks"]
    assert client.put("/profile", json=profile).status_code == 200

    plan = client.post("/plans", json={"seed": 1, "week_start": "2026-12-28"}).json()
    assert len(plan["dinners"]) == 7

    swapped = client.post(f"/plans/{plan['id']}/dinners/2/swap", json={}).json()
    assert swapped["dinners"][2]["recipe_id"] != plan["dinners"][2]["recipe_id"]

    items = client.get(f"/plans/{plan['id']}/shopping-list").json()
    assert items["lines"]

    assert client.post(f"/plans/{plan['id']}/checkout", json={"confirm": True}).status_code == 409
    comparison = client.post(f"/plans/{plan['id']}/compare").json()
    assert comparison["recommended"] in ("nemlig", "bilkatogo")

    assert client.post(f"/plans/{plan['id']}/checkout", json={}).status_code == 422
    result = client.post(f"/plans/{plan['id']}/checkout", json={"confirm": True}).json()
    assert result["url"].startswith("https://")
    assert result["added"]


def test_own_recipe_with_gluten_is_refused(client):
    recipe = {
        "id": "min-ret",
        "name": "Pasta",
        "minutes": 20,
        "protein": "rødt kød",
        "ingredients": [{"name": "spaghetti", "amount": 400, "unit": "g", "group": "stivelse"}],
    }
    assert client.post("/recipes", json=recipe).status_code == 422
    recipe["ingredients"][0]["name"] = "glutenfri spaghetti"
    assert client.post("/recipes", json=recipe).status_code == 200
    assert any(r["id"] == "min-ret" for r in client.get("/recipes").json())


def test_offers_have_gluten_verdicts(client):
    offers = client.get("/offers").json()["offers"]
    assert offers and all(o["gluten"]["status"] != "contains" for o in offers)


def test_approve_and_block(client):
    p = client.post(
        "/profile/approved-products",
        json={"store": "nemlig", "product_id": "1", "name": "Leverpostej"},
    ).json()
    assert p["approved_products"]
    p = client.post("/profile/blocked-products/nemlig/1").json()
    assert p["blocked_products"] == ["nemlig:1"] and not p["approved_products"]
    p = client.delete("/profile/blocked-products/nemlig/1").json()
    assert not p["blocked_products"] and not p["approved_products"]


def test_serves_the_app_without_token(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, api_token="x"), DemoGateway())
    with TestClient(app) as c:
        page = c.get("/")
        assert page.status_code == 200
        assert "/app/app.js" in page.text
        assert c.get("/app/app.js").status_code == 200
        assert c.get("/app/app.css").status_code == 200
        assert c.get("/sw.js").headers["content-type"].startswith("text/javascript")
        manifest = c.get("/manifest.webmanifest").json()
        assert manifest["display"] == "standalone"
        for icon in manifest["icons"]:
            assert c.get(icon["src"]).status_code == 200
        assert c.get("/profile").status_code == 401  # the data still needs the token


def test_filling_the_cart_twice_does_not_double_it(tmp_path):
    gw = DemoGateway()
    app = create_app(Settings(data_dir=tmp_path, api_token="t"), gw)
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        plan = c.post("/plans", json={"seed": 1, "week_start": "2026-12-28"}).json()
        c.post(f"/plans/{plan['id']}/compare")
        assert c.get(f"/plans/{plan['id']}/checkout").status_code == 404

        gw.carts["nemlig"]["egen-vare"] = 2  # something the family put there themselves
        body = {"store": "nemlig", "confirm": True}
        first = c.post(f"/plans/{plan['id']}/checkout", json=body).json()
        cart_once = dict(gw.carts["nemlig"])
        second = c.post(f"/plans/{plan['id']}/checkout", json=body).json()  # the other phone
        assert gw.carts["nemlig"] == cart_once
        assert first["added"] == second["added"]
        assert gw.carts["nemlig"]["egen-vare"] == 2

        status = c.get(f"/plans/{plan['id']}/checkout").json()
        assert status["store"] == "nemlig" and status["url"]

        # A new plan for the same week replaces our products instead of adding to them.
        other = c.post("/plans", json={"seed": 7, "week_start": "2026-12-28"}).json()
        c.post(f"/plans/{other['id']}/compare")
        third = c.post(f"/plans/{other['id']}/checkout", json=body).json()
        expected = {**third["added"], "egen-vare": 2}
        assert gw.carts["nemlig"] == expected


def test_budget_follows_the_number_of_days(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, api_token="t"), DemoGateway())
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        for days, budget in ((7, 1000), (14, 2000), (3, 429)):
            plan = c.post("/plans", json={"seed": 1, "days": days}).json()
            assert len(plan["dinners"]) == days
            comparison = c.post(f"/plans/{plan['id']}/compare").json()
            assert float(comparison["budget_per_week"]) == budget


def _bought_flow(tmp_path, order_time=None):
    from datetime import datetime, timedelta

    gw = DemoGateway()
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="x"), gw)
    c = TestClient(app, headers={"Authorization": "Bearer x"})
    plan = c.post("/plans", json={"seed": 1, "week_start": "2026-12-28"}).json()
    c.post(f"/plans/{plan['id']}/compare")
    store = c.post(f"/plans/{plan['id']}/checkout", json={"confirm": True}).json()["store"]
    when = order_time or (datetime.now().astimezone() + timedelta(minutes=5))
    return c, gw, plan, store, when


def test_purchase_is_found_in_the_order_history(tmp_path):
    c, gw, plan, store, when = _bought_flow(tmp_path)
    assert c.post(f"/plans/{plan['id']}/purchase/check").json()["purchase"] is None
    gw.orders[store] = [{"id": "77", "status": "Bestilt", "total": "812.00",
                         "placed_at": when.isoformat()}]  # fmt: skip
    bought = c.post(f"/plans/{plan['id']}/purchase/check").json()["purchase"]
    assert bought["auto"] and bought["order_id"] == "77" and bought["store"] == store


def test_an_older_or_cancelled_order_does_not_count(tmp_path):
    from datetime import datetime, timedelta

    c, gw, plan, store, _ = _bought_flow(tmp_path)
    now = datetime.now().astimezone()
    gw.orders[store] = [
        {"id": "1", "status": "Annulleret", "total": "1", "placed_at": now.isoformat()},
        {"id": "2", "status": "Leveret", "total": "1",
         "placed_at": (now - timedelta(days=3)).isoformat()},
    ]  # fmt: skip
    assert c.post(f"/plans/{plan['id']}/purchase/check").json()["purchase"] is None


def test_a_purchase_without_an_order_time_is_found(tmp_path):
    """nemlig's order history has the delivery time, but not when the order was placed."""
    from datetime import datetime, timedelta

    c, gw, plan, store, _ = _bought_flow(tmp_path)
    now = datetime.now()

    def order(oid, days):
        return {"id": oid, "status": "status 3", "total": "841.72", "placed_at": None,
                "delivery_start": (now + timedelta(days=days)).isoformat()}  # fmt: skip

    # An old order, and one for later that was there before the cart was filled.
    gw.orders[store] = [order("known", 2), order("old", -40)]
    c.post(f"/plans/{plan['id']}/checkout", json={"confirm": True, "store": store})
    assert c.post(f"/plans/{plan['id']}/purchase/check").json()["purchase"] is None
    gw.orders[store].insert(0, order("new", 6))
    bought = c.post(f"/plans/{plan['id']}/purchase/check").json()["purchase"]
    assert bought["order_id"] == "new" and bought["auto"]


def test_no_guess_when_the_known_orders_could_not_be_read(tmp_path):
    """If the order history failed when the cart was filled, an old order for a later delivery
    must not count as the new purchase."""
    from datetime import datetime, timedelta

    from madplan import stores as st

    c, gw, plan, store, _ = _bought_flow(tmp_path)

    def down(store, limit=10):
        raise st.StoreError("nemlig svarer ikke")

    real, gw._get_orders = gw._get_orders, down
    assert c.post(
        f"/plans/{plan['id']}/checkout", json={"confirm": True, "store": store}
    ).is_success
    gw._get_orders = real
    assert c.get(f"/plans/{plan['id']}/checkout").json()["known_orders"] is None
    gw.orders[store] = [{"id": "old", "status": "status 1", "total": "800", "placed_at": None,
                         "delivery_start": (datetime.now() + timedelta(days=1)).isoformat()}]  # fmt: skip
    assert c.post(f"/plans/{plan['id']}/purchase/check").json()["purchase"] is None
    # "Jeg har købt" still works.
    assert c.put(f"/plans/{plan['id']}/purchase", json={}).json()["purchase"]["store"] == store


def test_manual_purchase_and_carry_over_to_next_week(client):
    first = client.post("/plans", json={"seed": 2, "week_start": "2026-12-28"}).json()
    assert first["left_after"]
    nxt = client.post("/plans", json={"seed": 2, "week_start": "2027-01-04"}).json()
    assert nxt["carried"] == []  # not bought yet
    assert any("ikke markeret som købt" in w for w in nxt["warnings"])

    bought = client.put(f"/plans/{first['id']}/purchase", json={"store": "nemlig"}).json()
    assert bought["purchase"]["store"] == "nemlig" and not bought["purchase"]["auto"]
    nxt = client.post("/plans", json={"seed": 2, "week_start": "2027-01-04"}).json()
    assert nxt["carried"]
    assert all(c["good_until"] >= 0 for c in nxt["carried"])

    unbought = client.delete(f"/plans/{first['id']}/purchase").json()
    assert unbought["purchase"] is None


def test_no_carry_over_or_warning_across_a_week_without_a_plan(client):
    first = client.post("/plans", json={"seed": 2, "week_start": "2026-12-28"}).json()
    client.put(f"/plans/{first['id']}/purchase", json={"store": "nemlig"})
    later = client.post("/plans", json={"seed": 2, "week_start": "2027-01-11"}).json()
    assert later["carried"] == []
    assert not any("ikke markeret som købt" in w for w in later["warnings"])


def test_offers_tab(client):
    plan = client.post("/plans", json={"seed": 1, "week_start": "2026-12-28"}).json()
    offers = client.get("/offers/tab", params={"plan_id": plan["id"]}).json()["offers"]
    assert offers[0]["section"] == "plan" and offers[0]["dishes"]
    assert not any("Hvedebrød" in o["name"] for o in offers)
    assert not any(o["section"] == "plan" for o in client.get("/offers/tab").json()["offers"])
    home = client.get("/offers/household").json()["offers"]
    assert home[0]["allergy"] and home[-1]["allergy"] is None


def test_two_phones_can_change_settings_at_once(client):
    seen = client.get("/profile").json()  # both phones have this one open
    a = {**seen, "likes": ["laks"], "rules": {**seen["rules"], "fish_dinners": 3}}
    b = {**seen, "likes": ["tacos"], "dislikes": ["lever"], "home_store": "bilkatogo"}
    client.patch("/profile", json={"before": seen, "after": a})
    saved = client.patch("/profile", json={"before": seen, "after": b}).json()
    assert saved["likes"] == ["laks", "tacos"]
    assert saved["dislikes"] == ["lever"]
    assert saved["rules"]["fish_dinners"] == 3
    assert saved["home_store"] == "bilkatogo"

    gone = {**b, "likes": []}  # the second phone never saw "laks": it only removes its own
    assert client.patch("/profile", json={"before": b, "after": gone}).json()["likes"] == ["laks"]
    assert client.get("/profile").json()["likes"] == ["laks"]


def test_home_store_is_always_one_of_the_stores(client):
    seen = client.get("/profile").json()
    only_bilka = {**seen, "stores": ["bilkatogo"], "home_store": "bilkatogo"}
    client.patch("/profile", json={"before": seen, "after": only_bilka})
    only_nemlig = {**seen, "stores": ["nemlig"]}  # the other phone, at the same time
    saved = client.patch("/profile", json={"before": seen, "after": only_nemlig}).json()
    assert saved["stores"]
    assert saved["home_store"] in saved["stores"]


def test_prices_are_found_again_when_the_dishes_change(client):
    plan = client.post("/plans", json={"seed": 1}).json()
    url = f"/plans/{plan['id']}"
    client.post(f"{url}/compare")
    assert client.get(f"{url}/compare").status_code == 200
    client.post(f"{url}/dinners/2/swap", json={})
    assert client.get(f"{url}/compare").status_code == 404
    # Else the cart would get the old dish's products.
    assert client.post(f"{url}/checkout", json={"confirm": True}).status_code == 409
    client.post(f"{url}/compare")
    assert client.post(f"{url}/checkout", json={"confirm": True}).status_code == 200


def test_a_page_never_mixes_files_from_two_releases(tmp_path):
    """New and old scripts together left Indkøb and Indstillinger dead (22 December)."""
    app = create_app(Settings(data_dir=tmp_path, api_token="x"), DemoGateway())
    with TestClient(app) as c:
        page, worker = c.get("/"), c.get("/sw.js")
        files = re.findall(r'(?:src|href)="(/app/[^"]+\.(?:js|css)[^"]*)"', page.text)
        assert len(files) > 5
        assert len({f.partition("?v=")[2] for f in files}) == 1 and "?v=" in files[0]
        for f in files:
            assert f'"{f}"' in worker.text  # the same address, so it works offline too
        for f in [*files, "/app/icons/goods.webp", "/", "/sw.js"]:
            res = c.get(f)
            assert res.status_code == 200 and res.headers["cache-control"] == "no-cache", f
        assert "__VERSION__" not in worker.text


def test_the_version_follows_the_files(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "WEB_DIR", tmp_path)
    seen = set()
    for text in ("a", "b", "a"):
        (tmp_path / "app.js").write_text(text)
        seen.add(api.web_version.__wrapped__())
    assert len(seen) == 2


def test_scripts_are_packed_for_the_phone(client):
    plain = client.get("/app/app.js", headers={"Accept-Encoding": "identity"})
    small = client.get("/app/app.js", headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in plain.headers and small.headers["content-encoding"] == "gzip"
    assert small.text == plain.text
    assert int(small.headers["content-length"]) < len(plain.content) / 3
    assert small.headers["cache-control"] == "no-cache" and small.headers["vary"]
    again = {"Accept-Encoding": "gzip", "If-None-Match": small.headers["etag"]}
    assert client.get("/app/app.js", headers=again).status_code == 304
    assert "content-encoding" not in client.get("/app/icons/goods.webp").headers


def test_our_carts_have_their_own_connection():
    url = Settings(store_mode="url", handle_mcp_url="http://handle-mcp:8000/mcp")
    offers_gw, reads_gw = api.make_readers(url)
    assert isinstance(reads_gw, stores.PooledGateway) and offers_gw not in reads_gw._all
    assert api.make_readers(Settings(store_mode="stdio")) is None  # no extra programs


def test_a_plan_is_made_from_offers_in_the_store_they_shop_in(client):
    """Never from another store's offers. A change of store leaves the dishes alone."""

    def used(plan):
        return {o["store"] for d in plan["dinners"] for o in d["offers"]}

    client.put("/profile", json={**client.get("/profile").json(), "home_store": "nemlig"})
    plan = client.post("/plans", json={"seed": 1}).json()
    assert used(plan) == {"nemlig"}

    client.put(f"/plans/{plan['id']}/store", json={"store": "bilkatogo"})
    same = client.get(f"/plans/{plan['id']}").json()
    assert same["store"] == "bilkatogo" and same["dinners"] == plan["dinners"]
    again = client.post("/plans", json={"seed": 1}).json()  # made again: the store they chose
    assert used(again) == {"bilkatogo"}


def test_the_store_is_chosen_with_the_plan_and_the_plan_says_whose_offers_it_uses(client):
    client.put("/profile", json={**client.get("/profile").json(), "home_store": "nemlig"})
    first = client.post("/plans", json={"seed": 1}).json()
    assert first["offers_store"] == "nemlig"
    plan = client.post("/plans", json={"seed": 1, "store": "bilkatogo"}).json()
    assert plan["store"] == plan["offers_store"] == "bilkatogo"
    assert {o["store"] for d in plan["dinners"] for o in d["offers"]} <= {"bilkatogo"}
    # Shopping elsewhere later does not change whose offers the dishes were chosen from.
    client.put(f"/plans/{plan['id']}/store", json={"store": "nemlig"})
    assert client.get(f"/plans/{plan['id']}").json()["offers_store"] == "bilkatogo"

    client.put("/profile", json={**client.get("/profile").json(), "stores": ["nemlig"]})
    assert client.post("/plans", json={"store": "rema1000"}).status_code == 422


def test_stock_cubes_and_sugar_are_basics_and_not_bought_by_themselves():
    def basic(name):
        return Ingredient(name=name, amount=1, unit="stk", group="smag").pantry

    assert all(
        map(basic, ["glutenfri bouillon", "hønsebouillon", "sukker", "glutenfri bagepulver"])
    )
    assert not any(map(basic, ["hvidløg", "tamari glutenfri", "sukkerærter", "smør"]))


def test_an_ingredient_they_have_at_home_is_left_out_of_the_shopping(client):
    plan = client.post("/plans", json={"seed": 1}).json()
    url = f"/plans/{plan['id']}"
    dish = plan["dinners"][0]["recipe_id"]
    recipe = client.get(f"/recipes/{dish}?plan_id={plan['id']}").json()
    name = next(i["name"] for i in recipe["ingredients"] if not i["pantry"])

    def amounts():
        return {i["name"]: i["amount"] for i in client.get(f"{url}/shopping-list").json()["items"]}

    before = amounts()
    off = {"recipe_id": dish, "name": name, "on": False}
    assert client.put(f"{url}/ingredients", json=off).json()["unticked"] == {dish: [name]}
    after = amounts()
    changed = {n for n in before if after.get(n) != before[n]}
    assert len(changed) == 1 and after.get(*changed, 0) < before[next(iter(changed))]
    client.put(f"{url}/ingredients", json=off)  # twice is once
    assert client.put(f"{url}/ingredients", json={**off, "on": True}).json()["unticked"] == {}
    assert amounts() == before
    for wrong in ({"name": "guld"}, {"recipe_id": "findes-ikke"}):
        assert client.put(f"{url}/ingredients", json={**off, **wrong}).status_code == 422
    client.put(f"{url}/purchase", json={"store": "nemlig"})
    assert client.put(f"{url}/ingredients", json=off).status_code == 422


def test_a_product_can_be_chosen_from_a_dish_before_the_prices_are_found(client):
    plan = client.post("/plans", json={"seed": 1}).json()
    url = f"/plans/{plan['id']}"
    line = client.get(f"{url}/shopping-list").json()["items"][0]["line"]
    product = {"store": "nemlig", "id": "x1", "name": "Valgt vare", "price": "10.00"}
    pick = {"plan_id": plan["id"], "store": "nemlig", "line": line, "product": product}
    res = client.post("/picks", json=pick)
    assert res.status_code == 200, res.text
    assert [p["nemlig"]["id"] for p in client.get(url).json()["picks"].values()] == ["x1"]
    assert client.post("/picks", json={**pick, "line": "noget andet 1 stk"}).status_code == 409


def test_several_dishes_are_suggested_from_the_stores_own_offers(client):
    client.put("/profile", json={**client.get("/profile").json(), "home_store": "nemlig"})
    plan = client.post("/plans", json={"seed": 1}).json()
    url = f"/plans/{plan['id']}/dinners/1"
    found = client.get(f"{url}/suggestions").json()
    assert len({s["recipe_id"] for s in found}) == len(found) == 6
    assert not {s["recipe_id"] for s in found} & {d["recipe_id"] for d in plan["dinners"]}
    offers = [o for s in found for o in s["offers"]]
    assert offers and {o["store"] for o in offers} == {"nemlig"}
    assert client.get(f"/plans/{plan['id']}").json()["dinners"] == plan["dinners"]  # only asked

    chosen = next(s for s in found if s["offers"])
    dinner = client.post(f"{url}/swap", json={"recipe_id": chosen["recipe_id"]}).json()["dinners"][
        1
    ]
    assert dinner["offers"] == chosen["offers"]  # the dish says what is on offer, as in a new plan


def test_cooking_keeps_the_products_that_were_bought(client):
    plan = client.post("/plans", json={"seed": 1}).json()
    url = f"/plans/{plan['id']}/cooking/{plan['dinners'][0]['recipe_id']}"
    before = client.get(url).json()
    assert before["steps"] and before["lines"] == []

    comparison = client.post(f"/plans/{plan['id']}/compare").json()
    store = comparison["recommended"]
    assert client.put(f"/plans/{plan['id']}/purchase", json={"store": store}).status_code == 200
    bought = client.get(url).json()
    assert bought["store"] == store and bought["lines"]
    assert all(ln["product"] and not ln["alternatives"] for ln in bought["lines"])

    client.post(f"/plans/{plan['id']}/compare?again=true")
    assert client.get(url).json() == bought

    client.delete(f"/plans/{plan['id']}/purchase")
    assert client.get(url).json()["lines"] == []


def test_long_answers_are_sent_packed(client):
    assert client.post("/plans", json={"seed": 1}).status_code == 200
    answer = client.get("/plans", headers={"accept-encoding": "gzip"})
    assert answer.headers["content-encoding"] == "gzip" and answer.json()
    assert answer.headers["cache-control"] == "no-store"
    short = client.get("/health", headers={"accept-encoding": "gzip"})
    assert "content-encoding" not in short.headers
