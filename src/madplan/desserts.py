"""Desserts to add to a plan. Never suggested by the planner. Plain data, see ``more_dinners.py``."""

from __future__ import annotations

from typing import Any

SUKKER = ("sukker", 100, "g", "smag")

DESSERTS_DATA: list[dict[str, Any]] = [
    {
        "id": "dessert-aeblecrumble",
        "name": "Æblecrumble med mandler",
        "minutes": 45,
        "tags": ["dessert", "æble", "bagt", "nem"],
        "ingredients": [
            ("æbler", 800, "g", "frugt"),
            ("mandler", 100, "g", "fedt"),
            ("glutenfri havregryn", 100, "g", "fuldkorn"),
            ("smør", 100, "g", "fedt"),
            SUKKER,
            ("kanel", 5, "g", "smag", None),
            ("creme fraiche 9%", 200, "ml", "mejeri"),
        ],
        "steps": [
            "Tænd ovnen på 190 °C. Skær æblerne i tern, og læg dem i et fad med kanel og halvdelen af sukkeret.",
            "Hak mandlerne, og smuldr dem med glutenfri havregryn, koldt smør og resten af sukkeret.",
            "Fordel smuldret over æblerne, og bag 30 min, til det er gyldent. Server lun med creme fraiche.",
        ],
    },
    {
        "id": "dessert-chokolademousse",
        "name": "Chokolademousse med bær",
        "minutes": 25,
        "tags": ["dessert", "chokolade", "klassiker"],
        "ingredients": [
            ("mørk chokolade", 150, "g", "smag"),
            ("piskefløde", 250, "ml", "mejeri"),
            ("æg", 3, "stk", "æg"),
            ("sukker", 30, "g", "smag"),
            ("hindbær", 125, "g", "frugt"),
        ],
        "steps": [
            "Smelt chokoladen over vandbad, og lad den køle lidt af.",
            "Pisk æggeblommer og sukker lyst. Pisk fløde til skum og hviderne stive i hver sin skål.",
            "Vend chokolade i blommerne, og vend derefter fløde og hvider i. Stil på køl i 2 timer.",
            "Server med hindbær. Æggene er rå, så brug pasteuriserede æg til små børn, gravide og ældre.",
        ],
    },
    {
        "id": "dessert-chokoladekage",
        "name": "Chokoladekage uden mel",
        "minutes": 45,
        "servings": 8,
        "tags": ["dessert", "chokolade", "kage", "bagt"],
        "ingredients": [
            ("mørk chokolade", 200, "g", "smag"),
            ("smør", 150, "g", "fedt"),
            ("sukker", 200, "g", "smag"),
            ("æg", 4, "stk", "æg"),
            ("kakaopulver", 30, "g", "smag"),
        ],
        "steps": [
            "Tænd ovnen på 175 °C, og læg bagepapir i en springform.",
            "Smelt chokolade og smør, og rør sukker, æg og kakao i.",
            "Bag kagen 25-30 min. Den skal stadig være lidt blød i midten. Lad den køle af i formen.",
        ],
    },
    {
        "id": "dessert-pandekager",
        "name": "Glutenfri pandekager med bær",
        "minutes": 35,
        "tags": ["dessert", "børnevenlig", "klassiker"],
        "ingredients": [
            ("glutenfri melblanding", 200, "g", "stivelse"),
            ("letmælk", 400, "ml", "mejeri"),
            ("æg", 3, "stk", "æg"),
            ("smør", 30, "g", "fedt"),
            ("sukker", 20, "g", "smag"),
            ("jordbær", 250, "g", "frugt"),
        ],
        "steps": [
            "Pisk æg, mælk, sukker og glutenfri melblanding sammen, og lad dejen hvile 15 min.",
            "Bag tynde pandekager i lidt smør på en ren pande, ca. 1 min på hver side.",
            "Server med bær.",
        ],
    },
    {
        "id": "dessert-pannacotta",
        "name": "Pannacotta med hindbær",
        "minutes": 20,
        "tags": ["dessert", "italiensk", "nem"],
        "ingredients": [
            ("piskefløde", 500, "ml", "mejeri"),
            ("husblas", 4, "stk", "smag"),
            ("sukker", 60, "g", "smag"),
            ("vaniljestang", 1, "stk", "smag"),
            ("hindbær", 250, "g", "frugt"),
        ],
        "steps": [
            "Læg husblassen i koldt vand i 5 min.",
            "Varm fløde, sukker og vanilje til lige under kogepunktet. Vrid husblassen, og rør den i.",
            "Hæld i glas, og stil på køl i mindst 4 timer. Server med hindbær.",
        ],
    },
    {
        "id": "dessert-bagte-aebler",
        "name": "Bagte æbler med mandler og kanel",
        "minutes": 40,
        "tags": ["dessert", "æble", "bagt", "nem", "billig"],
        "ingredients": [
            ("æbler", 4, "stk", "frugt"),
            ("mandler", 75, "g", "fedt"),
            ("smør", 40, "g", "fedt"),
            ("sukker", 40, "g", "smag"),
            ("kanel", 5, "g", "smag", None),
            ("creme fraiche 9%", 200, "ml", "mejeri"),
        ],
        "steps": [
            "Tænd ovnen på 190 °C, og tag kernehuset ud af æblerne.",
            "Hak mandlerne, bland dem med smør, sukker og kanel, og fyld æblerne.",
            "Bag dem 25-30 min, til de er møre. Server med creme fraiche.",
        ],
    },
    {
        "id": "dessert-frugtsalat",
        "name": "Frugtsalat med vaniljeskyr",
        "minutes": 15,
        "tags": ["dessert", "frugt", "hurtig", "sund", "børnevenlig"],
        "ingredients": [
            ("æbler", 2, "stk", "frugt"),
            ("bananer", 2, "stk", "frugt"),
            ("appelsiner", 2, "stk", "frugt"),
            ("vindruer", 250, "g", "frugt"),
            ("skyr naturel", 300, "g", "mejeri"),
            ("vaniljestang", 1, "stk", "smag"),
        ],
        "steps": [
            "Skær frugten i tern, og vend den med saften fra den ene appelsin. Skær vindruer på langs til små børn.",
            "Rør skyr med vaniljekorn og lidt sukker efter smag, og server det til.",
        ],
    },
    {
        "id": "dessert-risalamande",
        "name": "Risalamande med kirsebær",
        "minutes": 60,
        "servings": 6,
        "tags": ["dessert", "jul", "dansk", "klassiker"],
        "ingredients": [
            ("grødris", 200, "g", "stivelse"),
            ("sødmælk", 1000, "ml", "mejeri"),
            ("piskefløde", 500, "ml", "mejeri"),
            ("mandler", 100, "g", "fedt"),
            ("sukker", 50, "g", "smag"),
            ("vaniljestang", 1, "stk", "smag"),
            # Ready-made: the stores rarely have frozen cherries (December 2026).
            ("kirsebærsauce", 500, "g", "smag"),
        ],
        "steps": [
            "Kog risene i 2 dl vand i 2 min. Kom mælk og vanilje i, og kog ved svag varme i 35-40 min. Rør tit. Køl grøden helt ned.",
            "Hak mandlerne, og vend dem i grøden med sukker. Pisk fløden til skum, og vend den i.",
            "Varm kirsebærsaucen i en lille gryde ved svag varme, og rør i den. Server den lun til.",
        ],
    },
    {
        "id": "dessert-bananis",
        "name": "Hurtig bananis med kakao",
        "minutes": 10,
        "tags": ["dessert", "is", "hurtig", "sund", "børnevenlig"],
        "ingredients": [
            ("bananer", 5, "stk", "frugt"),
            ("kakaopulver", 20, "g", "smag"),
            ("letmælk", 50, "ml", "mejeri"),
        ],
        "steps": [
            "Skær bananerne i skiver, og frys dem i mindst 4 timer.",
            "Blend dem med kakao og mælk, til isen er cremet. Spis den med det samme.",
        ],
    },
    {
        "id": "dessert-pavlova",
        "name": "Pavlova med fløde og bær",
        "minutes": 100,
        "servings": 8,
        "tags": ["dessert", "weekend", "fest", "bagt"],
        "ingredients": [
            ("æg", 4, "stk", "æg"),
            ("sukker", 220, "g", "smag"),
            ("majsstivelse", 10, "g", "stivelse", None),
            ("piskefløde", 250, "ml", "mejeri"),
            ("jordbær", 250, "g", "frugt"),
            ("blåbær", 125, "g", "frugt"),
        ],
        "steps": [
            "Tænd ovnen på 120 °C. Pisk hviderne stive, og pisk sukkeret i lidt ad gangen, til massen er blank.",
            "Vend majsstivelse og en teskefuld eddike i, og form en bund på bagepapir.",
            "Bag 75 min, og lad den køle af i den slukkede ovn. Pynt med flødeskum og bær lige før servering.",
        ],
    },
]
