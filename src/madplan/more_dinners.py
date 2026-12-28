"""More dinners, so a month can go by without a repeat. Plain data: ``recipes.py`` builds them.

An ingredient is (name, amount, unit, group) and, when they differ, what to shop for. With
``None`` as the shopping name it is something most households have (spices, oil). A step is
(short step, guidance); see ``guides.py`` for what the icons mean.
"""

from __future__ import annotations

from typing import Any

OLIE = ("olivenolie", 30, "ml", "fedt", None)
HVIDLOEG = ("hvidløg", 2, "stk", "smag")
INGEFAER = ("ingefær", 30, "g", "smag")
TAMARI = ("tamari (glutenfri soja)", 60, "ml", "smag", "tamari glutenfri")
KARRY = ("karry (ren krydderiblanding)", 10, "g", "smag", None)
BOUILLON = ("glutenfri bouillon", 1, "stk", "smag")
TOMATER = ("hakkede tomater", 800, "g", "grønt")

MORE_DINNERS: list[dict[str, Any]] = [
    # Fish ------------------------------------------------------------------------------------
    {
        "id": "laks-ingefaer-ris",
        "name": "Laks med ingefær, tamari og brune ris",
        "minutes": 35,
        "protein": "fisk",
        "kind": ("asiatisk", "ovnret", "ris"),
        "tags": ["fisk", "asiatisk", "nem"],
        "leftovers_ok": True,
        "ingredients": [
            ("laksefilet", 500, "g", "fisk"),
            ("brune ris", 300, "g", "fuldkorn"),
            ("sugarsnaps", 200, "g", "grønt", "sukkerærter"),
            ("gulerødder", 400, "g", "grønt"),
            ("agurk", 1, "stk", "grønt"),
            TAMARI,
            INGEFAER,
            ("lime", 1, "stk", "frugt"),
        ],
        "steps": [
            (
                "Kog de brune ris. Tænd ovnen på 200 °C.",
                "🔪 Skyl risene, og kog dem i rigeligt vand i 25-30 min. Hæld vandet fra, og lad dem dampe af under låg.\n💡 Start med risene: resten tager kortere tid.",
            ),
            (
                "Rør tamari med revet ingefær og limesaft, hæld det over laksen, og bag den 12-15 min.",
                "👀 Laksen er færdig, når den lige skiller i flager og stadig er saftig i midten.\n💡 Gem lidt af marinaden, før den rører den rå fisk, og hæld den over risene.",
            ),
            (
                "Damp sugarsnaps og gulerødder i 3 min. Server med agurk i skiver.",
                "🔪 Skær gulerødderne i tynde skiver, så de er møre samtidig med sugarsnaps.\n👀 Grøntsagerne skal stadig være sprøde og have en klar farve.",
            ),
        ],
    },
    {
        "id": "torsk-karry-kokos",
        "name": "Torsk i karry og kokos med ris",
        "minutes": 30,
        "protein": "fisk",
        "kind": ("indisk", "gryderet", "ris"),
        "tags": ["fisk", "indisk", "hurtig"],
        "ingredients": [
            ("torskefilet", 600, "g", "fisk"),
            ("ris", 300, "g", "stivelse", "basmati ris"),
            ("kokosmælk", 400, "ml", "fedt"),
            ("løg", 2, "stk", "grønt"),
            ("peberfrugt", 2, "stk", "grønt"),
            ("spinat", 200, "g", "grønt", "babyspinat"),
            HVIDLOEG,
            INGEFAER,
            KARRY,
            OLIE,
            ("lime", 1, "stk", "frugt"),
        ],
        "steps": [
            (
                "Kog risene. Svits løg, hvidløg, ingefær og karry i olie.",
                "🔪 Svits løget ved middel varme i 5 min, før karryen kommer i, og lad den stege med i 1 min.\n💡 Karry smager stærkere, når den bliver varmet i olie, men den må ikke blive mørk.",
            ),
            (
                "Kom peberfrugt og kokosmælk i, og lad det simre 8 min.",
                "🔪 Skær peberfrugten i strimler på en halv cm.\n👀 Sovsen skal boble svagt og blive lidt tykkere.",
            ),
            (
                "Læg torsken i tern i sovsen, og lad den trække 5 min. Vend spinat i, og smag til med lime.",
                "🔪 Skær torsken i store tern på ca. 4 cm, og rør forsigtigt, så de ikke går i stykker.\n👀 Fisken er klar, når den er hvid hele vejen igennem.",
            ),
        ],
    },
    {
        "id": "fiskefrikadeller-kartofler",
        "name": "Fiskefrikadeller med kartofler og råkost",
        "minutes": 40,
        "protein": "fisk",
        "kind": ("dansk", "panderet", "kartofler"),
        "tags": ["fisk", "dansk", "børnevenlig"],
        "leftovers_ok": True,
        "ingredients": [
            ("sejfilet", 600, "g", "fisk"),
            ("kartofler", 1000, "g", "stivelse"),
            ("æg", 1, "stk", "æg"),
            ("løg", 1, "stk", "grønt"),
            ("kartoffelmel", 30, "g", "stivelse", None),
            ("gulerødder", 400, "g", "grønt"),
            ("spidskål", 0.5, "stk", "grønt"),
            ("citron", 1, "stk", "frugt"),
            ("dild", 1, "stk", "smag"),
            OLIE,
        ],
        "steps": [
            (
                "Kog kartoflerne. Blend fisken groft med æg, løg, kartoffelmel, dild og salt.",
                "🔪 Kør kun kort på blenderen, så farsen har lidt bid. Uden blender kan fisken hakkes fint med en kniv.\n💡 Kom saltet i først: det får farsen til at hænge sammen.",
            ),
            (
                "Form farsen med en ske, og steg frikadellerne i olie ca. 4 min på hver side.",
                "👀 De er færdige, når de er gyldne og faste, når du trykker på dem.\n🌾 Kartoffelmel holder sammen på farsen, så der skal hverken mel eller rasp i.",
            ),
            (
                "Riv gulerod og kål, og vend det med citronsaft. Server til.",
                "🔪 Riv gulerødderne groft, og snit kålen så tyndt som muligt.\n🧊 Kolde fiskefrikadeller holder 2 dage og er gode i madpakken.",
            ),
        ],
    },
    {
        "id": "pasta-laks-spinat",
        "name": "Glutenfri pasta med laks, spinat og citron",
        "minutes": 25,
        "protein": "fisk",
        "kind": ("italiensk", "pastaret", "pasta"),
        "tags": ["fisk", "italiensk", "hurtig", "børnevenlig"],
        "ingredients": [
            ("laksefilet", 400, "g", "fisk"),
            ("glutenfri pasta", 400, "g", "stivelse"),
            ("spinat", 200, "g", "grønt", "babyspinat"),
            ("ærter", 300, "g", "grønt"),
            ("squash", 1, "stk", "grønt"),
            HVIDLOEG,
            ("madlavningsfløde 9%", 250, "ml", "mejeri"),
            ("citron", 1, "stk", "frugt"),
            OLIE,
        ],
        "steps": [
            (
                "Kog pastaen i en ren gryde med friskt vand.",
                "🔪 Brug rigeligt vand, og rør i starten, for glutenfri pasta klistrer let.\n👀 Smag på den 2 min før tid: den går hurtigt fra fast til blød.\n🌾 Brug ikke vand eller dørslag, der har været brugt til almindelig pasta.",
            ),
            (
                "Steg laks i tern 3 min, og tag dem op. Svits squash og hvidløg.",
                "🔪 Skær laksen i tern på 2-3 cm, og lad dem ligge stille på panden, så de får farve.\n💡 Laksen bliver færdig i sovsen til sidst, så den må gerne være lidt rå i midten.",
            ),
            (
                "Kom fløde, ærter og spinat i. Vend pasta og laks i, og smag til med citron.",
                "💡 Gem en kop af pastavandet, og kom lidt i, hvis sovsen er for tyk.\n👀 Den er klar, når spinaten er faldet sammen, og laksen skiller i flager.",
            ),
        ],
    },
    {
        "id": "rejer-tomat-feta",
        "name": "Græske rejer i tomat med feta og ris",
        "minutes": 30,
        "protein": "fisk",
        "kind": ("græsk", "gryderet", "ris"),
        "tags": ["fisk", "græsk", "hurtig"],
        "ingredients": [
            ("rejer", 400, "g", "fisk"),
            ("ris", 300, "g", "stivelse"),
            TOMATER,
            ("løg", 2, "stk", "grønt"),
            ("peberfrugt", 2, "stk", "grønt"),
            HVIDLOEG,
            ("feta", 150, "g", "mejeri"),
            ("persille", 1, "stk", "smag"),
            OLIE,
        ],
        "steps": [
            (
                "Kog risene. Svits løg, peberfrugt og hvidløg i olie.",
                "🔪 Hak løget fint, og skær peberfrugten i små tern.\n👀 Løget skal være blankt og blødt, ikke brunt. Det tager ca. 6 min ved middel varme.",
            ),
            (
                "Kom tomater i, og lad sovsen simre 12 min.",
                "👀 Sovsen er klar, når den er så tyk, at en ske efterlader et spor.\n💡 En knivspids sukker tager syren fra tomaterne.",
            ),
            (
                "Vend rejerne i 2-3 min, smuldr feta over, og drys med persille.",
                "🔪 Er rejerne frosne, så tø dem op i koldt vand, og dup dem tørre.\n👀 Rå rejer er færdige, når de er lyserøde og krummer. Kogte rejer skal kun varmes, ellers bliver de seje.",
            ),
        ],
    },
    {
        "id": "nicoise-tun",
        "name": "Fransk salat med tun, æg og kartofler",
        "minutes": 30,
        "protein": "fisk",
        "kind": ("fransk", "salat", "kartofler"),
        "tags": ["fisk", "fransk", "sommer", "nem"],
        "ingredients": [
            ("tun i vand", 370, "g", "fisk"),
            ("kartofler", 800, "g", "stivelse"),
            ("æg", 4, "stk", "æg"),
            ("grønne bønner", 400, "g", "grønt"),
            ("cherrytomater", 250, "g", "grønt"),
            ("salat", 1, "stk", "grønt", "hjertesalat"),
            ("sorte oliven", 100, "g", "fedt"),
            ("rødløg", 1, "stk", "grønt"),
            ("citron", 1, "stk", "frugt"),
            OLIE,
        ],
        "steps": [
            (
                "Kog kartoflerne møre, og kom de grønne bønner i de sidste 4 min. Kog æggene 8 min.",
                "🔪 Skær store kartofler over, så de er møre på 15 min.\n👀 Bønnerne skal stadig være sprøde. Skyl dem i koldt vand, så beholder de farven.",
            ),
            (
                "Rør olie, citronsaft, salt og peber sammen, og vend de lune kartofler i.",
                "💡 Lune kartofler suger dressingen, så vend dem i, før de bliver kolde.",
            ),
            (
                "Fordel salat, tomat, løg, oliven, tun og æg i både ovenpå.",
                "🔪 Hæld vandet fra tunen, og bræk den i store stykker.\n💡 Børn kan godt lide, når tingene ligger hver for sig på fadet, så alle kan vælge.",
            ),
        ],
    },
    # Meat-free -------------------------------------------------------------------------------
    {
        "id": "bagte-boenner-feta",
        "name": "Græske bønner bagt med tomat og feta",
        "minutes": 45,
        "protein": "bælgfrugter",
        "kind": ("græsk", "ovnret", "kartofler"),
        "tags": ["vegetar", "græsk", "billig"],
        "leftovers_ok": True,
        "ingredients": [
            ("hvide bønner", 480, "g", "bælgfrugter"),
            ("kartofler", 800, "g", "stivelse"),
            TOMATER,
            ("løg", 2, "stk", "grønt"),
            ("gulerødder", 300, "g", "grønt"),
            HVIDLOEG,
            ("feta", 150, "g", "mejeri"),
            ("persille", 1, "stk", "smag"),
            OLIE,
        ],
        "steps": [
            (
                "Tænd ovnen på 200 °C. Bag kartofler i små tern med olie og salt i 15 min.",
                "🔪 Skær kartoflerne i tern på 2 cm, så de når at blive møre.\n💡 Brug et stort fad: så er der plads til resten bagefter.",
            ),
            (
                "Svits løg, gulerod og hvidløg. Kom tomater i, og lad det simre 5 min.",
                "🔪 Skær gulerødderne i tynde skiver.\n👀 Løget skal være blødt, før tomaterne kommer i, for syren stopper det i at blive mørt.",
            ),
            (
                "Vend bønner og sovs i fadet, smuldr feta over, og bag 20 min. Drys med persille.",
                "🔪 Skyl bønnerne i en si, så de ikke gør sovsen melet.\n👀 Retten er klar, når den bobler i kanten, og fetaen er gylden.",
            ),
        ],
    },
    {
        "id": "halloumi-quinoasalat",
        "name": "Stegt halloumi med quinoasalat",
        "minutes": 30,
        "protein": "æg og mejeri",
        "kind": ("middelhav", "salat", "quinoa"),
        "tags": ["vegetar", "middelhav", "hurtig"],
        "ingredients": [
            ("halloumi", 400, "g", "mejeri"),
            ("quinoa", 300, "g", "fuldkorn"),
            ("kikærter", 240, "g", "bælgfrugter"),
            ("agurk", 1, "stk", "grønt"),
            ("cherrytomater", 250, "g", "grønt"),
            ("peberfrugt", 1, "stk", "grønt"),
            ("persille", 1, "stk", "smag"),
            ("citron", 1, "stk", "frugt"),
            OLIE,
        ],
        "steps": [
            (
                "Skyl quinoaen, og kog den i 15 min. Lad den køle lidt af.",
                "🔪 Skyl den grundigt i en fin si, ellers kan den smage bittert. Brug dobbelt så meget vand som quinoa.\n👀 Den er færdig, når den lille hvide ring slipper kernen.",
            ),
            (
                "Vend quinoa med kikærter, grønt, persille, citron og olie.",
                "🔪 Skær agurk og peberfrugt i små tern, så der er lidt af det hele i hver mundfuld.\n💡 Smag til med salt til sidst: osten er salt i sig selv.",
            ),
            (
                "Steg halloumi i skiver 2 min på hver side, og læg dem ovenpå.",
                "🔪 Dup osten tør, og steg den på en tør, varm pande.\n👀 Vend den, når den er gylden. Spis den med det samme, for den bliver gummiagtig, når den køler af.",
            ),
        ],
    },
    {
        "id": "quesadillas-boenner",
        "name": "Quesadillas med sorte bønner, majs og salat",
        "minutes": 25,
        "protein": "bælgfrugter",
        "kind": ("mexicansk", "panderet", "tortilla"),
        "tags": ["vegetar", "mexicansk", "hurtig", "børnevenlig"],
        "ingredients": [
            ("majstortillas", 12, "stk", "stivelse", "majstortillas glutenfri"),
            ("sorte bønner", 480, "g", "bælgfrugter"),
            ("majs", 300, "g", "grønt"),
            ("revet ost", 150, "g", "mejeri", "mozzarella"),
            ("tomater", 4, "stk", "grønt"),
            ("avocado", 2, "stk", "fedt"),
            ("salat", 1, "stk", "grønt", "icebergsalat"),
            ("lime", 1, "stk", "frugt"),
            ("spidskommen", 5, "g", "smag", None),
        ],
        "steps": [
            (
                "Mos bønnerne groft med spidskommen, salt og lidt limesaft. Vend majs i.",
                "🔪 Hæld væden fra, og mos med en gaffel. Halvdelen må gerne være hele.\n💡 Mosen holder sammen på fyldet, så det ikke falder ud.",
            ),
            (
                "Fordel fyld og ost på halvdelen af tortillaerne, og læg en tortilla på hver.",
                "🔪 Læg ost både under og over bønnerne: så limer den tortillaerne sammen.\n💡 Majstortillas knækker, når de er kolde. Varm dem 10 sekunder på panden først.",
            ),
            (
                "Steg dem 2-3 min på hver side på en tør pande. Server med tomat, avocado og salat.",
                "👀 De er klar, når osten er smeltet, og ydersiden er sprød.\n🔪 Skær dem i trekanter med en stor kniv eller en ren pizzaskærer.",
            ),
        ],
    },
    {
        "id": "stegte-ris-aeg",
        "name": "Stegte ris med æg, ærter og grønt",
        "minutes": 30,
        "protein": "æg og mejeri",
        "kind": ("asiatisk", "wok", "ris"),
        "tags": ["vegetar", "asiatisk", "billig", "børnevenlig"],
        "ingredients": [
            ("ris", 300, "g", "stivelse", "jasmin ris"),
            ("æg", 6, "stk", "æg"),
            ("ærter", 300, "g", "grønt"),
            ("gulerødder", 300, "g", "grønt"),
            ("spidskål", 0.5, "stk", "grønt"),
            ("forårsløg", 1, "stk", "grønt"),
            TAMARI,
            INGEFAER,
            HVIDLOEG,
            OLIE,
        ],
        "steps": [
            (
                "Kog risene, og bred dem ud på et fad, så de køler af.",
                "🧊 Kogte ris skal enten spises varme eller køles hurtigt ned. Lad dem ikke stå lunt i flere timer.\n💡 Kolde ris steger bedst, så kog dem gerne om morgenen, og sæt dem i køleskabet.",
            ),
            (
                "Steg æggene til røræg i en varm wok, og tag dem op.",
                "👀 Tag dem op, mens de stadig er lidt bløde. De får varme igen til sidst.",
            ),
            (
                "Svits grøntsager, ingefær og hvidløg 4 min. Kom ris og tamari i, og vend æg og forårsløg i.",
                "🔪 Skær gulerod og kål i tynde strimler.\n🔪 Lad risene ligge stille på panden et halvt minut ad gangen, så de bliver sprøde i stedet for klistrede.\n👀 Risene skal være rygende varme hele vejen igennem.",
            ),
        ],
    },
    {
        "id": "linsesuppe-gulerod",
        "name": "Linsesuppe med gulerod, kokos og citron",
        "minutes": 35,
        "protein": "bælgfrugter",
        "kind": ("mellemøstlig", "suppe", "linser"),
        "tags": ["vegetar", "mellemøstlig", "suppe", "billig"],
        "leftovers_ok": True,
        "ingredients": [
            ("røde linser", 300, "g", "bælgfrugter"),
            ("gulerødder", 600, "g", "grønt"),
            ("løg", 2, "stk", "grønt"),
            ("kokosmælk", 400, "ml", "fedt"),
            HVIDLOEG,
            INGEFAER,
            BOUILLON,
            ("citron", 1, "stk", "frugt"),
            ("spidskommen", 5, "g", "smag", None),
            ("yoghurt naturel", 200, "ml", "mejeri"),
            OLIE,
        ],
        "steps": [
            (
                "Svits løg, hvidløg, ingefær og spidskommen i olie.",
                "🔪 Brug en stor gryde, og rør i det i 5 min ved middel varme.\n👀 Krydderiet skal dufte, men ikke blive mørkt.",
            ),
            (
                "Kom gulerødder, linser, bouillon og 1,2 liter vand i, og kog 20 min.",
                "🔪 Skyl linserne, til vandet er klart. Skær gulerødderne i skiver på 1 cm.\n👀 Suppen er klar til at blende, når gulerødderne er helt møre.",
            ),
            (
                "Blend suppen med kokosmælk, og smag til med citron. Server med en klat yoghurt.",
                "💡 Er den for tyk, så kom lidt varmt vand i. Linserne suger, mens suppen står.\n🧊 Suppen holder 3 dage i køleskabet og kan fryses.",
            ),
        ],
    },
    {
        "id": "ratatouille-boenner-ris",
        "name": "Ratatouille med hvide bønner og brune ris",
        "minutes": 45,
        "protein": "bælgfrugter",
        "kind": ("fransk", "gryderet", "ris"),
        "tags": ["vegetar", "fransk", "billig"],
        "leftovers_ok": True,
        "ingredients": [
            ("aubergine", 1, "stk", "grønt"),
            ("squash", 1, "stk", "grønt"),
            ("peberfrugt", 2, "stk", "grønt"),
            ("løg", 2, "stk", "grønt"),
            TOMATER,
            HVIDLOEG,
            ("hvide bønner", 480, "g", "bælgfrugter"),
            ("brune ris", 300, "g", "fuldkorn"),
            ("timian", 1, "stk", "smag"),
            OLIE,
        ],
        "steps": [
            (
                "Kog de brune ris. Brun aubergine og squash i tern i olie.",
                "🔪 Steg i to omgange, så grøntsagerne bliver brune i stedet for at koge.\n👀 Auberginen skal være gylden og blød, ikke svampet.",
            ),
            (
                "Kom løg, peberfrugt og hvidløg i, og derefter tomater og timian. Lad det simre 20 min.",
                "🔪 Rib bladene af timianstilkene, eller læg hele stilke i, og fisk dem op til sidst.\n👀 Grøntsagerne skal være møre, men stadig hele.",
            ),
            (
                "Vend bønnerne i, varm dem igennem, og smag til.",
                "💡 En lille teskefuld eddike til sidst løfter smagen.\n🧊 Retten smager endnu bedre dagen efter og holder 3 dage.",
            ),
        ],
    },
    # Chicken ---------------------------------------------------------------------------------
    {
        "id": "burritobowl-kylling",
        "name": "Burritobowl med kylling, sorte bønner og ris",
        "minutes": 35,
        "protein": "fjerkræ",
        "kind": ("mexicansk", "skål", "ris"),
        "tags": ["kylling", "mexicansk", "børnevenlig"],
        "leftovers_ok": True,
        "ingredients": [
            ("kyllingebryst", 500, "g", "fjerkræ"),
            ("brune ris", 300, "g", "fuldkorn"),
            ("sorte bønner", 240, "g", "bælgfrugter"),
            ("majs", 300, "g", "grønt"),
            ("tomater", 4, "stk", "grønt"),
            ("avocado", 2, "stk", "fedt"),
            ("salat", 1, "stk", "grønt", "icebergsalat"),
            ("lime", 1, "stk", "frugt"),
            ("spidskommen", 5, "g", "smag", None),
            ("paprika", 5, "g", "smag", None),
            OLIE,
        ],
        "steps": [
            (
                "Kog de brune ris, og vend dem med limesaft.",
                "🔪 Kog risene i rigeligt vand i 25-30 min, og hæld vandet fra.\n💡 Limesaft og lidt salt gør en stor forskel for smagen.",
            ),
            (
                "Vend kylling i strimler med spidskommen, paprika og salt, og steg dem 6-8 min.",
                "🔪 Brug et særligt bræt og en særlig kniv til rå kylling, og vask hænder bagefter.\n👀 Kyllingen er færdig, når den er hvid hele vejen igennem, og saften er klar (75 °C).",
            ),
            (
                "Fordel ris, bønner, majs, grønt og kylling i skåle.",
                "🔪 Skyl bønnerne, og varm dem kort sammen med majsen.\n💡 Stil det hele frem hver for sig, så kan alle bygge deres egen skål.",
            ),
        ],
    },
    {
        "id": "graesk-kylling-tzatziki",
        "name": "Græsk kylling med citronkartofler og tzatziki",
        "minutes": 55,
        "protein": "fjerkræ",
        "kind": ("græsk", "ovnret", "kartofler"),
        "tags": ["kylling", "græsk", "weekend"],
        "leftovers_ok": True,
        "ingredients": [
            ("kyllingeoverlår", 800, "g", "fjerkræ"),
            ("kartofler", 1000, "g", "stivelse"),
            ("citron", 2, "stk", "frugt"),
            ("yoghurt naturel", 300, "ml", "mejeri"),
            ("agurk", 1, "stk", "grønt"),
            ("tomater", 4, "stk", "grønt"),
            ("rødløg", 1, "stk", "grønt"),
            HVIDLOEG,
            ("oregano", 5, "g", "smag", None),
            OLIE,
        ],
        "steps": [
            (
                "Tænd ovnen på 200 °C. Vend kartofler i både og kylling med olie, citron, oregano og salt.",
                "🔪 Læg kyllingen med skindet opad oven på kartoflerne, så saften drypper ned i dem.\n🌾 Oregano skal være ren og ikke en krydderiblanding.",
            ),
            (
                "Bag det 40-45 min.",
                "👀 Kyllingen er færdig, når saften er klar, og kødet slipper benet (75 °C).\n💡 Giv den 3 min grill til sidst, hvis skindet skal være sprødt.",
            ),
            (
                "Riv agurken, pres vandet ud, og rør den med yoghurt og hvidløg. Server med tomat og løg.",
                "🔪 Drys den revne agurk med salt, lad den stå 5 min, og pres den i en si.\n💡 Tzatzikien bliver bedre af at trække i køleskabet, mens kyllingen er i ovnen.",
            ),
        ],
    },
    {
        "id": "thai-kylling-kokos",
        "name": "Thaigryde med kylling, kokos og lime",
        "minutes": 30,
        "protein": "fjerkræ",
        "kind": ("thai", "gryderet", "ris"),
        "tags": ["kylling", "thai", "hurtig"],
        "leftovers_ok": True,
        "ingredients": [
            ("kyllingebryst", 500, "g", "fjerkræ"),
            ("ris", 300, "g", "stivelse", "jasmin ris"),
            ("kokosmælk", 400, "ml", "fedt"),
            ("peberfrugt", 2, "stk", "grønt"),
            ("broccoli", 1, "stk", "grønt"),
            ("forårsløg", 1, "stk", "grønt"),
            ("chili", 1, "stk", "smag"),
            INGEFAER,
            HVIDLOEG,
            ("lime", 2, "stk", "frugt"),
            TAMARI,
            OLIE,
        ],
        "steps": [
            (
                "Kog risene. Svits ingefær, hvidløg og chili i olie i 1 min.",
                "🔪 Hak det hele fint. Fjern kernerne i chilien, hvis børn skal spise med.\n👀 Det skal dufte, men ikke tage farve.",
            ),
            (
                "Steg kylling i strimler 4 min, og kom kokosmælk og tamari i.",
                "🔪 Skær kyllingen i tynde strimler på tværs af fibrene, så bliver den mør.\n🌾 Tamari er sojasovs uden hvede.",
            ),
            (
                "Kom broccoli og peberfrugt i, og lad det simre 6 min. Smag til med lime.",
                "👀 Grøntsagerne skal have bid, og kyllingen skal være hvid hele vejen igennem.\n💡 Kom først limesaften i, når gryden er taget af varmen, så smager den friskest.",
            ),
        ],
    },
    {
        "id": "kyllingefrikasse",
        "name": "Kyllingefrikassé med gulerødder og ærter",
        "minutes": 45,
        "protein": "fjerkræ",
        "kind": ("dansk", "gryderet", "kartofler"),
        "tags": ["kylling", "dansk", "klassiker", "børnevenlig"],
        "leftovers_ok": True,
        "ingredients": [
            ("kyllingebryst", 600, "g", "fjerkræ"),
            ("kartofler", 1000, "g", "stivelse"),
            ("gulerødder", 400, "g", "grønt"),
            ("ærter", 300, "g", "grønt"),
            ("porrer", 1, "stk", "grønt"),
            BOUILLON,
            ("mælk", 200, "ml", "mejeri", "letmælk"),
            ("majsstivelse", 25, "g", "stivelse", None),
            ("persille", 1, "stk", "smag"),
        ],
        "steps": [
            (
                "Kog kyllingen i 8 dl vand med bouillon i 15 min. Kog kartoflerne ved siden af.",
                "👀 Vandet skal kun lige simre, så bliver kyllingen saftig. Den er færdig ved 75 °C i midten.\n💡 Gem vandet: det bliver til sovsen.",
            ),
            (
                "Tag kyllingen op. Kog gulerod og porre i suppen i 6 min.",
                "🔪 Skær gulerødderne i skiver og porren i ringe. Skyl porren godt, for der er tit jord mellem lagene.",
            ),
            (
                "Rør majsstivelse ud i kold mælk, og jævn sovsen. Kom ærter og kylling i, og drys med persille.",
                "🔪 Hæld jævningen i lidt ad gangen under omrøring, og lad sovsen koge op.\n👀 Den er tyk nok, når den dækker bagsiden af en ske.\n🌾 Majsstivelse erstatter hvedemel i sovsen.",
            ),
        ],
    },
    {
        "id": "kyllingesalat-quinoa",
        "name": "Lun kyllingesalat med quinoa, avocado og appelsin",
        "minutes": 30,
        "protein": "fjerkræ",
        "kind": (None, "salat", "quinoa"),
        "tags": ["kylling", "salat", "hurtig"],
        "ingredients": [
            ("kyllingebryst", 500, "g", "fjerkræ"),
            ("quinoa", 300, "g", "fuldkorn"),
            ("spinat", 150, "g", "grønt", "babyspinat"),
            ("avocado", 2, "stk", "fedt"),
            ("appelsiner", 2, "stk", "frugt"),
            ("agurk", 1, "stk", "grønt"),
            ("cashewnødder", 75, "g", "fedt"),
            ("citron", 1, "stk", "frugt"),
            OLIE,
        ],
        "steps": [
            (
                "Skyl quinoaen, og kog den 15 min.",
                "🔪 Skyl den i en fin si, og kog den i dobbelt så meget vand.\n💡 Lad den dampe af uden låg i 5 min, så bliver den luftig.",
            ),
            (
                "Steg kyllingen hel 6-7 min på hver side, og lad den hvile, før du skærer den ud.",
                "👀 Kyllingen er færdig ved 75 °C i midten, når saften er klar.\n💡 Hviler den 5 min, bliver saften i kødet.",
            ),
            (
                "Vend quinoa med spinat, agurk, appelsin og citron. Læg avocado, kylling og nødder på.",
                "🔪 Skær skrællen af appelsinen med en kniv, og skær kødet i tern.\n💡 Hele nødder er farlige for små børn. Hak dem fint, eller lad dem være.",
            ),
        ],
    },
    # Red meat --------------------------------------------------------------------------------
    {
        "id": "boller-i-karry",
        "name": "Boller i karry med ris og gulerødder",
        "minutes": 50,
        "protein": "rødt kød",
        "kind": ("dansk", "gryderet", "ris"),
        "tags": ["svinekød", "dansk", "klassiker", "børnevenlig"],
        "leftovers_ok": True,
        "ingredients": [
            ("hakket svinekød 8-12%", 500, "g", "rødt kød"),
            ("ris", 300, "g", "stivelse"),
            ("æg", 1, "stk", "æg"),
            ("løg", 2, "stk", "grønt"),
            ("æbler", 2, "stk", "frugt"),
            ("gulerødder", 400, "g", "grønt"),
            ("mælk", 200, "ml", "mejeri", "letmælk"),
            BOUILLON,
            KARRY,
            ("kartoffelmel", 30, "g", "stivelse", None),
            ("majsstivelse", 25, "g", "stivelse", None),
            OLIE,
        ],
        "steps": [
            (
                "Rør kødet med æg, 1 revet løg, kartoffelmel, salt og peber. Form små boller, og kog dem 10 min i vand med bouillon.",
                "🔪 Form bollerne med en våd ske, så klistrer farsen ikke.\n👀 De er færdige, når de har flydt i overfladen i 5 min og er grå hele vejen igennem.\n🌾 Kartoffelmel holder sammen på farsen i stedet for hvedemel.",
            ),
            (
                "Svits karry, løg, æble og gulerod i olie. Kom 5 dl af suppen i, og kog 10 min.",
                "🔪 Skær æble og gulerod i små tern.\n💡 Lad karryen stege med i 1 min, før suppen kommer i: så smager den af mere.",
            ),
            (
                "Jævn sovsen med majsstivelse rørt ud i mælk, vend bollerne i, og server med ris.",
                "🔪 Rør stivelsen ud i kold mælk, og hæld den i under omrøring.\n👀 Lad sovsen koge op igen, så den tykner.",
            ),
        ],
    },
    {
        "id": "oksekoed-broccoli-wok",
        "name": "Oksekød i wok med broccoli og ris",
        "minutes": 25,
        "protein": "rødt kød",
        "kind": ("asiatisk", "wok", "ris"),
        "tags": ["oksekød", "asiatisk", "hurtig"],
        "ingredients": [
            ("oksekød i strimler", 400, "g", "rødt kød"),
            ("ris", 300, "g", "stivelse", "jasmin ris"),
            ("broccoli", 2, "stk", "grønt"),
            ("gulerødder", 300, "g", "grønt"),
            ("løg", 1, "stk", "grønt"),
            TAMARI,
            INGEFAER,
            HVIDLOEG,
            ("majsstivelse", 10, "g", "stivelse", None),
            OLIE,
        ],
        "steps": [
            (
                "Kog risene. Vend kødet med majsstivelse og halvdelen af tamarien.",
                "💡 Stivelsen gør kødet mørt og sovsen blank. Lad det trække, mens du skærer grøntsagerne.",
            ),
            (
                "Steg kødet i to omgange i en meget varm wok, 1-2 min, og tag det op.",
                "🔪 Er der for meget kød på panden, koger det i stedet for at stege.\n👀 Kødet skal have en brun skorpe, men må gerne være lyserødt indeni.",
            ),
            (
                "Svits broccoli, gulerod, løg, ingefær og hvidløg 4 min. Vend kød, resten af tamarien og et skvæt vand i.",
                "🔪 Del broccolien i små buketter, og skær stokken i tynde skiver. Den smager også godt.\n👀 Broccolien skal være klar grøn og sprød.",
            ),
        ],
    },
    {
        "id": "graeske-koedboller",
        "name": "Græske kødboller med ovnkartofler og tomatsalat",
        "minutes": 45,
        "protein": "rødt kød",
        "kind": ("græsk", "ovnret", "kartofler"),
        "tags": ["oksekød", "græsk", "børnevenlig"],
        "leftovers_ok": True,
        "ingredients": [
            ("hakket oksekød 8-12%", 500, "g", "rødt kød"),
            ("kartofler", 1000, "g", "stivelse"),
            ("æg", 1, "stk", "æg"),
            ("rødløg", 2, "stk", "grønt"),
            ("tomater", 4, "stk", "grønt"),
            ("agurk", 1, "stk", "grønt"),
            ("feta", 100, "g", "mejeri"),
            ("yoghurt naturel", 200, "ml", "mejeri"),
            HVIDLOEG,
            ("oregano", 5, "g", "smag", None),
            ("kartoffelmel", 15, "g", "stivelse", None),
            OLIE,
        ],
        "steps": [
            (
                "Tænd ovnen på 210 °C, og bag kartofler i både med olie og salt i 15 min.",
                "🔪 Skær kartoflerne i ens både, og bred dem ud i ét lag.\n💡 Lad der være plads på pladen til kødbollerne.",
            ),
            (
                "Rør kødet med æg, 1 revet løg, hvidløg, oregano, kartoffelmel og salt. Form boller, og bag dem med i 15-18 min.",
                "🔪 Form dem på størrelse med en valnød, så bliver de færdige samtidig.\n👀 Hakket kød skal være gennemstegt: der må ikke være lyserødt i midten (75 °C).",
            ),
            (
                "Vend tomat, agurk og løg med feta. Server med yoghurt.",
                "🔪 Skær løget i tynde ringe, og læg dem 5 min i koldt vand, hvis de er for skarpe.\n💡 Rør lidt hvidløg og salt i yoghurten, så er der sovs til.",
            ),
        ],
    },
    {
        "id": "gullasch-kartofler",
        "name": "Gullasch med peberfrugt og kartofler",
        "minutes": 90,
        "protein": "rødt kød",
        "kind": ("ungarsk", "gryderet", "kartofler"),
        "tags": ["oksekød", "ungarsk", "weekend", "klassiker"],
        "leftovers_ok": True,
        "ingredients": [
            ("oksekød i tern", 500, "g", "rødt kød"),
            ("kartofler", 800, "g", "stivelse"),
            ("løg", 3, "stk", "grønt"),
            ("peberfrugt", 3, "stk", "grønt"),
            ("gulerødder", 300, "g", "grønt"),
            ("hakkede tomater", 400, "g", "grønt"),
            BOUILLON,
            HVIDLOEG,
            ("paprika", 10, "g", "smag", None),
            OLIE,
        ],
        "steps": [
            (
                "Brun kødet i olie i to omgange. Svits løg, hvidløg og paprika.",
                "🔪 Dup kødet tørt først, så det bruner i stedet for at koge.\n💡 Tag gryden af varmen, når paprikaen kommer i. Den bliver bitter, hvis den brænder på.",
            ),
            (
                "Kom tomater, bouillon og 5 dl vand i, og lad det simre under låg i 45 min.",
                "👀 Der skal kun være små bobler. Koger det hårdt, bliver kødet sejt.\n💡 Retten passer sig selv, så brug tiden på noget andet.",
            ),
            (
                "Kom kartofler, gulerod og peberfrugt i, og lad det simre 25 min mere.",
                "🔪 Skær kartoflerne i tern på 2 cm.\n👀 Retten er færdig, når kødet kan deles med en gaffel, og kartoflerne er møre.\n🧊 Holder 3 dage i køleskabet og smager endnu bedre dagen efter.",
            ),
        ],
    },
    {
        "id": "kartoffelpizza",
        "name": "Kartoffelpizza med rosmarin",
        "minutes": 40,
        "protein": "æg og mejeri",
        "tags": ["vegetar", "italiensk", "børnevenlig"],
        "kind": ("italiensk", "ovnret", "kartofler"),
        "ingredients": [
            ("glutenfri pizzadej", 800, "g", "stivelse"),
            ("kartofler", 500, "g", "stivelse"),
            ("creme fraiche 9%", 200, "ml", "mejeri"),
            ("mozzarella", 250, "g", "mejeri"),
            ("hvidløg", 1, "stk", "smag"),
            ("rosmarin", 1, "stk", "smag"),
            ("olivenolie", 30, "ml", "fedt", None),
            ("salatblanding", 200, "g", "grønt", "salatmix"),
        ],
        "steps": [
            (
                "Skær kartoflerne i papirtynde skiver, vend dem med lidt salt, og lad dem trække i 10 min.",
                "🔪 Brug et mandolinjern eller en ostehøvl. Skiverne skal være 1-2 mm.\n💡 Saltet trækker vand ud. Pres det fra bagefter, så bliver pizzaen sprød.",
            ),
            (
                "Tryk dejen ud på bagepapir. Rør creme fraiche med presset hvidløg, og smør det på.",
                "💡 Glutenfri dej er klistret. Fugt hænderne med vand i stedet for at komme mel på.\n🌾 Brug et rent bagepapir og en ren pizzaskærer, hvis andre også får pizza med gluten.",
            ),
            (
                "Læg mozzarella og kartofler på, drys med rosmarin, og bag ved 250 °C i 12-15 min.",
                "👀 Den er klar, når kartoflerne er møre og gyldne i kanten.\n💡 Står der en anden bagetid på dejen, så følg den.",
            ),
            (
                "Dryp med olivenolie, og server med salat.",
                "🧊 Rester holder 2 dage i køleskabet og bliver sprøde igen i en varm ovn.",
            ),
        ],
    },
]
