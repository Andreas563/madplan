import pytest

from madplan import allergy, diet
from madplan.allergens import conflicts, named
from madplan.gluten import GlutenStatus
from madplan.planner import dinner_pool, make_plan
from madplan.profile import ApprovedProduct, Member, Profile


def household(*diets, **more):
    members = [Member(name=f"P{n}", diet=d, **more) for n, d in enumerate(diets)]
    return Profile(members=members)


def test_the_strictest_diet_counts_for_all():
    assert household(None, "vegetar").allergies() == ["vegetar"]
    assert household("vegetar", "vegansk").allergies() == ["vegansk"]
    assert household(None).allergies() == []


@pytest.mark.parametrize("text", [
    "hakket oksekød", "kyllingebouillon", "fiskesauce", "gelatine", "husblas", "parmesan",
    "laks", "rejer", "svinefedt", "farvestof (karmin)", "spegepølse", "leverpostej", "and e120",
])  # fmt: skip
def test_meat_and_fish_break_both(text):
    assert set(diet.NO_FISH) <= named(text)


@pytest.mark.parametrize("text", [
    "plantefars", "grøntsagsbouillon", "sojapølse", "kokoskød", "oksehjertetomat", "gåsebær",
    "vegansk bacon", "kokosmælk", "havredrik", "æggeplante", "salt and pepper",
])  # fmt: skip
def test_plant_food_that_sounds_like_animal(text):
    assert not set(diet.DIETS) & named(text)


@pytest.mark.parametrize("text", ["sødmælk", "æg", "honning", "vallepulver", "cheddar"])
def test_dairy_egg_and_honey_break_only_vegan(text):
    assert named(text) & set(diet.DIETS) == {"vegansk"}


def product(name, declaration=None, **more):
    return {"id": "1", "name": name, "declaration": declaration, **more}


def test_a_product_without_a_list_is_never_approved_on_a_doubt():
    for name, shelf in [("Culotte", "Kød & fjerkræ"), ("Grillsauce", "Kolonial"), ("Ost", "Køl")]:
        v = allergy.rate("nemlig", product(name, category=shelf), household("vegansk"))
        assert v.status != GlutenStatus.SAFE, name
        o = allergy.rate(
            "nemlig", product(name, category=shelf), household("vegansk"), only_known=True
        )
        assert o.status != GlutenStatus.SAFE, name


def test_hidden_gelatine_in_the_list():
    p = product("Vingummi", "Sukker, glukosesirup, gelatine, syre, aroma.")
    assert allergy.rate("nemlig", p, household("vegetar")).status == GlutenStatus.CONTAINS


def test_traces_of_milk_do_not_stop_a_vegan_but_stop_the_allergic():
    text = "Kakaomasse, sukker, kakaosmør, vanilje. Kan indeholde spor af mælk."
    assert "vegansk" not in allergy.check(product("Mørk chokolade", text), ["vegansk"]).unsure
    assert allergy.check(product("Mørk chokolade", text), ["mælk"]).unsure == ["mælk"]


def test_gluten_is_still_checked_for_a_vegan_with_coeliac_disease():
    p = product("Vegansk schnitzel", "Vand, hvedegluten (seitan), olie, salt.")
    v = allergy.rate("nemlig", p, household("vegansk", celiac=True))
    assert v.status == GlutenStatus.CONTAINS


def test_an_approved_label_counts_for_the_diet():
    profile = household("vegetar")
    profile.approved_products = [ApprovedProduct(
        store="nemlig", product_id="1", name="Ost", checked_for=["vegetar"]
    )]  # fmt: skip
    assert "vegetar" not in allergy.rate("nemlig", product("Ost"), profile).allergens


@pytest.mark.parametrize("kind", diet.DIETS)
def test_plans_hold_nothing_that_breaks_the_diet(kind):
    profile = household(kind, celiac=True)
    pool = dinner_pool(profile, None, whole_collection=True)
    assert len(pool) >= 14
    plan = make_plan(profile, seed=1)
    assert plan.dinners and not any("fisk" in w.lower() for w in plan.warnings)
    assert not any(conflicts(r, [kind]) for r in pool)


def test_a_vegan_with_coeliac_disease_has_two_weeks_without_soup():
    profile = household("vegansk", celiac=True)
    pool = dinner_pool(profile)
    assert len([r for r in pool if r.dish != "suppe"]) >= 20
    sourced = [r for r in pool if r.source]
    assert len(sourced) >= 11
    assert all(r.source.url.startswith("https://") for r in sourced)


def test_dried_food_is_not_trout():
    assert not named("soltørrede tomater") and "fisk" not in named("tørrede abrikoser")
    for trout in ["ørred", "røgede ørreder", "regnbueørredfilet", "vend ørreden"]:
        assert "fisk" in named(trout), trout


@pytest.mark.parametrize(
    "text, broken_for",
    [
        ("Hakket oksekød", {"pescetar", "vegetar", "vegansk"}),
        ("Lakseskinke", {"pescetar", "vegetar", "vegansk"}),
        ("Fiskefrikadeller (torsk, svinespæk)", {"pescetar", "vegetar", "vegansk"}),
        ("Fiskefrikadeller af torsk", {"vegetar", "vegansk"}),
        ("Laksefilet", {"vegetar", "vegansk"}),
    ],
)
def test_pescetarians_eat_fish_and_no_meat(text, broken_for):
    assert named(text) & {"pescetar", "vegetar", "vegansk"} == broken_for


@pytest.mark.parametrize("diet, fish", [("pescetar", 3), (None, 3), (None, 0), ("vegetar", 3)])
def test_the_fish_days_are_met_exactly(diet, fish):
    profile = Profile(
        members=[Member(name="A", diet=diet)],
        rules={"fish_dinners": fish, "offers_only": False, "own_recipes": True},
    )
    for seed in range(5):
        plan = make_plan(profile, seed=seed)
        wanted = 0 if diet == "vegetar" else fish
        assert sum(d.protein == "fisk" for d in plan.dinners) == wanted


def test_swedish_fatty_acids_are_doubted_by_the_diets():
    assert diet.doubtful("mono- och diglycerider av fettsyror") >= {"vegetar", "vegansk"}


def test_wine_is_asked_about_sulfites():
    wine = {"name": "Gamay", "category": "Drikkevarer > Vin", "declaration": "druer, gær"}
    assert "sulfitter" in allergy.check(wine, ["sulfitter"]).unsure
