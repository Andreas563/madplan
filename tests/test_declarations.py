"""The stores' ingredient lists: reading them, fetching them and choosing by them. The texts are
real ones from REMA 1000, nemlig and BilkaToGo (December 2026), or real ones made worse."""

import json

import httpx
import pytest

from madplan import basket, groceries
from madplan.declarations import Declaration, Declarations, from_bilka, from_nemlig, from_rema
from madplan.gluten import classify_product
from madplan.ingredients import Finding, clean_text, read
from madplan.profile import ApprovedProduct, Profile
from tests.test_basket import cand, line, raw_quote

STOCK = "50 % salt, 17 % sheafedt, 16 % kartoffelstivelse, 6 % gærekstrakt, 5 % sukker"
BARLEY = "50 % salt, 8 % majsstivelse, 4 % gærekstrakt (indeholder <b>byg</b>), persille"

GLUTEN = [
    BARLEY,
    "Griselever 35%, vand, <b>HVEDEmel</b>, løg, salt",
    "vand, salt, hve\u00addemel, sukker",  # a soft hyphen inside the word
    "vand, salt, hvede-\nmel, sukker",
    "Vand, SOJABØNNER, HVEDE, salt.",
    "Majs, sukker, salt, BYGMALTEKSTRAKT",
    "vand, salt, maltekstrakt, sukker",
    "Kikærter, salt, betaglukan (HAVREfibre), olie",
    "vatten, socker, salt, vetemjöl",
    "water, sugar, salt, wheat flour",
    "Wasser, Zucker, Salz, Weizenmehl",
    "vand, salt, rugsigtemel, olie",
    "vand, salt, perlebyg, olie",
    "vand, salt, kruskakli af hvede, olie",
    "Vand, salt, sukker. Indeholder gluten.",
    "Vand, salt, sukker. Ikke glutenfri.",
    # a real ingredient after a warning
    "Vand, salt, sukker. Kan indeholde spor af nødder. HVEDEMEL.",
]
CLEAN = [
    STOCK,
    "Boghvedemel, vand, salt, sukker",
    "bovetemjöl, vatten, salt, socker, bokhvete",
    "vand, sukker, maltodextrin, maltitol, salt",
    "vand, frugt, brugt salt, rugeæg, sukker, peber",
    "fløde, sukker, stabilisatorer (guargummi, johannesbrødkernemel), salt",
    "Vand, sukker, salt. Fri for <b>mælk</b> og <b>gluten</b>.",
    "Pærer (60%), ærter (30%), broccoli (10%). Indeholder ikke gluten.",
    "48 % kakaomasse, sukker, kakaosmør. Kan indeholde spor af <b>hvede</b>, <b>byg</b> og mælk.",
    "Kartofler, solsikkeolie, salt. Kan indeholde hvede.",
]
UNSURE = [
    "85 % grisekød, vand, glutenfri hvedefibre, salt",
    "vand, glukosesirup (hvede), salt, sukker",
    "vand, sojasauce, sukker, salt",
    # no full stop: the warning and the list may have run together
    "Kan indeholde spor af nødder, hvedemel, salt, sukker",
]
UNREADABLE = [
    None,
    "",
    "   <br> ",
    12,
    "Se etiketten.",
    "En lækker bouillon til supper og saucer.",
    "Finthakket makrelfilet i tomatsauce.",
    "Kogt kyllingebryst, sammensat af stykker af kød, tilsat vand.",
    "Kogt, stegt og krydret kyllingebrystfilet.",
    "Vand, salt, sukker, krydderier (peber, løg",  # cut off
    "Vand, salt, sukker, krydderier...",
    "Vand, salt, sukker,",
    "Vand, salt, sukker, " * 2000,  # far too long: not read in part
]


@pytest.mark.parametrize("text", GLUTEN)
def test_a_gluten_grain_is_found(text):
    assert read(text).finding == Finding.GLUTEN


@pytest.mark.parametrize("text", CLEAN)
def test_a_whole_list_without_gluten(text):
    assert read(text).finding == Finding.CLEAN


@pytest.mark.parametrize("text", ["vand, mel, salt, sukker", "torsk 60 %, rasp, olie, salt"])
def test_a_vague_word_that_means_wheat_is_not_asked_about(text):
    assert read(text).finding == Finding.GLUTEN


