"""Longer guidance for each step of our recipes, shown when a step is tapped open in the app.

One text per step, in the same order as ``Recipe.steps``. The short step stays the default, so
the recipe is easy to scan; the guide says how, how long, what to look for, and where gluten can
sneak in (cross-contamination in a kitchen that also has ordinary bread and flour).

``tests/test_recipes.py`` checks that every recipe with steps has exactly one guide per step.
"""

from __future__ import annotations

GUIDES: dict[str, list[str]] = {
    "ovnlaks-kartofler-broccoli": [
        (
            "Skrub kartoflerne, så skrællen kan blive på, og skær dem i både på 2-3 cm. Vend dem i en "
            "skål med olie og salt, og fordel dem i ét lag i et fad eller på en bageplade med "
            "bagepapir. Ligger de oven på hinanden, bliver de dampede i stedet for sprøde."
        ),
        (
            "Del broccolien i små buketter, så de er møre på samme tid som laksen. Læg laksen med "
            "skindsiden nedad. Den er færdig, når den lige akkurat skiller i flager, og midten er "
            "lyserød og saftig (ca. 55 °C). Er stykkerne tykke, så giv dem 3-5 min mere."
        ),
        (
            "Klip eller hak dilden lige før servering, så den holder farven. Skær gulerødderne i "
            "stave, mens fisken bager. Rester af laks og kartofler holder 1-2 dage i køleskabet."
        ),
    ],
    "torsk-tomat-oliven-ris": [
        (
            "Skyl de brune ris, og kog dem i rigeligt letsaltet vand i 25-30 min, eller som der står "
            "på posen. Hæld vandet fra, og lad dem dampe af under låg. Skær squash i tern, og svits "
            "løg ved middel varme i 4-5 min til de er bløde, før hvidløg og squash kommer i (hvidløg "
            "bliver bittert, hvis det brænder)."
        ),
        (
            "Torsken skal ligge i ét lag, så den bliver jævnt færdig. Den er klar, når den er hvid "
            "hele vejen igennem og skiller i flager, når du trykker med en gaffel. Bliver den "
            "gennemsigtig i midten, så giv den 5 min mere."
        ),
        (
            "Spinaten falder sammen på et øjeblik i den varme sovs. Vend den i fadet lige inden "
            "servering, så den bevarer farven."
        ),
    ],
    "rejewok-risnudler": [
        (
            "Læg risnudlerne i en skål med varmt (ikke kogende) vand i 8-10 min, eller som posen "
            "siger, til de er bøjelige men stadig faste. De bliver færdige i wokken. Skyl dem i koldt "
            "vand, så de ikke klistrer. Skær grøntsagerne lige tynde, så de bliver færdige samtidig."
        ),
        (
            "Varm wokken eller en stor pande godt op med lidt olie, før grøntsagerne kommer i. Steg "
            "ved høj varme og rør hele tiden, så de bliver sprøde og ikke koger. Rejerne skal kun "
            "varmes igennem i 1-2 min, ellers bliver de seje."
        ),
        (
            "Tamari er japansk soja, men ikke al tamari er glutenfri: der skal stå glutenfri på "
            "flasken. Brug en ren wok og rene skeer, hvis der har været almindelig soja eller "
            "nudler i dem."
        ),
    ],
    "fisketacos-majstortilla": [
        (
            "Dup fisken tør med køkkenrulle, så den får en flot stegeskorpe. Steg den i lidt olie "
            "ved middelhøj varme 2-3 min på hver side, og vend den kun én gang. Den er færdig, når "
            "den er hvid hele vejen igennem og skiller i flager. Tjek at den røgede paprika er ren "
            "paprika uden tilsætning."
        ),
        (
            "Snit kålen så fint som muligt, gerne på et mandolinjern, og vend med limesaft og et nip "
            "salt 10 min før servering, så den bliver blød. Mos avocadoen med lidt lime og salt, så "
            "den ikke bliver brun."
        ),
        (
            "Majstortillas knækker, hvis de er kolde. Varm dem 20-30 sek på hver side på en tør "
            "pande, og hold dem varme i et rent viskestykke. Tjek at der står 100 % majs eller "
            "glutenfri på posen: nogle majstortillas har også hvedemel."
        ),
    ],
    "sej-rodfrugter": [
        (
            "Skræl rodfrugterne, og skær dem i lige store stykker, ca. 2-3 cm, så de bliver møre "
            "samtidig. Vend dem i olie og salt. Rødbeder farver de andre: læg dem i deres egen ende "
            "af fadet. Vend det hele efter 15 min."
        ),
        (
            "Læg fisken oven på rodfrugterne, og drys med salt. Sej er færdig, når den er hvid og "
            "skiller i store flager. Tykke stykker kan tage 3-5 min mere."
        ),
        (
            "Hak persillen fint, også stilkene, som har meget smag. Rør den i creme fraiche med "
            "revet citronskal, lidt citronsaft, salt og peber. Sovsen er jævn i sig selv, så der "
            "skal ikke mel i."
        ),
    ],
    "chili-sin-carne": [
        (
            "Hak løg og peberfrugt i små tern. Svits løget i olie ved middel varme i 5 min, til det "
            "er blødt og blankt, før peberfrugt, chili og spidskommen kommer i. Krydderierne skal "
            "kun have 1 min, så de dufter, men ikke brænder."
        ),
        (
            "Skyl bønner og majs i en si. Læg låg på gryden, og rør af og til, så det ikke sætter "
            "sig. Chilien er færdig, når den er tyk og saftig. Er den for tynd, så tag låget af de "
            "sidste 5 min. Tjek at der ikke er hvedemel i færdige krydderiblandinger."
        ),
        (
            "Yoghurten tager det stærke. Smag til med salt og evt. lidt limesaft. Chili smager endnu "
            "bedre dagen efter og kan fryses i portioner i op til 3 måneder."
        ),
    ],
    "dal-roede-linser": [
        (
            "Skyl linserne i en si, til vandet er klart, så bliver dalen ikke grumset. Riv "
            "gulerødderne groft. Svits løg og revet ingefær 3-4 min ved middel varme, og rør "
            "gurkemeje og spidskommen i det sidste minut."
        ),
        (
            "Lad det småkoge under låg, og rør jævnligt, da røde linser gerne sætter sig i bunden. "
            "Dalen er færdig, når linserne er faldet fra hinanden og konsistensen er som en tyk "
            "grød. Bliver den for tyk, så kom lidt vand i."
        ),
        (
            "Kog risene imens: 1 del ris til 1,5 dele vand, låg på, 12 min ved svag varme og 10 min "
            "hvile. Smag dalen til med salt og evt. lidt citronsaft."
        ),
    ],
    "kikaertecurry-spinat": [
        (
            "Skær blomkålen i små buketter. Svits løget 5 min, og rør garam masala i det sidste "
            "minut. Skyl kikærterne. Curryen er klar, når blomkålen er mør, men stadig har lidt bid. "
            "Garam masala er normalt ren krydderiblanding, men tjek etiketten for hvede."
        ),
        (
            "Brune ris tager 25-30 min, så sæt dem over først. Spinaten skal kun lige falde sammen. "
            "Smag til med salt og evt. lidt citron."
        ),
    ],
    "tortilla-espanola": [
        (
            "Skær kartoflerne i tynde skiver, 2-3 mm. Steg dem langsomt med løget i rigelig olie "
            "ved middel varme i 15-20 min, under låg den første halvdel. De skal være møre, ikke "
            "sprøde. Hæld overskydende olie fra."
        ),
        (
            "Pisk æggene med salt, og vend kartoflerne i. Hæld det på panden ved lav varme med låg "
            "på i 8-10 min, til kanten er fast og toppen næsten stivnet. Vend omeletten ved at lægge "
            "en tallerken over panden og vende det hele. Skub den tilbage, og steg 3-4 min mere."
        ),
        (
            "Lad omeletten hvile 5 min, før den skæres, så sætter den sig. Til madpakken: skær "
            "stykker, når den er helt kold, og opbevar den i køleskabet i op til 2 dage."
        ),
    ],
    "shakshuka": [
        (
            "Svits løg og peberfrugt i olie i 6-8 min, til de er bløde. Rør spidskommen i, og kog "
            "tomater og kikærter i 10 min, til sovsen er tyk. Er den for tynd, flyder æggene ud."
        ),
        (
            "Lav fordybninger med en ske, og slå æggene ud én ad gangen. Hviden skal være stivnet, "
            "mens blommen stadig er blød. Vil I have faste blommer, så giv dem 3-4 min mere."
        ),
        (
            "Det glutenfri brød må ikke ristes i en brødrister, der bruges til almindeligt brød, "
            "for krummerne smitter. Brug en brødrister kun til glutenfrit, en ristepose eller en "
            "ren pande."
        ),
    ],
    "groentsagslasagne-linser": [
        (
            "Riv squash og gulerødder groft, og svits dem med løget i 5 min. Tilsæt skyllede linser "
            "og tomater og evt. et glas vand. Sovsen skal være lidt tyndere end en kødsovs, fordi "
            "de glutenfri plader suger meget væde."
        ),
        (
            "Start og slut med sovs, så pladerne ligger i væde hele vejen rundt. Glutenfri plader "
            "skal ikke forkoges, med mindre pakken siger det. Hytteosten giver cremethed i stedet "
            "for en béchamel med mel."
        ),
        (
            "Læg evt. stanniol over de første 25 min, så toppen ikke bliver for mørk. Lasagnen er "
            "færdig, når pladerne er møre (stik en kniv igennem) og osten er gylden. Lad den hvile "
            "10 min før udskæring."
        ),
    ],
    "kyllingelaar-soede-kartofler": [
        (
            "Skræl de søde kartofler, og skær dem i tern på 3 cm. Skær rødløgene i både. Vend det "
            "hele med olie, paprika og salt, og læg kyllingen med skindsiden op, så skindet bliver "
            "sprødt. Vask hænder og skærebræt efter rå kylling."
        ),
        (
            "Kyllingen er færdig, når saften er klar og kødet er 75 °C inderst ved benet. De søde "
            "kartofler skal være bløde og gerne lidt karamelliserede i kanten."
        ),
        (
            "Skær agurk og æble i tern lige før servering, så æblet ikke bliver brunt. Dryp evt. "
            "med lidt citron. Brug en dressing, I selv har rørt, eller en mærket glutenfri."
        ),
    ],
    "kylling-karry-ris": [
        (
            "Skær kyllingen i mundrette stykker, og steg dem 4-5 min ved høj varme, så de får farve. "
            "De bliver færdige i sovsen. Skær porrerne i ringe, og skyl dem grundigt for jord. "
            "Karry brænder let: rør den rundt i 1 min ved middel varme."
        ),
        (
            "Kog sovsen ved svag varme uden låg, så den tykner. Kyllingen er færdig, når den er hvid "
            "hele vejen igennem (75 °C). Er sovsen for tynd, så giv den et par minutter mere. Jævn "
            "evt. med lidt maizena rørt op i koldt vand."
        ),
        (
            "Kog ærterne 2-3 min. Karry er en blanding, og nogle mærker har hvedemel som fyldstof: "
            "køb en, hvor der står glutenfri eller kun krydderier på listen."
        ),
    ],
    "kyllingewok-ris": [
        (
            "Kog risene først: 1 del ris til 1,5 dele vand, låg på, 12 min ved svag varme og 10 min "
            "hvile. Skær kyllingen i tynde strimler mod fibrene, så den bliver mør. Wok den ved høj "
            "varme i 3-4 min, til den er hvid hele vejen igennem."
        ),
        (
            "Rist cashewnødderne på en tør pande til de er gyldne, før du starter. Grøntsagerne skal "
            "have 3-4 min ved høj varme og stadig være sprøde. Brug kun tamari mærket glutenfri, og "
            "en ren wok, hvis der har været almindelig soja i den."
        ),
    ],
    "kyllingesuppe-ris": [
        (
            "Skær gulerødder, porrer og bladselleri i skiver, og skyl porrerne godt. Læg kyllingen "
            "hel i gryden. Kog op, skru ned, så det kun lige simrer, og skum evt. urenheder af "
            "overfladen."
        ),
        (
            "Kyllingen er færdig, når den er hvid hele vejen igennem (75 °C). Riv den i trævler med "
            "to gafler. Risene skal være møre. De suger suppe, så kom mere vand i, hvis den bliver "
            "for tyk."
        ),
        (
            "Mange bouillonterninger har hvede eller byg (maltekstrakt). Køb en, hvor der står "
            "glutenfri. Drys med hakket persille, og smag til med salt og peber."
        ),
    ],
    "pasta-koedsovs": [
        (
            "Brun kødet i en varm gryde i portioner, så det steger og ikke koger. Det skal være "
            "brunt hele vejen igennem, uden noget rødt. Riv grøntsagerne fint, så forsvinder de i "
            "sovsen. Skyl linserne og kom dem i med tomater og et glas vand."
        ),
        (
            "Glutenfri pasta skal koge i rigeligt vand med salt, og den skal røres de første "
            "minutter, så den ikke klistrer. Smag på den 1-2 min før tiden på posen: den bliver let "
            "for blød. Brug et dørslag, som er rent, eller ét der kun bruges til glutenfrit."
        ),
        (
            "Riv parmesanen lige før servering. Ægte parmesan er naturligt glutenfri. Kødsovs kan "
            "fryses i portioner i op til 3 måneder."
        ),
    ],
    "hakkeboef-bloede-loeg": [
        (
            "Rør kødet med salt og peber, og form 4 flade bøffer, ca. 2 cm tykke. Steg dem på en "
            "varm pande 4-5 min på hver side. Hakket kød skal være gennemstegt (75 °C eller klar "
            "saft, ikke rød). Skær løgene i tynde skiver, og steg dem langsomt i smør i 10-15 min, "
            "til de er bløde og gyldne."
        ),
        (
            "Kog kartoflerne i 15-20 min til en kniv glider let igennem. Ærter og gulerødder skal "
            "kun koge 3-5 min, så de beholder farve og bid."
        ),
        (
            "Kog panden af med 2-3 dl vand, og skrab stegeresterne løs. Rør 1-2 spsk maizena ud i "
            "koldt vand, og pisk det i sovsen under omrøring. Kog 1 min. Maizena er majsstivelse og "
            "er glutenfri, men se efter glutenfri på pakken."
        ),
    ],
    "tacos-okse-boenner": [
        (
            "Brun kødet ved høj varme, så det får farve og bliver gennemstegt uden noget rødt. Rør "
            "krydderierne i det sidste minut. Skyl bønnerne, vend dem i, og varm dem igennem. Kom "
            "evt. lidt vand i, så fyldet bliver saftigt."
        ),
        (
            "Færdige tacokrydderier og -sovse har ofte hvedemel som jævning. Det er nemmest at bruge "
            "spidskommen, paprika, lidt chili, hvidløg og salt. Vil I bruge en færdig blanding, så "
            "skal der stå glutenfri på den."
        ),
        (
            "Varm majstortillas 20-30 sek på hver side på en tør pande, så de er bløde og ikke "
            "knækker. Tjek at der står 100 % majs eller glutenfri på posen. Revet ost har nogle "
            "gange stivelse mod klumper: se efter at det ikke er hvedestivelse."
        ),
    ],
    "moerbrad-ovngroent": [
        (
            "Skær kartoflerne i både og grøntsagerne i store stykker. Broccoli kan komme i de sidste "
            "15 min, så den ikke bliver for blød. Vend det hele i olie, salt og hakket rosmarin, og "
            "fordel det i ét lag."
        ),
        (
            "Pil sener og hinder af mørbraden. Brun den hele vejen rundt på en varm pande i 4-5 min. "
            "Den er færdig ved 65 °C i midten: brug et stegetermometer. Lad den hvile 5 min under "
            "stanniol, før den skæres, så saften bliver i kødet."
        ),
    ],
    "risotto-svampe-aerter": [
        (
            "Hold bouillonen varm i en gryde ved siden af. Svits løget i smør, til det er blødt, og "
            "rør risene i, til de er blanke, ca. 1 min. Kom en slev bouillon i ad gangen, og rør, "
            "til den er suget op, før næste slev. Risene skal være cremede med lidt bid i midten. "
            "Brug glutenfri bouillon."
        ),
        (
            "Steg svampene på en meget varm pande, uden at røre for meget, så de får farve og ikke "
            "koger. Tag risottoen af varmen, og rør parmesan og en klat smør i. Den skal flyde lidt "
            "ud på tallerkenen. Er den for tyk, så kom lidt mere bouillon i."
        ),
    ],
    "bagt-kartoffel-hytteost": [
        (
            "Skrub kartoflerne, og prik dem med en gaffel, så de ikke revner. Bag dem direkte på "
            "risten eller på en plade. De er færdige, når en kniv glider let igennem, og skrællen er "
            "sprød. Store kartofler kan tage længere tid."
        ),
        (
            "Riv gulerødder og æble groft, og snit kålen fint. Vend med lidt citron eller eddike og "
            "et nip salt, så det ikke bliver brunt. Råkosten kan laves dagen før."
        ),
        (
            "Skær et kryds i kartoflerne, og tryk dem op. Skyl bønnerne. Fyld med hytteost og bønner, "
            "og drys med klippet purløg, salt og peber."
        ),
    ],
    "frikadeller-kartoffelmel": [
        (
            "Riv løget fint, og rør det i kødet med salt og peber. Rør æg, mælk og kartoffelmel i, "
            "og ælt farsen, til den hænger sammen. Den skal kunne holde formen på en ske. Er den for "
            "løs, så kom lidt mere kartoffelmel i. Lad den gerne hvile 15 min i køleskabet."
        ),
        (
            "Form frikadellerne med en ske, som du dypper i vand. Steg dem i smør og olie ved "
            "middel varme 5-6 min på hver side. Svinekød skal være gennemstegt: saften skal være "
            "klar. Kog kartoflerne i 15-20 min, til en kniv glider let igennem."
        ),
        (
            "Snit rødkålen meget fint, og ælt den med lidt salt, så den bliver blød. Skær "
            "appelsinerne i tern. Kolde frikadeller holder 2-3 dage i køleskabet."
        ),
    ],
}
