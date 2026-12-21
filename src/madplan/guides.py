"""Longer guidance for each step of our recipes, shown when a step is tapped open in the app.

One guide per step, in the same order as ``Recipe.steps``. The short step stays the default, so
the recipe is easy to scan. A guide has one part per line, and each line starts with an icon that
says what the part is (the app shows the icon and a heading):

    🔪 how to do it    👀 what to look for    💡 tip    🧊 storing    🌾 gluten    🔥 reheating

``LEFTOVERS`` says how to keep and reheat a dish that is cooked double for the next day.

``tests/test_recipes.py`` checks that every recipe with steps has exactly one guide per step.
"""

from __future__ import annotations

GUIDE_ICONS = {
    "🔪": "Sådan gør du",
    "👀": "Se efter",
    "💡": "Tip",
    "🧊": "Opbevaring",
    "🌾": "Gluten",
    "🔥": "Opvarmning",
}

GUIDES: dict[str, list[str]] = {
    "ovnlaks-kartofler-broccoli": [
        (
            "🔪 Skrub kartoflerne, så skrællen kan blive på, og skær dem i både på 2-3 cm. Vend dem i olie og salt.\n"
            "💡 Fordel dem i ét lag på en bageplade med bagepapir. Ligger de oven på hinanden, bliver de dampede i stedet for sprøde."
        ),
        (
            "🔪 Del broccolien i små buketter, så de er møre samtidig med laksen. Læg laksen med skindsiden nedad.\n"
            "👀 Laksen er færdig, når den lige akkurat skiller i flager, og midten er lyserød og saftig (ca. 55 °C). Tykke stykker kan tage 3-5 min mere."
        ),
        (
            "🔪 Klip eller hak dilden lige før servering, så den holder farven. Skær gulerødderne i stave, mens fisken bager.\n"
            "🧊 Rester af laks og kartofler holder 1-2 dage i køleskabet."
        ),
    ],
    "torsk-tomat-oliven-ris": [
        (
            "🔪 Skyl de brune ris, og kog dem i rigeligt letsaltet vand i 25-30 min. Hæld vandet fra, og lad dem dampe af under låg.\n"
            "🔪 Skær squash i tern. Svits løget ved middel varme i 4-5 min, før hvidløg og squash kommer i.\n"
            "💡 Hvidløg bliver bittert, hvis det brænder, så det skal først i til sidst."
        ),
        (
            "🔪 Læg torsken i ét lag oven på sovsen, så den bliver jævnt færdig.\n"
            "👀 Torsken er klar, når den er hvid hele vejen igennem og skiller i flager, når du trykker med en gaffel. Er den gennemsigtig i midten, så giv den 5 min mere."
        ),
        (
            "🔪 Vend spinaten i fadet lige inden servering. Den falder sammen på et øjeblik i den varme sovs og bevarer farven."
        ),
    ],
    "rejewok-risnudler": [
        (
            "🔪 Læg risnudlerne i varmt (ikke kogende) vand i 8-10 min, eller som posen siger. Skyl dem i koldt vand, så de ikke klistrer.\n"
            "👀 De skal være bøjelige, men stadig faste. De bliver færdige i wokken.\n"
            "💡 Skær grøntsagerne lige tynde, så de bliver færdige samtidig."
        ),
        (
            "🔪 Varm wokken eller en stor pande godt op med lidt olie. Steg ved høj varme, og rør hele tiden.\n"
            "👀 Grøntsagerne skal være sprøde. Rejerne skal kun varmes igennem i 1-2 min, ellers bliver de seje."
        ),
        (
            "🌾 Ikke al tamari er glutenfri: der skal stå glutenfri på flasken. Brug en ren wok og rene skeer, hvis der har været almindelig soja eller nudler i dem."
        ),
    ],
    "fisketacos-majstortilla": [
        (
            "🔪 Dup fisken tør med køkkenrulle, så den får en flot stegeskorpe. Steg den i lidt olie ved middelhøj varme 2-3 min på hver side, og vend den kun én gang.\n"
            "👀 Fisken er færdig, når den er hvid hele vejen igennem og skiller i flager.\n"
            "🌾 Tjek at den røgede paprika er ren paprika uden tilsætning."
        ),
        (
            "🔪 Snit kålen så fint som muligt, og vend den med limesaft og et nip salt 10 min før servering, så den bliver blød. Mos avocadoen med lidt lime og salt.\n"
            "💡 Et mandolinjern gør kålen tynd og sprød. Limen holder avocadoen grøn."
        ),
        (
            "🔪 Varm majstortillas 20-30 sek på hver side på en tør pande, og hold dem varme i et rent viskestykke. Kolde tortillas knækker.\n"
            "🌾 Der skal stå 100 % majs eller glutenfri på posen: nogle majstortillas har også hvedemel."
        ),
    ],
    "sej-rodfrugter": [
        (
            "🔪 Skræl rodfrugterne, og skær dem i lige store stykker på 2-3 cm, så de bliver møre samtidig. Vend dem i olie og salt, og vend det hele efter 15 min.\n"
            "💡 Rødbeder farver de andre: læg dem i deres egen ende af fadet."
        ),
        (
            "🔪 Læg fisken oven på rodfrugterne, og drys med salt.\n"
            "👀 Sej er færdig, når den er hvid og skiller i store flager. Tykke stykker kan tage 3-5 min mere."
        ),
        (
            "🔪 Hak persillen fint, også stilkene, som har meget smag. Rør den i creme fraiche med revet citronskal, lidt citronsaft, salt og peber.\n"
            "🌾 Sovsen er tyk i sig selv, så der skal ikke mel i."
        ),
    ],
    "chili-sin-carne": [
        (
            "🔪 Hak løg og peberfrugt i små tern. Svits løget i olie ved middel varme i 5 min, før peberfrugt, chili og spidskommen kommer i.\n"
            "👀 Løget skal være blødt og blankt. Krydderierne skal kun have 1 min, så de dufter, men ikke brænder."
        ),
        (
            "🔪 Skyl bønner og majs i en si. Læg låg på gryden, og rør af og til, så det ikke sætter sig.\n"
            "👀 Chilien er færdig, når den er tyk og saftig. Er den for tynd, så tag låget af de sidste 5 min.\n"
            "🌾 Brug rene krydderier: færdige krydderiblandinger kan have hvedemel."
        ),
        (
            "🔪 Yoghurten tager det stærke. Smag til med salt og evt. lidt limesaft.\n"
            "🧊 Chili smager endnu bedre dagen efter og kan fryses i portioner i op til 3 måneder."
        ),
    ],
    "dal-roede-linser": [
        (
            "🔪 Skyl linserne i en si, til vandet er klart, så bliver dalen ikke grumset. Riv gulerødderne groft.\n"
            "🔪 Svits løg og revet ingefær 3-4 min ved middel varme, og rør gurkemeje og spidskommen i det sidste minut."
        ),
        (
            "🔪 Lad det småkoge under låg, og rør jævnligt: røde linser sætter sig gerne i bunden.\n"
            "👀 Dalen er færdig, når linserne er faldet fra hinanden, og den er som en tyk grød. Er den for tyk, så kom lidt vand i."
        ),
        (
            "🔪 Kog risene imens: 1 del ris til 1,5 dele vand, låg på, 12 min ved svag varme og 10 min hvile.\n"
            "💡 Smag dalen til med salt og lidt citronsaft lige før servering."
        ),
    ],
    "kikaertecurry-spinat": [
        (
            "🔪 Skær blomkålen i små buketter, og skyl kikærterne. Svits løget 5 min, og rør garam masala i det sidste minut.\n"
            "👀 Curryen er klar, når blomkålen er mør, men stadig har lidt bid.\n"
            "🌾 Garam masala er normalt ren krydderiblanding, men tjek etiketten for hvede."
        ),
        (
            "🔪 Brune ris tager 25-30 min, så sæt dem over først. Spinaten skal kun lige falde sammen.\n"
            "💡 Smag til med salt og lidt citron."
        ),
    ],
    "tortilla-espanola": [
        (
            "🔪 Skær kartoflerne i tynde skiver, 2-3 mm. Steg dem langsomt med løget i rigelig olie ved middel varme i 15-20 min, under låg den første halvdel.\n"
            "👀 Kartoflerne skal være møre, ikke sprøde. Hæld overskydende olie fra."
        ),
        (
            "🔪 Pisk æggene med salt, og vend kartoflerne i. Hæld det på panden ved lav varme med låg på i 8-10 min.\n"
            "👀 Vend den, når kanten er fast og toppen næsten stivnet.\n"
            "💡 Læg en tallerken over panden, og vend det hele. Skub omeletten tilbage, og steg 3-4 min mere."
        ),
        (
            "🔪 Lad omeletten hvile 5 min, før den skæres, så sætter den sig.\n"
            "🧊 Til madpakken: skær stykker, når den er helt kold. Den holder 2 dage i køleskabet."
        ),
    ],
    "shakshuka": [
        (
            "🔪 Svits løg og peberfrugt i olie i 6-8 min, til de er bløde. Rør spidskommen i, og kog tomater og kikærter i 10 min.\n"
            "👀 Sovsen skal være tyk. Er den for tynd, flyder æggene ud."
        ),
        (
            "🔪 Lav fordybninger med en ske, og slå æggene ud én ad gangen.\n"
            "👀 Hviden skal være stivnet, mens blommen stadig er blød.\n"
            "💡 Vil I have faste blommer, så giv dem 3-4 min mere."
        ),
        (
            "🌾 Rist ikke det glutenfri brød i en brødrister, der bruges til almindeligt brød: krummerne smitter. Brug en brødrister kun til glutenfrit, en ristepose eller en ren pande."
        ),
    ],
    "groentsagslasagne-linser": [
        (
            "🔪 Riv squash og gulerødder groft, og svits dem med løget i 5 min. Tilsæt skyllede linser og tomater og et glas vand.\n"
            "👀 Sovsen skal være lidt tyndere end en kødsovs, fordi de glutenfri plader suger meget væde."
        ),
        (
            "🔪 Start og slut med sovs, så pladerne ligger i væde hele vejen rundt. Hytteosten giver cremethed i stedet for en hvid sovs med mel.\n"
            "💡 Glutenfri plader skal ikke forkoges, med mindre pakken siger det."
        ),
        (
            "🔪 Læg stanniol over de første 25 min, så toppen ikke bliver for mørk.\n"
            "👀 Lasagnen er færdig, når pladerne er møre (stik en kniv igennem) og osten er gylden. Lad den hvile 10 min før udskæring."
        ),
    ],
    "kyllingelaar-soede-kartofler": [
        (
            "🔪 Skræl de søde kartofler, og skær dem i tern på 3 cm. Skær rødløgene i både. Vend det hele med olie, paprika og salt, og læg kyllingen med skindsiden op, så skindet bliver sprødt.\n"
            "💡 Vask hænder og skærebræt efter rå kylling."
        ),
        (
            "👀 Kyllingen er færdig, når saften er klar og kødet er 75 °C inderst ved benet. De søde kartofler skal være bløde og gerne lidt karamelliserede i kanten."
        ),
        (
            "🔪 Skær agurk og æble i tern lige før servering, så æblet ikke bliver brunt. Dryp med lidt citron.\n"
            "🌾 Brug en dressing, I selv har rørt, eller en mærket glutenfri."
        ),
    ],
    "kylling-karry-ris": [
        (
            "🔪 Skær kyllingen i mundrette stykker, og steg dem 4-5 min ved høj varme, så de får farve. De bliver færdige i sovsen.\n"
            "🔪 Skær porrerne i ringe, og skyl dem grundigt for jord.\n"
            "💡 Karry brænder let: rør den rundt i 1 min ved middel varme."
        ),
        (
            "🔪 Kog sovsen ved svag varme uden låg, så den tykner. Er den for tynd, så giv den et par minutter mere.\n"
            "👀 Kyllingen er færdig, når den er hvid hele vejen igennem (75 °C).\n"
            "🌾 Skal sovsen være tykkere, så brug lidt maizena rørt op i koldt vand, aldrig hvedemel."
        ),
        (
            "🔪 Kog ærterne 2-3 min.\n"
            "🌾 Nogle karryblandinger har hvedemel som fyldstof. Køb en, hvor der står glutenfri, eller hvor der kun er krydderier på listen."
        ),
    ],
    "kyllingewok-ris": [
        (
            "🔪 Kog risene først: 1 del ris til 1,5 dele vand, låg på, 12 min ved svag varme og 10 min hvile. Skær kyllingen i tynde strimler mod fibrene, så den bliver mør.\n"
            "👀 Wok kyllingen ved høj varme i 3-4 min, til den er hvid hele vejen igennem."
        ),
        (
            "💡 Rist cashewnødderne på en tør pande, til de er gyldne, før du starter.\n"
            "👀 Grøntsagerne skal have 3-4 min ved høj varme og stadig være sprøde.\n"
            "🌾 Brug kun tamari mærket glutenfri, og en ren wok, hvis der har været almindelig soja i den."
        ),
    ],
    "kyllingesuppe-ris": [
        (
            "🔪 Skær gulerødder, porrer og bladselleri i skiver, og skyl porrerne godt. Læg kyllingen hel i gryden.\n"
            "💡 Kog op, og skru ned, så det kun lige simrer. Skum urenheder af overfladen."
        ),
        (
            "🔪 Riv kyllingen i trævler med to gafler.\n"
            "👀 Kyllingen er færdig, når den er hvid hele vejen igennem (75 °C). Risene skal være møre.\n"
            "💡 Risene suger suppe, så kom mere vand i, hvis den bliver for tyk."
        ),
        (
            "🔪 Drys med hakket persille, og smag til med salt og peber.\n"
            "🌾 Mange bouillonterninger har hvede eller byg (maltekstrakt). Køb en, hvor der står glutenfri."
        ),
    ],
    "pasta-koedsovs": [
        (
            "🔪 Brun kødet i en varm gryde i portioner, så det steger og ikke koger. Riv grøntsagerne fint, så forsvinder de i sovsen. Skyl linserne, og kom dem i med tomater og et glas vand.\n"
            "👀 Kødet skal være brunt hele vejen igennem, uden noget rødt."
        ),
        (
            "🔪 Kog pastaen i rigeligt vand med salt, og rør de første minutter, så den ikke klistrer.\n"
            "👀 Smag på den 1-2 min før tiden på posen: glutenfri pasta bliver let for blød.\n"
            "🌾 Brug en ren gryde og et rent dørslag, eller ét der kun bruges til glutenfrit."
        ),
        (
            "🔪 Riv parmesanen lige før servering. Ægte parmesan er naturligt glutenfri.\n"
            "🧊 Kødsovs kan fryses i portioner i op til 3 måneder."
        ),
    ],
    "hakkeboef-bloede-loeg": [
        (
            "🔪 Rør kødet med salt og peber, og form 4 flade bøffer, ca. 2 cm tykke. Steg dem på en varm pande 4-5 min på hver side.\n"
            "👀 Hakket kød skal være gennemstegt: 75 °C eller klar saft, ikke rød.\n"
            "🔪 Skær løgene i tynde skiver, og steg dem langsomt i smør i 10-15 min, til de er bløde og gyldne."
        ),
        (
            "🔪 Kog kartoflerne i 15-20 min. Ærter og gulerødder skal kun koge 3-5 min, så de beholder farve og bid.\n"
            "👀 Kartoflerne er klar, når en kniv glider let igennem."
        ),
        (
            "🔪 Kog panden af med 2-3 dl vand, og skrab stegeresterne løs. Pisk 1-2 spsk maizena rørt op i koldt vand i, og kog 1 min.\n"
            "🌾 Maizena er majsstivelse og glutenfri, men se efter glutenfri på pakken."
        ),
    ],
    "tacos-okse-boenner": [
        (
            "🔪 Brun kødet ved høj varme, og rør krydderierne i det sidste minut. Skyl bønnerne, vend dem i, og varm dem igennem.\n"
            "👀 Kødet skal være gennemstegt uden noget rødt.\n"
            "💡 Kom lidt vand i, så fyldet bliver saftigt."
        ),
        (
            "🌾 Færdige tacokrydderier og -sovse har ofte hvedemel som jævning. Det er nemmest at bruge spidskommen, paprika, lidt chili, hvidløg og salt. En færdig blanding skal være mærket glutenfri."
        ),
        (
            "🔪 Varm majstortillas 20-30 sek på hver side på en tør pande, så de er bløde og ikke knækker.\n"
            "🌾 Der skal stå 100 % majs eller glutenfri på posen. Revet ost har nogle gange stivelse mod klumper: se efter, at det ikke er hvedestivelse."
        ),
    ],
    "moerbrad-ovngroent": [
        (
            "🔪 Skær kartoflerne i både og grøntsagerne i store stykker. Vend det hele i olie, salt og hakket rosmarin, og fordel det i ét lag.\n"
            "💡 Broccoli kan komme i de sidste 15 min, så den ikke bliver for blød."
        ),
        (
            "🔪 Pil sener og hinder af mørbraden. Brun den hele vejen rundt på en varm pande i 4-5 min.\n"
            "👀 Den er færdig ved 65 °C i midten: brug et stegetermometer.\n"
            "💡 Lad den hvile 5 min under stanniol, før den skæres, så saften bliver i kødet."
        ),
    ],
    "risotto-svampe-aerter": [
        (
            "🔪 Hold bouillonen varm i en gryde ved siden af. Svits løget i smør, til det er blødt, og rør risene i, til de er blanke, ca. 1 min. Kom en slev bouillon i ad gangen, og rør, til den er suget op, før næste slev.\n"
            "👀 Risene skal være cremede med lidt bid i midten.\n"
            "🌾 Brug glutenfri bouillon."
        ),
        (
            "🔪 Steg svampene på en meget varm pande uden at røre for meget, så de får farve og ikke koger. Tag risottoen af varmen, og rør parmesan og en klat smør i.\n"
            "👀 Risottoen skal flyde lidt ud på tallerkenen. Er den for tyk, så kom lidt mere bouillon i."
        ),
    ],
    "bagt-kartoffel-hytteost": [
        (
            "🔪 Skrub kartoflerne, og prik dem med en gaffel, så de ikke revner. Bag dem direkte på risten eller på en plade.\n"
            "👀 De er færdige, når en kniv glider let igennem, og skrællen er sprød. Store kartofler kan tage længere tid."
        ),
        (
            "🔪 Riv gulerødder og æble groft, og snit kålen fint. Vend med lidt citron eller eddike og et nip salt, så det ikke bliver brunt.\n"
            "🧊 Råkosten kan laves dagen før."
        ),
        (
            "🔪 Skær et kryds i kartoflerne, og tryk dem op. Skyl bønnerne. Fyld med hytteost og bønner, og drys med klippet purløg, salt og peber."
        ),
    ],
    "frikadeller-kartoffelmel": [
        (
            "🔪 Riv løget fint, og rør det i kødet med salt og peber. Rør æg, mælk og kartoffelmel i, og ælt farsen, til den hænger sammen.\n"
            "👀 Farsen skal kunne holde formen på en ske. Er den for løs, så kom lidt mere kartoffelmel i.\n"
            "💡 Lad farsen hvile 15 min i køleskabet, så er den lettere at forme."
        ),
        (
            "🔪 Form frikadellerne med en ske, som du dypper i vand. Steg dem i smør og olie ved middel varme 5-6 min på hver side. Kog kartoflerne i 15-20 min.\n"
            "👀 Svinekød skal være gennemstegt: saften skal være klar. Kartoflerne er klar, når en kniv glider let igennem."
        ),
        (
            "🔪 Snit rødkålen meget fint, og ælt den med lidt salt, så den bliver blød. Skær appelsinerne i tern.\n"
            "🧊 Kolde frikadeller holder 2-3 dage i køleskabet."
        ),
    ],
}