@pytest.mark.parametrize(
    "text",
    [
        "rasp (majs), salt, olie",
        "glutenfri rasp, salt, olie",
        "mel* 64% (majs*, fuldkornsboghvede*), salt, vand",
        "mel från sorte bønner 70 %, rismel, salt",
        "ris mel, hvidløg, salt",
        "calcium 90 mg, flour 0,5 mg, natrium 36 mg",
    ],
)
def test_a_vague_word_that_says_of_what_is_not_wheat(text):
    assert read(text).finding != Finding.GLUTEN


@pytest.mark.parametrize(
    "text",
    ["zzzmasse, nougat", "bygmalt, hvedemalt", "csw - sødestoffer e951\ncsp - phenylalanin"],
)
def test_a_short_list_that_leaves_things_out_is_not_whole(text):
    assert read(text).finding != Finding.CLEAN


@pytest.mark.parametrize("text", ["Hummer (SKALDYR), salt", "xylitol, zzzsaft"])
def test_a_short_list_with_unknown_words_is_whole(text):
    assert read(text).finding == Finding.CLEAN


@pytest.mark.parametrize("text", UNSURE)
def test_what_cannot_be_settled_is_asked(text):
    assert read(text).finding == Finding.UNSURE


@pytest.mark.parametrize("text", UNREADABLE)
def test_no_whole_list_is_never_a_yes(text):
    assert read(text).finding == Finding.UNREADABLE


def test_markup_is_gone_from_what_the_app_shows():
    assert clean_text("skummet<b>MÆLK</b>,<br>salt &amp; <script>x</script>") == (
        "skummetMÆLK,\nsalt & x"
    )


def stock(text=None, name="Hønsebouillon", **more):
    return classify_product({"name": name, "declaration": text, **more})


def test_the_list_settles_an_uncertain_product():
    assert stock().status == "uncertain"
    good = stock(STOCK)
    assert good.status == "safe" and good.declared and "butikkens varedeklaration" in good.reason
    assert stock(BARLEY).status == "contains"
    assert stock("").status == stock("Vand, salt, krydderier (").status == "uncertain"


def test_the_list_catches_gluten_that_the_name_hides():
    assert stock(name="Kyllingebryst").status == "safe"
    assert stock("Kylling 80%, vand, hvedestivelse, salt", name="Kyllingebryst").status == (
        "contains"
    )


def test_a_clean_list_never_saves_a_name_with_gluten():
    assert stock("vand, salt, olie, sukker", name="Hvedemel").status == "contains"


def test_flour_and_groats_must_still_be_labelled():
    assert stock("100 % majsmel", name="Majsmel").status == "uncertain"
    assert stock("Boghvede, vand, salt", name="Boghvedeflager").status == "uncertain"
    assert stock("Majsmel", name="Majsmel", labels=["Glutenfri"]).status == "safe"
    assert stock("Majsstivelse", name="Maizena").status == "safe"
    assert stock("Majsstivelse. Kan indeholde spor af hvede.", name="Maizena").status == (
        "safe"  # traces are ignored
    )


@pytest.mark.parametrize(
    "word",
    ["krutoner", "paneringsmel", "øllebrød", "matzo", "surdejspulver", "udonnudler", "filodej",
     "fuldkornsmel", "tvebakker", "crackers", "penne", "lagkagebunde", "småkager", "hvidtøl"],
)  # fmt: skip
def test_a_food_mostly_made_of_wheat_in_the_list_is_never_bought_unasked(word):
    text = f"Vand, svinekød 40%, {word}, løg, salt, peber, rapsolie."
    assert stock(text, name="Gryde").status in ("uncertain", "contains")
    assert stock(text.replace(word, "tritikale"), name="Gryde").status == "contains"


