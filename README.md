# madplan

Glutenfri madplan for familien, efter de officielle kostråd, bygget på ugens tilbud. Den
sammenligner prisen i nemlig.com og BilkaToGo (og REMA 1000 hvis I vil), tager højde for
lagerstatus og lægger varerne i kurven i den butik I vælger. I betaler selv i butikken.

Det her er "motoren" (backend) med et API. Appen til iPhone og Android kommer senere og
taler med API'et.

## Hvad den kan

- **Familien**: 2 voksne + baby som standard. Babyen spiser ikke med før 6 måneder, og
  portionen vokser derefter (sæt `birth_date`). Flere personer og børn kan tilføjes.
- **Glutenfrit, altid**: med cøliaki i huset er hele planen glutenfri. Alle opskrifter er skrevet
  glutenfri fra start. Varer i butikken tjekkes efter navn: hvede, rug, byg, spelt, almindelig
  havre, pasta, brød, sojasauce osv. bliver aldrig valgt. Forarbejdede varer, vi ikke kan være
  sikre på (pølser, leverpostej, saucer), markeres **"tjek"** og kommer ikke i kurven, før I har
  tjekket etiketten og godkendt varen én gang. Så husker den det.
- **Kostrådene**: mindst 2 fiskeaftener, 2 kødfri aftener, højst 2 med rødt kød, masser af grønt
  og glutenfri fuldkorn. Planen får en lille rapport med de 7 kostråd.
- **Kun tilbud** (standard, kan slås fra): ugens retter bygges op om varer på tilbud.
- **Budget**: 1000 kr. om ugen som standard, kan justeres.
- **Ønsker, kan lide / kan ikke lide**: "laks", "ikke rosenkål", "tacos fredag".
- **Madpakker** (valgfrit): rester fra aftensmaden eller glutenfrit rugbrød med pålæg.
- **Fornuftige mængder**: mangler der kun lidt til den sidste person, købes der ikke en ekstra
  pose. Så spiser I bare lidt mindre (15 % som standard, `pack_tolerance`).
- **Én butik**: tydelig prissammenligning inkl. levering (nemlig ca. 35 kr.), hvad der er udsolgt,
  og hvad der skal tjekkes. Anbefaler den billigste butik, der har det hele.
- **Klar kurv**: fylder kurven og giver jer linket. Åbn det, vælg leveringstid og betal.

## Hvad er MCP, og skal vi skrive i appen hver gang?

MCP er en måde, hvorpå en AI (eller et program) kan bruge værktøjer. [handle-mcp](https://github.com/NJohansen/handle-mcp)
er sådan et værktøj: det kan læse tilbud og priser i nemlig.com, BilkaToGo og REMA 1000 og
fylde kurven.

I skal **ikke** skrive beskeder til en AI hver gang. Vores backend kalder handle-mcp direkte,
og appen trykker bare på knapper ("Lav ny uge", "Sammenlign priser", "Fyld kurven").

handle-mcp skal køre et sted, der er tændt hele tiden, fordi det har jeres butikslogin. Vi kører
det på samme server som vores API (fx jeres Contabo-server). Se [docs/HOSTING.md](docs/HOSTING.md).

## Prøv det uden butikker (demo)

Kræver [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run madplan demo            # viser en eksempel-uge med opdigtede priser
uv run madplan serve           # API på http://127.0.0.1:8000, se /docs
uv run pytest                  # tests
```

Uden indstillinger kører den i demo-tilstand: falske priser, ingen login, intet sendes ud.

## API (til appen)

Åbn `http://<server>/docs` for den fulde, klikbare dokumentation. Det vigtigste:

| Kald | Hvad |
|---|---|
| `GET/PUT /profile` | Familien, kan lide/ikke lide, ønsker, budget, butikker |
| `POST /profile/approved-products` | "Vi har tjekket etiketten: glutenfri" |
| `POST /profile/blocked-products/{butik}/{id}` | "Aldrig den vare igen" |
| `GET /offers` | Ugens tilbud med gluten-vurdering |
| `POST /plans` | Lav næste uges plan |
| `POST /plans/{id}/dinners/{dag}/swap` | Byt en dag (0 = mandag) |
| `GET /plans/{id}/shopping-list` | Indkøbslisten |
| `POST /plans/{id}/compare` | Priser i hver butik + anbefaling |
| `POST /plans/{id}/checkout` | Fyld kurven (`{"confirm": true}`), få linket til at betale |
| `GET/POST /recipes` | Opskrifter, og tilføj jeres egne (afvises hvis de har gluten) |

Alle kald kræver `Authorization: Bearer <MADPLAN_API_TOKEN>`, når tokenet er sat.

## Kode

| Fil | Indhold |
|---|---|
| `src/madplan/profile.py` | Familien og reglerne (`Profile`, `PlanRules`) |
| `src/madplan/gluten.py` | Gluten-tjek: `safe`, `uncertain`, `contains` |
| `src/madplan/recipes.py` | Glutenfri opskrifter og madpakker |
| `src/madplan/planner.py` | Ugeplanen |
| `src/madplan/kostraad.py` | Tjek mod kostrådene |
| `src/madplan/shopping.py` | Indkøbslisten |
| `src/madplan/basket.py` | Prissammenligning, lager, gluten pr. vare, fyld kurv |
| `src/madplan/stores.py` | Forbindelsen til handle-mcp (hostet URL eller lokalt) |
| `src/madplan/demo.py` | Falske butiksdata til test og app-udvikling |
| `src/madplan/api.py` | HTTP API'et |

## Vigtigt

- Gluten-tjekket ser kun varens navn og kategori, ikke etiketten. Det er derfor forsigtigt, men
  tjek altid etiketten på nye forarbejdede varer, også "kan indeholde spor af gluten".
- handle-mcp er uofficielt og bruger butikkernes egne hjemmeside-API'er, så det kan gå i stykker,
  når butikkerne ændrer noget. Det kan aldrig bestille eller betale: det gør I selv.
