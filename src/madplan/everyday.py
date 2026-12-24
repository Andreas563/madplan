"""The long list of everyday goods to pick from.

The list is ours: ordinary goods most households buy, in the order one walks through a store. What
is sold with gluten is only here as gluten-free, and what holds an allergen in the household is
left out of its list. What is on offer is in the menus (``menus.py``).
"""

from __future__ import annotations

from pydantic import BaseModel

from . import allergy
from .omit import found_in
from .ordinary import term
from .profile import Profile

TREATS = "Sødt og salt"  # left out when the household has hidden that menu
GROUPS: dict[str, tuple[str, ...]] = {
    "Mejeri og æg": (
        "Letmælk", "Skummetmælk", "Minimælk", "Sødmælk", "Kærnemælk", "Laktosefri mælk", "Plantedrik",
        "Smør", "Smørbar", "Margarine", "Æg", "Piskefløde", "Madlavningsfløde", "Creme fraiche",
        "Yoghurt naturel", "Græsk yoghurt", "Skyr", "Skiveost", "Revet ost", "Flødeost",
        "Hytteost", "Feta", "Mozzarella", "Parmesan",
    ),
    "Frugt": (
        "Bananer", "Æbler", "Pærer", "Appelsiner", "Klementiner", "Citroner", "Lime", "Vindruer",
        "Kiwi", "Avocado", "Mango", "Ananas", "Jordbær", "Blåbær", "Hindbær",
    ),
    "Grøntsager": (
        "Kartofler", "Gulerødder", "Løg", "Rødløg", "Hvidløg", "Agurk", "Tomater", "Cherrytomater",
        "Salat", "Spinat", "Peberfrugt", "Broccoli", "Blomkål", "Spidskål", "Hvidkål", "Rødbeder",
        "Porrer", "Squash", "Champignon", "Ingefær", "Persille", "Basilikum",
    ),
    "Brød og morgenmad": (
        "Glutenfrit rugbrød", "Glutenfrit brød", "Glutenfri boller", "Glutenfrit knækbrød",
        "Glutenfri havregryn", "Glutenfri mysli", "Glutenfri cornflakes", "Glutenfri riskiks", "Honning",
        "Marmelade", "Jordnøddesmør",
    ),
    "Kød, fisk og pålæg": (
        "Hakket oksekød", "Kyllingebryst", "Hel kylling", "Bacon", "Laks", "Rejer", "Kogt skinke",
        "Hamburgerryg", "Spegepølse", "Glutenfri leverpostej", "Glutenfri pølser", "Røget laks",
        "Hummus",
    ),
    "Kolonial": (
        "Ris", "Glutenfri pasta", "Kartoffelmel", "Glutenfri melblanding", "Glutenfri bagepulver", "Sukker",
        "Flormelis", "Vaniljesukker", "Salt", "Sort peber", "Kanel", "Paprika", "Glutenfri bouillon",
        "Olivenolie", "Rapsolie", "Eddike", "Balsamico", "Glutenfri sojasauce", "Ketchup",
        "Mayonnaise", "Remoulade", "Sennep", "Pesto", "Hakkede tomater", "Tomatpuré", "Kokosmælk",
        "Kikærter", "Kidneybønner", "Røde linser", "Majs", "Tun", "Makrel i tomat", "Mandler",
        "Rosiner",
    ),
    "Drikke": (
        "Kaffe", "Hele kaffebønner", "Te", "Kakaopulver", "Appelsinjuice", "Æblejuice", "Saft",
        "Danskvand", "Sodavand", "Cola", "Glutenfri øl", "Rødvin", "Hvidvin",
    ),
    "Frost": (
        "Frosne ærter", "Frossen spinat", "Frosne bær", "Pommes frites", "Torskefilet", "Glutenfri pizza",
    ),
    "Husholdning": (
        "Toiletpapir", "Køkkenrulle", "Servietter", "Opvaskemiddel", "Opvasketabs", "Vaskemiddel",
        "Skyllemiddel", "Universalrengøring", "Toiletrens", "Afkalker", "Opvaskesvampe",
        "Affaldsposer", "Fryseposer", "Bagepapir", "Alufolie", "Husholdningsfilm", "Kaffefiltre",
        "Batterier", "Fyrfadslys", "Tændstikker",
    ),
    "Personlig pleje": (
        "Tandpasta", "Tandbørster", "Mundskyl", "Tandtråd", "Shampoo", "Balsam", "Brusegel",
        "Håndsæbe", "Deodorant", "Bodylotion", "Håndcreme", "Solcreme", "Barberskum",
        "Barberblade", "Hygiejnebind", "Tamponer", "Vatpinde", "Plaster",
    ),
    "Baby og dyr": (
        "Bleer", "Vådservietter", "Modermælkserstatning", "Hundefoder", "Kattemad", "Kattegrus",
    ),
    TREATS: (
        "Chips", "Popcorn", "Mørk chokolade", "Mælkechokolade", "Vingummi", "Glutenfri lakrids",
        "Nødder", "Glutenfri kiks", "Tyggegummi", "Vaniljeis",
    ),
}  # fmt: skip


class Group(BaseModel):
    name: str
    goods: list[str]


def _goods(goods: tuple[str, ...], ordinary: bool) -> list[str]:
    return [term(g) for g in goods] if ordinary else list(goods)


def groups(profile: Profile) -> list[Group]:
    """The list for this household."""
    asked, omit = profile.allergies(), profile.omitted()
    shown = [
        Group(
            name=name,
            goods=[
                g
                for g in _goods(goods, profile.ordinary)
                if not allergy.check({"name": g}, asked).has and not found_in(g, omit)
            ],
        )
        for name, goods in GROUPS.items()
        if not (profile.hide_treats and name == TREATS)
    ]
    return [g for g in shown if g.goods]