def test_a_slip_of_the_keyboard_does_not_hide_the_wheat():
    pops = "HVEDMEL (72%), sukker, chokoladepulver, glukosesirup, salt, naturlig aroma."
    assert stock(pops, name="Coco Pops Chocos").status == "contains"
    for word in ("hvdemel", "vedemel", "hveedmel", "rugmle", "bygmlat", "maltekstrat", "hevde"):
        text = f"Vand, svinekød 40%, {word}, løg, salt, peber, rapsolie."
        assert stock(text, name="Gryde").status != "safe", word
    for word in ("hvide bønner", "rismel", "boghvede", "saltekstrakt", "sojamel"):
        text = f"Vand, svinekød 40%, {word}, løg, salt, peber, rapsolie."
        assert stock(text, name="Gryde").status == "safe", word


@pytest.mark.parametrize(
    "name, text",
    [
        ("Usaltet smør", "Mælk, kultur"),
        ("Lurpak smør", "Mælk, mælkesyrekultur"),
        ("Tahin", "Sesamfrø"),
        ("Tahin m. salt", "99 % ristede uafskallede SESAMFRØ, 1 % salt"),
        ("Gryde", "Vand fra den jyske hede 80%, løg, salt, peber"),
        ("Mandelmel", "Mandler. Kan indeholde spor af hvede"),
        ("Chilipeber flager", "Chilipeber"),
        ("Natron", "Hævemiddel (E 500)"),
        ("Natron", "Natriumhydrogencarbonat (E500)"),
        ("Riskiks m. havsalt", "99,3% brune ris, havsalt"),
        ("Krymmel pink", "Sukker, kokosolie, sirup, E120"),
        ("Mild karry", "Gurkemeje, koriander, sennepsmel, fennikel"),
        ("Mayo", "Rapsolie 60%, vand, sojasauce (vand, sojabønne, salt, eddike), salt"),
    ],
)
def test_what_the_list_settles_is_not_asked_about(name, text):
    assert stock(text, name=name, category=None).status == "safe"


@pytest.mark.parametrize(
    "name, text",
    [
        ("Smør m. hvidløg", "Mælk"),
        ("Halehængt koldrøget laks", "FISK"),
        ("Rullesteg m. svesker", "Allergener: Ingen"),
        ("Rismel", "Ris 100%"),
        ("Gryde", "Vand 80%, mirin (ris, koji), salt, peber, løg"),
        ("Majsmel", "Majs. Kan indeholde spor af hvede"),
        ("Saltkiks", "Majsstivelse, salt, rapsolie"),
        ("Mayo", "Rapsolie 60%, vand, sojasauce, salt"),
        ("Mayo", "Rapsolie 60%, vand, sojasauce (vand, sojabønne, HVEDE, salt), salt"),
        ("Krymmel", "Sukker, kokosolie, hvedmel, E120"),
    ],
)
def test_what_the_list_does_not_settle_is_still_asked_about(name, text):
    assert stock(text, name=name, category=None).status != "safe"


def test_worcester_sauce_and_the_base_of_a_floedebolle_are_asked_about():
    text = "Tomatjuice 80%, {}, salt, peber, citronsyre."
    assert stock(text.format("worcestershire sauce"), name="Mixer").status == "uncertain"
    own = "worcestersauce (vand, spirituseddike, sukker, tamarind)"
    assert stock(text.format(own), name="Mixer").status == "safe"
    sweets = "Sukker, glukosesirup, kakaomasse 12%, æggehvide, vand. Kan indeholde korn."
    assert stock(sweets, name="Flødeboller").status != "safe"


@pytest.mark.parametrize(
    "word",
    [
        "marcipanbrød",
        "kokoskager",
        "johannesbrødkernemel",
        "risnudler",
        "glasnudler",
        "majskiks",
        "riskager",
        "majsmel",
    ],
)
def test_what_only_sounds_like_it_is_not_asked_about(word):
    text = f"Vand, svinekød 40%, {word}, løg, salt, peber, rapsolie."
    assert stock(text, name="Gryde").status == "safe"


def test_the_stores_mark():
    assert stock(labels=["Gluten fri"]).status == "safe"
    assert stock(labels=["Ikke glutenfri", "Øko"]).status == "uncertain"
    gf = {"name": "Glutenfri brød"}
    assert classify_product({**gf, "declaration": "vand, HVEDESTIVELSE, salt"}).status == "safe"
    against = classify_product({**gf, "declaration": "vand, HVEDEMEL, salt"})
    assert against.status == "uncertain" and "hvede" in against.reason


