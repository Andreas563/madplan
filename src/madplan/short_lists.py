"""Ingredient lists of one or two things: "Sukker og rørsukkersirup.", "Laks (Salmo salar), salt."

A long list shows by itself that it is one. A short text can also be a description, a list of
allergens or the start of something longer, so it is only believed when *every* word in it is known
here. An unknown word means that the label must be read, as before.

Left out on purpose, though the EU rules say that wheat in them must be named: starch without a
source, spices ("krydderier"), mixes, yeast extract, stock, flour and groats. In a long list they
stand next to other things that show the store wrote all of it. In a text of a few words they are
what a hurried text says instead of the list. New words must be whole words, and never one that can
be made with grain. Names of spirits are left out too: "Vodka" is what it is called, and not a list.
"""

from __future__ import annotations

import re
from collections.abc import Callable

# What the product can be made of.
_FOOD = frozenset(
    """
    sukker rørsukker roesukker rørsukkersirup sukkersirup sirup melasse ahornsirup
    agavesirup invertsukker invertsukkersirup glukosesirup glucosesirup glukose glucose
    dextrose fruktose kandis kokosblomstsukker palmesukker honning blomsterhonning
    akaciehonning erythritol stevia steviolglykosider sucralose sødestof sødestoffer salt
    havsalt stensalt himalayasalt sydesalt nacl natriumchlorid peber peberkorn rosépeber
    cayennepeber chilipeber chili chilipulver chiliflager paprika paprikapulver kanel
    kanelstænger kassia cassia kardemomme spidskommen kommen koriander korianderfrø
    gurkemeje gurkemejepulver ingefær nellike nelliker allehånde muskatnød muskatblomme
    stjerneanis anis fennikel fennikelfrø bukkehornsfrø bukkehornskløverfrø nigellafrø
    sennepsfrø sellerifrø sumak safran enebær laurbærblad laurbærblade laurbær oregano
    timian basilikum rosmarin merian estragon salvie persille dild purløg mynte pebermynte
    sar løvstikke ramsløg hvidløg hvidløgspulver løg løgpulver lakridsrod rålakrids tamarind
    vanilje vaniljestang vaniljestænger vaniljekorn vaniljepulver vaniljeekstrakt
    bourbonvaniljeekstrakt sesamfrø birkes hørfrø chiafrø hampefrø græskarkerner
    solsikkekerner pinjekerner mandler mandel mandelmel mandelflager mandelsplitter
    hasselnødder hasselnøddekerner valnødder valnøddekerner cashewnødder pistacienødder
    pekannødder paranødder jordnødder peanuts nødder kokos kokosmel kokosflager kokosmælk
    kokosekstrakt kokosnødekstrakt kokoschips kokosolie rosiner dadler figner svesker
    abrikoser tranebær gojibær solbær blåbær hindbær brombær jordbær kirsebær ribs hyben
    hibiscus æble æbler banan citronsaft limesaft appelsinsaft æblesaft æblejuice
    appelsinjuice tomatjuice tomatsaft druemost druesaft citronjuicekoncentrat
    citronsaftkoncentrat kaffe kaffebønner instantkaffe arabicakaffe robustakaffe arabica
    robusta te rooibos kamille kamillete jasminte verbena kakao kakaopulver kakaosmør
    kakaomasse mælk komælk gedemælk fåremælk sødmælk letmælk skummetmælk skummetmælkspulver
    sødmælkspulver mælkeprotein mælkeproteiner fløde smør smørfedt laktose æg æggeblommer
    æggehvider æggehvide æggeblomme olie rapsolie solsikkeolie olivenolie jomfruolivenolie
    sesamolie palmeolie palmefedt andefedt svinefedt eddike vineddike æbleeddike
    æblecidereddike balsamicoeddike rødvinseddike hvidvinseddike ris grødris sushiris
    jasminris basmatiris klisterris risene rismel majsmel majs majsstivelse
    kartoffelstivelse tapiokastivelse tapioka kartoffelmel linser belugalinser flækærter
    ærter kikærter bønner limabønner borlottibønner cannellinibønner sojabønner hestebønner
    butterbeans tomat tomater spinat feldsalat radicchio radicchiosalat frisée frisésalat
    grønlangkål jackfrugt bambusskud shiitake champignon champignons østershat laks ketalaks
    ørred regnbueørred torsk sej tun makrel sild rejer ansjoser jomfruhummer kulmule
    kyllingeinderfilet kylling kyllingebryst kyllingelever hønsekød kalvelever griselever
    torskelever oksekød kalvekød lammekød svinekød grisekød kød skinkekød skinke grisebryst
    brystflæsk kam kamfilet koteletter nakkekoteletter kyllingvinger dådyrfilet dådyrkølle
    citronsyre sødetabletter maltodextrin hasselnøddeflager friséesalat rucolasalat rucola
    tomatkoncentrat kamsteg stegeflæsk snabbkaffe spisskummen rosemarin peanøtter
    kanelstykker valle raps druer skovjordbær frugtsaftkoncentrater drue dadel
    krydderurtearoma hvidløgsaroma peberaroma ingefærsaft ingefærjuice ørredrogn matcha
    rosenblade lavendel tomatpulver bukkehornspulver fennikelpulver kakaoaroma
    appelsinaromaer appelsinskal citronskal lakridsekstrakt valmuefrø ribeye nakkefilet
    skinkeinderlår skinkeklump striploin laksefilet mørksej mørksejfilet ungkvæg kødkvæg
    natriumklorid kokosnød gæringseddike agavejuice agave gelatine bivoks carnaubavoks
    collagen gær bagegær tang limejuice sesamsmør sesampasta tahin sukkerkrystaller
    majskerner majskolber tykmælk ymer havsaltflager gurkemejerod lavendelblomme
    lavendelblomst rosevand trøffelaroma karamelaroma citronjuice pekannøddekerner
    pistaciekerner macadamianødder queenslandnødder kastanjer græskarfrø solsikkefrø
    rosenknopper kokosvand passionsfrugt grapefrugtjuice rødbedejuice kirsebærsaft
    lynghonning kaffeekstrakt kammusling kammuslinger blæksprutte sardiner ansjosfileter
    rødspætte kuller pighvar ørredfilet torskefilet sejfilet inderlår lammebov lammekrone
    lammekølle vildsvinekød hjortekød andebryst andebrystfilet andelår vagtel oksemørbrad
    kalvemørbrad entrecote krondyrfilet hummer fava natron natriumhydrogencarbonat
    natriumbikarbonat sesam sennepsmel sojabønneolie sojaolie majsolie vin grapes druebrændevin
    sukkerroer sukkerrør
    """.split()  # noqa: SIM905
)
# What it is for, where it is from and how it is treated.
_OTHER = frozenset(
    """
    og af i fra med til er samt heraf ca min eller der som pr mg g kg ml økologisk
    økologiske øko naturlig naturlige naturligt ren rene ægte ekstra jomfru sort sorte hvid
    hvide hvidt rød røde gul gule gult grøn grønne brun brune mørk lys hel hele halve
    halverede knust knuste stødt malet formalet formalede hakket hakkede revet tørret
    tørrede tørre soltørrede frysetørret frosset frosne dybfrosne fersk frisk friske rå
    rehydrerede ristet ristede mellemristet mørkristede afskallede uafskallede usaltede
    polerede poleret langkornede rundkornede parboiled fint groft raffineret uraffineret
    koldpresset koldpressede pasteuriseret pasteuriserede homogeniseret koncentreret
    vegetabilsk vegetabilske koffeinfri instant røget modne udbenet krogmodnet opdrættet
    skiver stykker tern ben skind koncentrat ekstrakt vand aroma aromaer røgaroma
    vaniljearoma bergamotaroma bergamottearoma citronaroma surhedsregulerende middel
    surhedsregulator antioxidant antioxidanter konserveringsmiddel konserveringsmidler
    konservering stabilisator emulgator antiklumpningsmiddel fortykningsmiddel
    geleringsmiddel overfladebehandlingsmiddel overfladebehandlingsmidler syre farve
    farvestof ascorbinsyre mælkesyre frugtpektin pektin citruspektin siliciumdioxid
    natriumnitrit kaliumnitrat jod kaliumjodid calciumkarbonat mælkesyrekultur
    mælkesyrekulturer yoghurtkultur yoghurtkulturer kefirkultur acidophiluskultur l
    starterkultur osteløbe mikrobiel laktaseenzym laktase sulfitter sulfit svovldioxid fedt
    fedtindhold under syreindhold skaldele kan forekomme rainforest alliance certificeret
    dansk danske eu ikke lande oprindelse norge danmark italien frankrig brasilien vietnam
    indien sydamerika mellemamerika afrika østafrika asien ceylon salmo salar oncorhynchus
    mykiss keta gadus morhua pollachius virens penaeus vannamei anvendt færdigvare færdigt
    produkt egen svær optøet collagen kødproteinforholdet gris vilde central information
    yderligere på ra org kaliumdisulfit variabelt mængdeforhold bornholmsk filtreret
    filtrerede blandet granuleret intet andet end udelukkende bedste bedst kvalitet udvundet
    direkte ved mekaniske processer lemon bergamot tilsat kogt granulat dehydreret knækkede
    skåret bestående skum fairtrade syd mexico columbia etiopien indonesien kenya sverige
    skipjack katsuwonus pelamis nerka litopenaeus marzano san datterini flåede pillede
    glycerol calciumsalte fedtsyrer kaliumkarbonat kaliumsorbat natriumdisulfit lysozym piri
    supersweet løsfrosne rehydreret udstenede nordøstlige stillehav californiske thompson
    fremstillet valgt oprindelses certified dyrket trawl fanget afpudset strimler grisen
    kalv lam okse kylling uden ridset bourbon upasteuriseret uht behandlet syrnet kapsler
    ristningsgrad hævemiddel kaliumcarbonat
    ammoniumhydrogencarbonat konsistensmiddel rosa stærk fransk italiensk spansk rester
    nøddeskaller verum cinnamomum max klasse melanogrammus aeglefinus pleuronectes platessa
    merluccius hubbsi capensis thunnus albacares scomber scombrus scophthalmus maximus
    pecten placopecten magellanicus dosidicus gigas nephrops norvegicus clupea harengus
    sardina pilchardus engraulis encrasicolus kisutch gorbuscha kultur kulturer
    mælkekultur jasmin arom bergamotsmag amerikansk grape brandy gum arabic tartaric acid
    sulfites gummi arabicum vinsyre
    """.split()  # noqa: SIM905
)
# The allergens. A text with nothing else can be the store's allergen line, not its list.
_ALLERGEN = frozenset(
    """
    mælk laktose æg fisk selleri sennep sennepsfrø sesam sesamfrø nødder mandler mandel
    hasselnødder valnødder cashewnødder pekannødder paranødder pistacienødder jordnødder
    peanuts sojabønner sulfitter sulfit svovldioxid rejer
    """.split()  # noqa: SIM905
)
_WORDS = re.compile(r"[^\W\d_]+")
_NUMBER = re.compile(
    r"\be\s?(?!14)\d{3,4}(?:\s?[a-f]\b)?(?:\s?\(?i{1,3}\)?)?"  # E 14xx is starch
    r"|\d[\d.,]*\s*(?:%|(?:mg|g|kg|ml|cl)\b)?"
)
# "Indeholder mælk": what the law asks for, but not what the product is made of.
_ALLERGEN_LINE = re.compile(
    r"^\s*(?:kan\s+)?(?:indeholde\w*(?!\s*:?\s*100\s*%)|allergen\w*)", re.MULTILINE
)
_CONTAINS_NOTE = re.compile(r"\(\s*(?:indeholder\s+)?(?:mælk|fisk|sulfit\w*|soja|æg|nødder)\s*\)")
_ALL_OF_IT = re.compile(r"^\s*indeholder\s*:?\s*(?=100\s*%)", re.MULTILINE)


