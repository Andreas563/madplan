"""Ingredient lists of a few words. The texts are real ones from BilkaToGo and REMA 1000 (December
2026), or real ones made worse. A wrong yes is far worse here than a label read for nothing."""

import pytest

from madplan.gluten import classify_product
from madplan.groceries import not_food
from madplan.ingredients import Finding, read
from madplan.short_lists import wine_with_sulfites


def status(name, declaration, category="Kolonial", **more):
    product = {"name": name, "category": category, "declaration": declaration, **more}
    return classify_product(product).status.value


@pytest.mark.parametrize(
    ("name", "declaration"),
    [
        ("Brun farin", "Sukker og rørsukkersirup."),
        ("Lys sirup", "Sukkersirup og salt."),
        ("Stødt kanel", "Kanel. Kan indeholde spor af HVEDE, BYG og sennep."),
        ("Koldrøget laks i skiver", "97% LAKS (Salmo salar), salt. Opdrættet i Norge."),
        ("Græsk yoghurt 10% fedt", "Pasteuriseret MÆLK, FLØDE, yoghurtkultur."),
        ("Instant kaffe", "Frysetørret instant kaffe"),
        ("Tørgær", "Tørret bagegær, emulgator (E491)."),
        ("Risnudler", "rismel 90%, vand"),
        ("Kværn m. havsalt", "Havsalt"),
        ("Kammuslinger", "Kammusling (Placopecten magellanicus)."),
        ("Natron", "Natriumbikarbonat, salt"),
        ("Kikærtedip", "Kikærter, SESAM pasta, vand, olie, salt"),
        ("Lammekølle m. skank", "100% Lam"),
        ("Citronsyre", "Citronsyre (E330)."),
        ("Blandede nødder", "VALNØDDER, HASSELNØDDER"),
        # caramel, a place and a brand end in "mel", and chili flakes are no grain
        ("Saltkaramel flødeis", "FLØDE, vand, sukker, salt. Kan indeholde HVEDE."),
        ("GAMMEL INGSTRUP 45+", "Pasteuriseret komælk, salt, mælkesyrekultur, osteløbe."),
        ("Chiliflager", "Chili. Kan indeholde spor af SELLERI og sennep."),
        # the warning ends with its bracket
        ("RejeOst", "OST, vand, REJER (REJER, salt) (kan indeholde spor af FISK), SMØR, salt."),
    ],
)
def test_a_short_list_that_we_understand_is_believed(name, declaration):
    assert status(name, declaration) == "safe"


@pytest.mark.parametrize(
    ("name", "declaration"),
    [
        ("Krydderi", "Salt, krydderiblanding"),
        ("Krydderi", "Salt, krydderier"),
        ("Jævning", "Modificeret stivelse"),
        ("Jævning", "Stivelse, E1422"),
        ("Bouillonpulver", "Salt, gærekstrakt"),
        ("Pålægsmix", "Kød, vegetabilsk protein"),
        ("Snackmix", "Sukker og grissini"),  # a word we do not know
        ("Kyllingefilet tilsat lage", "Kyllingefilet, lage 9%"),
        ("Kyllingebryst m. pesto", "Kyllingebryst"),  # the name tells of more
        ("Marineret laks", "Laks"),
        ("Laks", "Laks, salt og"),  # cut off
        ("Laks", "Laks (Salmo salar, salt"),
        ("Festbakke", "Indeholder: MÆLK, ÆG"),  # the allergens, not the list
        ("Festbakke", "MÆLK, ÆG, FISK"),
        ("Dessert", "Allergener: mælk. Sukker, fløde"),
        ("Rismel", "Ris"),  # flour must be labelled
        ("Majsgryn", "Majs"),
        # starch without a source is not believed in a list with a broken bracket
        ("Dressing", "Vand, olie, stivelse, salt), sukker."),
        ("Farin", ""),
        ("Red vodka", "Vodka"),
        ("Tennessee Whisky", "Bourbon"),
        ("Latte Macchiato kaffekapsler", "Kaffeekstrakt"),
        ("Tomatret", "Tomat, pasta, salt"),
        # the start of the list only, whatever stands after it
        (
            "Hønsesalat",
            "2% kogt hønsekød sammensat af kød (vand, salt, (E1420, antioxidanter, aroma.",
        ),
        (
            "Baileys Salted Caramel",
            "Farve (E150a), emulgator (E471), surhedsregulerende middel, aroma",
        ),
        (
            "Likør",
            "Aroma, farvestoffer (E150b), emulgator (mono- og diglycerider af fedtsyrer), E330",
        ),
        (
            "Baileys Irish Cream",
            "Alkohol 17%, Aromastoffer, Farvestof Karamel, Tilsætningsstoffer:, Emulgatorer, mælk",
        ),
        ("Baileys", "Tilsætningsstoffer: Farve (E150a), emulgator (E471), koffein, mælk"),
        ("Grødsmoothie m. banan", "100% bananer*\ncitronjuicekoncentrat*\n*=økologisk"),
    ],
)
def test_what_is_vague_or_missing_is_still_asked(name, declaration):
    assert status(name, declaration) in ("uncertain", "contains")  # never cleared