# How to keep and reheat a dish cooked double, so the next day's dinner is leftovers.
_COOL = (
    "🧊 Lad resten køle af uden låg i højst en time, og sæt den så i køleskabet i en lukket boks."
)
LEFTOVERS_DEFAULT = (
    f"{_COOL} Den holder til i morgen.\n"
    "🔥 Varm resten helt igennem, til den damper (75 °C i midten), og varm den kun én gang.\n"
    "🌾 Brug en ren boks og rene skeer, så der ikke kommer krummer fra almindeligt brød i."
)
LEFTOVERS: dict[str, str] = {
    "ovnlaks-kartofler-broccoli": (
        f"{_COOL} Laks og kartofler holder 1-2 dage.\n"
        "🔥 Varm laks og kartofler i ovnen ved 150 °C i 10-15 min under stanniol, så laksen ikke "
        "tørrer ud. Laksen er også god kold i en salat.\n"
        "💡 Lav broccolien frisk, eller spis den kold: genopvarmet bliver den grå."
    ),
    "chili-sin-carne": (
        f"{_COOL} Chilien holder 3 dage og kan fryses.\n"
        "🔥 Varm den i en gryde ved middel varme under omrøring, til den bobler. Kom lidt vand i, "
        "hvis den er blevet tyk.\n"
        "💡 Kog nye ris, eller varm risene med et skvæt vand under låg."
    ),
    "dal-roede-linser": (
        f"{_COOL} Dalen holder 3 dage og kan fryses.\n"
        "🔥 Varm den i en gryde med et skvæt vand, og rør, til den bobler. Den tykner i "
        "køleskabet.\n"
        "💡 Ris skal køles hurtigt ned og varmes helt igennem, til de damper."
    ),
    "tortilla-espanola": (
        f"{_COOL} Omeletten holder 2 dage.\n"
        "🔥 Den er bedst kold eller lun: 10 min ved 150 °C i ovnen. Mikroovnen gør den gummiagtig.\n"
        "💡 Lav en ny frisk salat til."
    ),
    "groentsagslasagne-linser": (
        f"{_COOL} Lasagnen holder 3 dage og kan fryses i stykker.\n"
        "🔥 Varm den i ovnen ved 180 °C i 20-25 min under stanniol, og tag stanniolen af de "
        "sidste 5 min. Den skal være varm hele vejen igennem.\n"
        "💡 Skær stykkerne ud, mens lasagnen er kold, så holder de formen."
    ),
    "kylling-karry-ris": (
        f"{_COOL} Karryretten holder 2 dage.\n"
        "🔥 Varm sovsen i en gryde, til den bobler, og kyllingen er varm hele vejen igennem "
        "(75 °C). Kom et skvæt vand eller fløde i, hvis den er tyk.\n"
        "💡 Ris skal køles hurtigt ned og varmes helt igennem, til de damper."
    ),
    "kyllingesuppe-ris": (
        f"{_COOL} Suppen holder 2 dage og kan fryses uden ris.\n"
        "🔥 Varm suppen op, til den koger. Risene suger suppe natten over, så kom vand i.\n"
        "💡 Tilsæt frisk persille lige før servering."
    ),
    "pasta-koedsovs": (
        f"{_COOL} Kødsovsen holder 3 dage og kan fryses.\n"
        "🔥 Varm sovsen i en gryde, til den bobler. Kog ny glutenfri pasta: kogt glutenfri pasta "
        "bliver tør og smuldrer i køleskabet.\n"
        "🌾 Brug en ren gryde og et rent dørslag til den glutenfri pasta."
    ),
    "frikadeller-kartoffelmel": (
        f"{_COOL} Frikadellerne holder 3 dage.\n"
        "🔥 Varm dem på panden ved middel varme 3-4 min på hver side, eller i ovnen ved 180 °C i "
        "10 min. De er også gode kolde.\n"
        "💡 Lav en ny rødkålssalat eller kog nye kartofler, så smager det som en ny ret."
    ),
}