# Fetching -----------------------------------------------------------------------------------


NEMLIG = {
    "product": {
        "detailGeneral": "**Brand:** Amanda\n\n**Mærkninger:** Køl, Glutenfri, Discount",
        "detailDeclaration": [{"content": "Makrel 50%, vand, salt"}, {"content": None}],
    }
}
REMA = {"data": {"declaration": BARLEY, "labels": [{"name": "Gluten fri"}]}}
BILKA = {
    "results": [
        {
            "hits": [
                {
                    "objectID": "7",
                    "infos": [
                        {"code": "description", "items": [{"value": "Lækkert brød"}]},
                        {"code": "ingredients", "items": [{"value": "Vand, RUGMEL"}]},
                    ],
                }
            ]
        }
    ]
}


def test_reading_the_answers():
    assert from_nemlig(NEMLIG) == Declaration("Makrel 50%, vand, salt", True)
    assert from_rema(REMA).gluten_free and "indeholder byg" in from_rema(REMA).text
    assert from_bilka(BILKA) == {"7": Declaration("Vand, RUGMEL")}


class Web:
    """Plays the stores' addresses."""

    def __init__(self):
        self.asked = []
        self.status = 200

    def __call__(self, request):
        self.asked.append(request)
        if self.status != 200:
            return httpx.Response(self.status)
        if request.url.path == "/webapi/Token":
            return httpx.Response(200, json={"access_token": f"t{len(self.asked)}"})
        if "nemlig" in request.url.host:
            if request.headers["authorization"] == "Bearer t1":
                return httpx.Response(401)  # expired
            return httpx.Response(200, json=NEMLIG)
        return httpx.Response(200, json=REMA if "rema" in request.url.host else BILKA)


async def test_fetch_keeps_answers_and_sends_nothing_about_us(tmp_path):
    web = Web()
    path = tmp_path / "declarations.json"
    source = Declarations(path, transport=httpx.MockTransport(web))
    assert (await source.fetch("nemlig", ["5", "5", "../x", "5?a=b"]))["5"].gluten_free
    assert (await source.fetch("bilkatogo", ["7", "8"])) == {
        "7": Declaration("Vand, RUGMEL"),
        "8": Declaration(),
    }
    assert "5" in await source.fetch("rema1000", ["5"])
    pages = {r.url.path.rsplit("/", 1)[-1] for r in web.asked if r.method == "GET"}
    assert pages == {"Token", "5"}  # only real product numbers are asked for
    assert not any("cookie" in r.headers for r in web.asked)
    before = len(web.asked)
    again = Declarations(path, transport=httpx.MockTransport(web))
    assert (await again.fetch("nemlig", ["5"]))["5"].text and len(web.asked) == before


async def test_a_store_that_fails_gives_nothing_and_is_left_alone(tmp_path):
    web = Web()
    web.status = 503
    source = Declarations(tmp_path / "d.json", transport=httpx.MockTransport(web))
    assert await source.fetch("rema1000", ["1"]) == {}
    before = len(web.asked)
    assert await source.fetch("rema1000", ["2"]) == {} and len(web.asked) == before
    web.status = 200
    assert await source.fetch("ukendt", ["1"]) == {}


async def test_an_unknown_answer_is_not_used(tmp_path):
    odd = httpx.MockTransport(lambda r: httpx.Response(200, json={"data": "nyt format"}))
    source = Declarations(tmp_path / "d.json", transport=odd)
    assert await source.fetch("rema1000", ["1"]) == {}


# Choosing -----------------------------------------------------------------------------------


class Lists:
    def __init__(self, **texts):
        self.texts = texts
        self.asked = []

    async def fetch(self, store, ids):
        self.asked += ids
        return {i: Declaration(self.texts[f"p{i}"]) for i in ids if f"p{i}" in self.texts}


async def chosen(raw, source, profile=None):
    profile = profile or Profile()
    await basket.read_lists(source, raw, profile)
    return basket.analyse(raw, profile).stores[0].lines[0]


