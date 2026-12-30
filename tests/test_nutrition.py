"""Calories and nutrients: read from the stores' tables, and unknown is never nothing."""

from __future__ import annotations

from madplan import nutrition, recipes
from madplan.catalogue import Catalogue, Product
from madplan.recipes import Ingredient, Recipe


def test_the_three_stores_tables_are_read():
    rema = {"nutrition_info": [{"name": "Energi", "value": "1.246 KJ / 359 kcal"},
                               {"name": "Heraf sukkerarter", "value": "< 0,5"}]}  # fmt: skip
    assert nutrition.from_rema(rema) == {"kcal": 359, "sugar": 0.5}
    nemlig = {"product": {"detailDeclaration": [{
        "tableHeader": ["Næringsindhold pr. 100 g", ""],
        "tableItems": [["Energi", "1127 kJ / 272 Kcal"], ["Heraf mættede fedtsyrer", "9,2 g"]],
    }]}}  # fmt: skip
    assert nutrition.from_nemlig(nemlig) == {"kcal": 272, "sat": 9.2}
    bilka = {"infos": [{"code": "nutritional_100", "items": [
        {"title": "Energi", "value": "1.001 kJ"}, {"title": "Energi", "value": "239 kcal"},
        {"title": "Fedt", "value": "18 g"},
    ]}]}  # fmt: skip
    assert nutrition.from_bilka(bilka) == {"kcal": 239, "fat": 18}
    assert nutrition.from_rows([("Energi", "12000 kcal")]) == {}  # cannot be right


def _catalogue(tmp_path) -> Catalogue:
    goods = Catalogue(tmp_path / "c.sqlite")
    goods.replace("rema1000", [
        Product("rema1000", str(n), name, "10", None, "500 g", None, None, None, "Kolonial",
                None, True, [], None)
        for n, name in enumerate(["Ris", "Ris lange", "Ris parboiled"], 1)
    ])  # fmt: skip
    goods.put_nutrition("rema1000", {
        "1": {"kcal": 340, "salt": 0.0}, "2": {"kcal": 350, "salt": 0.0}, "3": {"kcal": 900},
    })  # fmt: skip
    return goods


def _dish(*ingredients: Ingredient) -> Recipe:
    return Recipe(id="x", name="x", minutes=10, servings=2, protein="fisk",
                  ingredients=list(ingredients))  # fmt: skip


def test_per_person_from_the_middle_product_and_raw_foods(tmp_path):
    table = nutrition.Table(_catalogue(tmp_path))
    found = table.of(_dish(
        Ingredient(name="ris", amount=200, unit="g", group="stivelse"),
        Ingredient(name="løg", amount=1, unit="stk", group="grønt"),
    ))  # fmt: skip
    assert found.ingredients == {"ris": 350, "løg": 20}
    assert (found.kcal, found.complete, found.unknown) == (370, True, [])
    assert found.nutrients["salt"].person == 0


def test_what_is_unknown_is_said(tmp_path):
    table = nutrition.Table(_catalogue(tmp_path))
    ris = Ingredient(name="ris", amount=200, unit="g", group="stivelse")
    fish = Ingredient(name="sejfilet", amount=300, unit="g", group="fisk")
    found = table.of(_dish(ris, fish))
    assert (found.complete, found.unknown, found.ingredients["sejfilet"]) == (
        False, ["sejfilet"], None,
    )  # fmt: skip
    assert table.of(_dish(fish)).kcal is None
    assert table.of(_dish(ris, fish), left_out=["sejfilet"]).complete


def test_frying_oil_bones_and_wrong_tables() -> None:
    def dish(*ingredients: tuple[str, float, str]) -> Recipe:
        base = recipes.all_recipes()[0]
        made = [Ingredient(name=n, amount=a, unit=u, group="grønt") for n, a, u in ingredients]
        return base.model_copy(update={"ingredients": made, "servings": 1})

    table = nutrition.Table(None)
    # 1 kg potatoes (810 kcal) take up 100 g of the oil, not all 500 ml of it.
    fried = table.of(dish(("kartofler", 1000, "g")))
    assert fried.kcal == 810
    nutrition.RAW["rapsolie"] = {"kcal": 884}
    try:
        assert table.of(dish(("kartofler", 1000, "g"), ("rapsolie", 500, "ml"))).kcal == 1690
        assert table.of(dish(("rapsolie", 100, "ml"))).kcal == 880
    finally:
        del nutrition.RAW["rapsolie"]
    assert nutrition.grams(dish(("kyllingevinger", 1000, "g")).ingredients[0]) == 550
    assert not nutrition.possible({"kcal": 0, "protein": 20, "fat": 5})
    assert nutrition.possible({"kcal": 0, "salt": 100})
