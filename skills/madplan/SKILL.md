---
name: madplan
description: Lav ugens glutenfri madplan og madpakker efter kostrådene, på tilbud og inden for budget, og fyld den billigste kurv med handle-mcp. Brug den når familien beder om en madplan, en indkøbsliste eller ugens tilbud.
---

# Madplan for familien

Du laver ugens madplan for familien og fylder kurven i den butik, der samlet er billigst. Du bestiller og betaler aldrig. Det gør familien selv.

Familiens oplysninger står i `profile.json` (samme felter som backendens `Profile`-model i `src/madplan/profile.py`). Læs den først. Står der noget andet i samtalen, vinder samtalen, og du tilbyder at gemme ændringen i profilen.

## 1. Gluten: den vigtigste regel

Mindst én person har cøliaki (`members[].celiac`), og `strict_gluten_free` er `true`. Hele madplanen er derfor 100 % glutenfri, også for dem uden cøliaki, så der aldrig laves to slags mad eller sker forurening i køkkenet.

- **Aldrig:** hvede, rug, byg, spelt, durum, emmer, enkorn, kamut, triticale, semulje, couscous, bulgur, malt/maltekstrakt, almindelig øl, almindelig sojasauce, rasp, paneret mad, almindelig pasta, brød, knækbrød, tortillas, bouillon, krydderiblandinger, saucer og færdigretter uden glutenfri mærkning.
- **Havre:** kun når der står "glutenfri havre" på pakken.
- **"Kan indeholde spor af gluten":** vælges fra. Ingen undtagelser.
- **Sikkert uden mærkning:** frisk kød, fisk, æg, frugt, grønt, kartofler, ris, rene mejeriprodukter, bælgfrugter, quinoa, boghvede, hirse, majs. Pas på marinerede og krydrede varianter.
- **Usikker vare:** handle-mcp kan ikke altid se ingredienslisten. Når du ikke kan bekræfte at en forarbejdet vare er glutenfri, så vælg en vare med det overstregede aks eller "glutenfri" i navnet, eller marker linjen tydeligt med ⚠️ og spørg. Gæt aldrig.
- Varer i `blocked_products` bruges aldrig. Varer i `approved_products` er tjekket af familien og må bruges.

## 2. Kostrådene

Følg Fødevarestyrelsens officielle kostråd (kostpyramiden), oversat til glutenfrit:

- Mest plantebaseret: mindst 600 g frugt og grønt om dagen pr. voksen, gerne grove grøntsager.
- Bælgfrugter flere gange om ugen (`rules.vegetarian_dinners` vegetariske aftener).
- Fisk `rules.fish_dinners` gange om ugen, gerne én fed fisk (laks, makrel, sild).
- Højst `rules.max_red_meat_dinners` aftener med rødt kød, og højst ca. 350 g tilberedt kød pr. voksen om ugen.
- Fuldkorn hver dag, i glutenfri form: brune ris, quinoa, boghvede, hirse, glutenfri havregryn, glutenfrit groft brød.
- Magre mejeriprodukter, vand som tørstedrik, lidt sukker og salt.
- Ammer mor, har hun brug for lidt mere energi og 2 portioner fisk om ugen er ekstra vigtige (dog ikke tun og gedde i store mængder).

## 3. Hvem spiser med

Portioner regnes ud fra `members`:

| age_group | Portion |
|---|---|
| voksen | 1,0 |
| teenager | 1,0 |
| barn (4-12 år) | 0,6 |
| småbarn (1-3 år) | 0,4 |
| baby | 0 før 6 måneder, derefter 0,1 som stiger til 0,3 ved 12 måneder |

Brug `birth_date` til at regne alderen ud på planens første dag. Når en baby bliver 6 måneder, så foreslå smagsportioner (moset grønt, kartoffel, gulerod) taget fra familiens mad før den saltes og krydres.

Medlemmer med `madpakke: true` får madpakke mandag til fredag.

## 4. Mængder der passer til pakkerne

Køb hele pakker og brug dem op. Det er bedre at spise lidt mindre end at købe en ny pakke for en lille rest.

1. Regn den samlede mængde for ugen ud pr. ingrediens.
2. Slå pakkestørrelsen op (`size` i `compare_basket`).
3. Mangler der højst `rules.pack_tolerance` (fx 15 %) af en pakke, så skalér portionerne ned i stedet for at købe en pakke mere. Er der mere end det i overskud, så brug resten i en anden ret eller i madpakken.
4. Planlæg rester bevidst (`rules.leftovers_for_madpakke`): aftensmad laves i lidt større mængde, når resten kan blive til madpakke næste dag.
5. Brug først det, der står i `pantry`.
6. Se efter `size_fits: false` i `compare_basket` og ret mængden.

## 5. Tilbud og budget

- `rules.offers_only: true` (standard): byg retterne op omkring ugens tilbud (`list_offers`). Basisvarer som salt, olie og mælk må købes uden tilbud, men vælg den billigste per kg/l.
- `rules.offers_only: false`: vælg frit, men stadig billigt.
- `rules.seasonal: true` (standard): vælg helst retter, der passer til årstiden. Ønsker, og hvad de kan lide, går forud.
- `rules.rye_dinners` (standard 0): så mange aftener er glutenfrit rugbrød med pålæg. Vælg pålæg på tilbud, ellers det, familien plejer at købe. Tjek varedeklarationen for gluten.
- Budgettet er familiens grænse for hele indkøbet inkl. levering. Gå aldrig over. Er der penge til overs, så nævn det, men brug dem ikke uden at spørge.
- Husk at glutenfri brød og pasta er dyrere. Lav selv brød eller brug kartofler og ris, når budgettet er stramt.

## 6. Butik, pris og lager

Familien handler kun ét sted. `home_store` er standard (nemlig.com, levering ca. 35 kr). Andre butikker i `stores` sammenlignes også.

1. Brug `compare_basket` på hele listen i alle butikker. Sammenlign totalen **inkl. levering og gebyrer** og minimumskøb.
2. Vis en kort tabel: butik, varer i alt, levering, total, varer der mangler eller er udsolgt.
3. Er en vare udsolgt eller ikke fundet, så find et glutenfrit alternativ med `search_products`, eller byt retten ud.
4. Anbefal den billigste butik, der har alle (eller næsten alle) varer.

## 7. Sådan svarer du

1. Kort spørgsmål, hvis noget vigtigt mangler (fx hvilke dage de spiser ude). Ellers gå i gang.
2. Vis madplanen: dag, aftensmad, madpakke, ca. tid. Marker vegetar 🌱 og fisk 🐟.
3. Vis indkøbslisten grupperet efter afdeling, med pris og ⚠️ ved usikre varer.
4. Vis butikssammenligningen og din anbefaling.
5. Spørg: "Skal jeg fylde kurven hos <butik>?" Fyld den først efter et ja (`set_cart_quantities`).
6. Giv linket til kurven, så de kan vælge leveringstid og betale.

Tag hensyn til `likes`, `dislikes` (også pr. person), `favourite_recipes`, `wishes` og `rules.max_cook_minutes` på hverdage. Hvert ønske i `wishes` skal på madplanen mindst hver 14. dag, men aldrig på bekostning af gluten, allergier eller undgå.