async def test_the_app_moves_on_to_a_product_without_gluten():
    raw = raw_quote(
        [line("bouillon 1 stk", *(cand(str(n), "Bouillon", f"{n}0.00") for n in range(1, 8)))]
    )
    source = Lists(p1=BARLEY, p2=BARLEY, p3="", p4=BARLEY, p5=BARLEY, p6=STOCK, p7=STOCK)
    ln = await chosen(raw, source)
    assert ln.status == "ok" and ln.product.id == "6" and ln.gluten.declared
    assert "sheafedt" in ln.product.declaration
    assert all(a.id not in "1245" for a in ln.alternatives)


async def test_the_packs_own_mark_comes_before_a_list_on_a_website():
    raw = raw_quote([line("bouillon 1 stk", {**cand("1", "Bouillon", "10.00"), "declaration": STOCK},
                          cand("3", "Bouillon", "30.00", size="60 g / glutenfri"))])  # fmt: skip
    assert (await chosen(raw, Lists())).product.id == "3"


async def test_no_answer_still_asks_for_the_label():
    raw = raw_quote([line("bouillon 1 stk", cand("1", "Bouillon", "10.00"))])
    assert (await chosen(raw, Lists())).status == "tjek"


async def test_only_what_we_may_choose_is_looked_up():
    source = Lists(p1=STOCK)
    raw = raw_quote([
        line("kartofler 1 stk", cand("5", "Kartofler", "9.00", category="Frugt & grønt")),
        line("bouillon 1 stk", cand("1", "Bouillon", "10.00")),
        line("pasta 1 stk", cand("6", "Spaghetti", "8.00")),
        line("leverpostej 1 stk", cand("9", "Leverpostej", "8.00")),
    ])  # fmt: skip
    own = ApprovedProduct(store="nemlig", product_id="9", name="Leverpostej")
    await basket.read_lists(source, raw, Profile(approved_products=[own]))
    assert source.asked == ["1", "9"]  # also the approved one: recipes change


async def test_saved_prices_keep_their_proof():
    raw = raw_quote([line("bouillon 1 stk", cand("1", "Bouillon", "10.00"))])
    await basket.read_lists(Lists(p1=STOCK), raw, Profile())
    saved = basket.analyse(raw, Profile()).model_copy(update={"check": basket.CHECK})
    saved = basket.Comparison.model_validate_json(saved.model_dump_json())
    assert not basket.rules_changed(saved, Profile())
    assert basket.rules_changed(saved.model_copy(update={"check": 0}), Profile())


def shelf(*products):
    class Shop:
        async def call(self, tool, arguments):
            return {s: [dict(p) for p in products] for s in arguments["stores"]}

    return Shop()


def good(pid, name="Ketchup", price="10.00"):
    return {"id": pid, "name": name, "price": price, "size": "500 g", "available": True}


async def test_groceries_and_search_read_the_lists_too():
    shop = shelf(good("1"), good("2", price="20.00"), good("3", price="30.00"))
    source = Lists(p1="tomat, HVEDEMEL, salt", p2="tomat, vand, sukker, salt")
    item = groceries.Grocery(name="Ketchup", query="ketchup")
    ln = (await groceries._find(shop, item, ["nemlig"], Profile(), source))["nemlig"]
    assert ln.status == "ok" and ln.product.id == "2" and ln.product.declaration
    found = await groceries.search(shop, "ketchup", ["nemlig"], Profile(), source)
    assert found.hidden == 1
    assert {p.id: p.gluten.status for p in found.products} == {"2": "safe", "3": "uncertain"}


async def test_their_own_choice_is_not_swapped_but_stopped():
    shop = shelf(good("1"), good("2"))
    pin = groceries.Pin(id="1", name="Ketchup")
    item = groceries.Grocery(name="Ketchup", query="ketchup", pins={"nemlig": pin})
    source = Lists(p1="tomat, HVEDEMEL, salt", p2="tomat, vand, sukker, salt")
    ln = (await groceries._find(shop, item, ["nemlig"], Profile(), source))["nemlig"]
    assert ln.status == "ikke_glutenfri" and ln.product is None and "hvede" in ln.note


def test_the_file_survives_nonsense(tmp_path):
    path = tmp_path / "d.json"
    path.write_text(json.dumps({"nemlig:1": ["x"], "nemlig:2": [1, "a", True]}))
    assert list(Declarations(path)._kept) == ["nemlig:2"]