def understood(text: str, known: Callable[[str], bool]) -> bool:
    """Whether every word is a known ingredient or tells about one. ``known``: other words that are
    plain food (the gluten check's own)."""
    if _ALLERGEN_LINE.search(text):
        return False
    text = re.sub(r"\be\s?500\b", " natron ", text)  # "Hævemiddel (E 500)"
    text = _NUMBER.sub(" ", _CONTAINS_NOTE.sub(" ", _ALL_OF_IT.sub("", text)))
    words = _WORDS.findall(text)
    return any(w in _FOOD or known(w) for w in words) and all(
        w in _FOOD or w in _OTHER or known(w) for w in words
    )


_SULFITES = re.compile(r"indeholder|sulfit\w*|svovldioxid|allergen\w*|og|e\s?22[0-8]|\W+")
_STRENGTH = re.compile(r"(\d{1,2})(?:[.,]\d+)?\s*%")


# Mixed with something else, or with so little alcohol that the whole list must be there.
_NOT_WINE = re.compile(
    r"spritz|cocktail|drink|likør|bitter|aperitif|aperit|\bmix|shake|sangria|cider|gløgg|\bøl\b|bryg|"
    r"alkoholfri|uden alkohol|\bzero\b|\b0[.,]0|\b0(?:[.,]\d)?\s*%|\bfree\b|saft|sirup|juice|tonic|gave|æske|\bsæt\b"
)


def wine_with_sulfites(declaration: str, name: str, shelf: str) -> bool:
    """Wine has no list of ingredients: drinks over 1.2 % need none, but every allergen must be
    named (EU 1169/2011, articles 16 and 21). So "Indeholder sulfitter" is all there is to say.

    Only wine: by its shelf, or by a strength that beer, cider and mixed drinks do not have."""
    text = declaration.lower()
    if "sulfit" not in text and "svovldioxid" not in text or _SULFITES.sub("", text):
        return False
    if _NOT_WINE.search(f"{name} {shelf.split('>')[-1]}"):
        return False
    strong = any(11 <= int(m) <= 22 for m in _STRENGTH.findall(name))
    return strong or bool(re.search(r"^vin og spiritus$|drikkevarer > vin\b", shelf))


def only_allergens(text: str) -> bool:
    words = [w for w in _WORDS.findall(_NUMBER.sub(" ", text)) if w not in _OTHER or w in _ALLERGEN]
    return bool(words) and all(w in _ALLERGEN for w in words)