@pytest.mark.parametrize("grain", ["hvede", "rug", "byg", "malt", "spelt", "havre", "bygmalt"])
def test_a_grain_is_never_cleared(grain):
    for text in (
        f"Sukker og {grain}.",
        f"{grain}",
        f"Sukker (kan indeholde spor af nødder), {grain}, salt.",
        f"Sukker, salt (kan indeholde spor af nødder), vand, {grain}mel",
        f"Kanel, {grain}. Kan indeholde spor af nødder.",
    ):
        assert status("Brun farin", text) != "safe", text
        assert read(text).finding == Finding.GLUTEN, text


def test_wine_only_has_to_name_its_allergens():
    assert status("GUSTUS 15%", "Indeholder Svovldioxid og sulfitter", "Drikkevarer") == "safe"
    assert status("Chianti", "SULFITTER", "Drikkevarer > Vin > Rødvin") == "safe"
    assert status("Casa Nogal Tinto", "SULFITTER", "Vin og spiritus") == "safe"
    for name in (
        "Rosa Spritz",
        "Shake-It Mixer mango",
        "Hyldeblomstlikør",
        "Riesling alkoholfri",
        "Elton John Zero Blanc de Blancs",
        "Rosé 0,0",
    ):
        assert status(name, "SULFITTER", "Vin og spiritus") == "uncertain", name
    assert status("ARALDICA 7%", "Indeholder sulfitter", "Drikkevarer") == "uncertain"
    assert status("Cocktail", "SULFITTER", "Drikkevarer > Cider & ready to drink") == "uncertain"
    assert status("Rosé Spritz", "SULFITTER", "Drikkevarer > Vin > Rosé") == "uncertain"
    assert status("Limoneto Spritz 11%", "SULFITTER", "Drikkevarer > Vin > Andet") == "uncertain"
    assert status("Julebryg 12%", "Indeholder sulfitter", "Drikkevarer") != "safe"
    assert not wine_with_sulfites("Indeholder sulfitter og byg", "x 13%", "drikkevarer > vin > x")
    assert not wine_with_sulfites("", "x 13%", "drikkevarer > vin > x")


def test_a_dummy_is_not_food_but_baby_food_is():
    assert not_food("Philips Avent", "Baby & børn > Babypleje > Sutter > Sutter")
    assert not_food("Flaskesutter str. 2", "Baby, børn og legetøj")
    assert not not_food("Sutter mix", "Slik og snacks")
    assert not_food("SUT 6+ MDR. BLÅ", "Baby & småbørn")
    assert not not_food("Grød m. banan", "Baby & børn > Baby- & børnemad > Babygrød & vælling")


@pytest.mark.parametrize(
    "name",
    """Nuggets|Schnitzel|Fiskepinde|Karbonader|Krebinetter|Frikadeller|Fiskefrikadeller|Fishsticks|
    Popcorn chicken|Hotwings|Dumplings|Falafel|Vegetarburger|Leverpostej|Bearnaise|Blodpølse|Medister|
    Kroketter|Løgringe|Calamares|Mozzarella sticks|Chili cheese tops|Ostehaps|Lakrids|Flødekartofler|
    Torskefilet sprød|Kødboller|Kylling Kiev|Kyllingefars|Brun sauce""".replace("\n", "").split(
        "|"
    ),
)
def test_breaded_and_mixed_food_needs_a_whole_list(name):
    for text in ("Kylling", "Svinekød", "Kartofler, salt", "Kartofler og salt.", "Oksekød 99 %"):
        for category in ("Kolonial", "Frost", "Kød & fisk", ""):
            assert status(name.strip(), text, category) != "safe", (text, category)
