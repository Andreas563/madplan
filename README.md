# madplan

Glutenfri madplan for familien, efter de officielle kostråd, bygget på ugens tilbud. Den
sammenligner prisen i nemlig.com og BilkaToGo (og REMA 1000 hvis I vil), tager højde for
lagerstatus og lægger varerne i kurven i den butik I vælger. I betaler selv i butikken.

Der er to dele: "motoren" (backend) med et API, og en app til iPhone og Android, som
serveren selv viser på samme adresse.

## Appen

Åbn serverens adresse (fx `https://madplan.duckdns.org`) i Safari på iPhone eller Chrome på
Android, skriv jeres kode én gang, og læg den på hjemmeskærmen:

- **iPhone**: tryk på Del-knappen og vælg **Føj til hjemmeskærm**.
- **Android**: tryk på ⋮ og vælg **Installer app**.

Så åbner den som en almindelig app. Fem faner:

| Fane | Hvad |
|---|---|
| **Madplan** | Vælg selv antal dage (1-14, standard 7): flere dage, mere af pakkerne bliver brugt. Planen bruger resten af en pakke (fx 700 g kartofler efter mandag) i senere retter, sætter retter med frisk grønt først og siger, hvad der skal fryses ved levering. "I aften" øverst, ugens 7 aftensmåltider med madpakker, opskrift og mængder. Skal I ud, eller har I mad i forvejen, så fjern fluebenet ved dagen: den bliver grå, varerne købes ikke, og rester retter sig selv. Byt en dag, vælg selv, eller lav hele planen om. Planen vælger helst retter, der passer til årstiden (fx gryderetter om vinteren): det kan slås fra, når planen laves. Åbn en ret og tryk 👍 (kommer oftere) eller 👎 (foreslås ikke igen); tryk igen for at fortryde. Smag ændrer aldrig gluten- og allergitjekket. "Start madlavning" giver stor tekst og holder skærmen tændt. |
| **Indkøb** | Pris i hver butik inkl. levering, menuer med butikkens varer (og en for baby og barn, når der er en i husstanden, efter alderen), søgning, hvad der er udsolgt, og hvad der skal tjekkes. Godkend en "tjek"-vare én gang, så husker den det. En godkendelse gælder kun den præcise vare i den butik, ikke samme vare fra et andet mærke. Mærket står med småt under varen, når butikken oplyser det. |
| **Tilbud** | Madplanens varer øverst, derefter de største besparelser i procent, og så ting til hjemmet (olie, salt, sæbe, toiletpapir). Procenten vises kun, når butikken oplyser en normalpris; ved "2 for 30" er den for prisen pr. stk. Ting til hjemmet foreslås kun, når butikken skriver Den Blå Krans, AllergyCertified eller uden parfume, eller når mærket er Neutral. Resten er foldet sammen under "Allergi ikke oplyst". "⚠️ Gluten tjek" betyder: læs etiketten (står ét sted: `checkWords` i `groceries.js`). Tryk på en vare for detaljer. Serveren henter tilbud hver morgen mellem kl. 5 og 6 og ellers kun, når de er over 6 timer gamle, så fanen er klar med det samme. Øverst står, hvornår de sidst blev opdateret. Svarer en butik ikke, står dens gamle tilbud der stadig med deres rigtige tidspunkt. |
| **Opskrifter** | Over 400 retter fra 77 lande, delt i Europa, Mellemøsten, Afrika, Asien, Amerika og Oceanien. Landene står alfabetisk med Danmark først, og de mest kendte retter øverst i hvert land (vores egen vurdering). Et helt område kan til- eller fravælges på én gang og fortrydes. Retter, I selv har valgt til eller fra, ændres ikke af det. ❤️ tilvælg: retten kommer først i næste madplan. Er der krav om tilbud, venter den, til den er på tilbud eller ingen anden tilbudsret passer. 🚫 fravælg: den kommer aldrig. Tryk på navnet for ingredienser, opskrift og allergener. Retter med gluten, vi ikke kan bytte, kan kun ses. Nye retter tilføjes som tekst i `src/madplan/world/`. Retter, der kun har en opskrift fra en kendt side, står i `src/madplan/known.txt`. |

Den store grønne knap på Madplan hedder **Bekræft madplan** og fører til **Indkøb**, hvor I vælger
butik. Priser og lager hentes i baggrunden, så kun knappen **Læg i kurv** venter, mens resten af siden kan
bruges. Først når I trykker på den, bliver varerne lagt i kurven, og butikkens side åbner, så
I kan vælge levering og betale. Kom noget ikke med, viser appen det først. Når I kommer tilbage, og
appen ikke selv kan se ordren, spørger den, om I har købt. Spørgsmålet deles af hele husstanden, og svarer
I "Ikke endnu", ligger **Bekræft køb** klar i Indkøb og bliver stillet igen næste dag. **Tøm kurven** ligger under
hver butik.

| Fane | Hvad |
|---|---|
| **Indstillinger** | Familien (også baby under 1 år, der spiser en lille portion med), cøliaki, madpakker, kan lide / ikke lide, undgå, ønsker, kun tilbud, nem mad, færdigretter, butikker. Gemmes automatisk. En ny husstand bliver ført gennem det hele af en opstartsguide første gang, og den kan altid åbnes igen herfra. |

**Log ind med passkey** (Face ID, fingeraftryk eller telefonens kode). Alt sker i browseren,
I skal ikke køre noget på serveren:

1. **Første besøg**: Den første, der åbner appen, opretter en passkey. Så er madplanen låst til
   jer, og ingen andre kan sætte den op. I får en **genoprettelseskode**, som kun vises den ene
   gang. Gem den (fx i Noter eller jeres adgangskode-app).
2. **Din partner**: gå til **Indstillinger → Del madplanen med din partner** og send
   linket. Det virker én gang og i 30 minutter. Din partner opretter sin
   egen passkey på sin egen telefon, kommer med i den samme husstand og svarer kun for sig selv. Under
   **Indstillinger → Login** kan I se, hvem der er med, og fjerne en igen.
3. **En anden familie**: kun administratoren kan invitere dem, se [Administrator](#administrator). De får deres
   egen madplan og deres egen genoprettelseskode og deler intet med jer. Send aldrig partner-linket til dem:
   det giver adgang til jeres butikslogin.
4. **Mistet alle telefoner**: vælg "Mistet adgang?" og skriv genoprettelseskoden. Så bliver den
   brugt op, og I får en ny. En ny kode kan også laves under **Indstillinger → Login**.
5. Mister I én telefon, så slet dens passkey under **Indstillinger → Login**.

`MADPLAN_API_TOKEN` fra `.env` virker også som genoprettelseskode, hvis alt andet er tabt.
Appen virker også uden net: den viser den senest hentede plan.

### Administrator

Appen er lukket: en ny husstand kan kun begynde med et link fra administratoren. Husstanden kan selv
invitere sin partner (30 minutter, én gang), men aldrig andre husstande.

Administratoren er en bestemt passkey og vælges på serveren. Partneren, `MADPLAN_API_TOKEN` og
genoprettelseskoden giver ikke rollen:

```sh
docker compose exec madplan madplan admin           # vælg din passkey på listen
docker compose exec madplan madplan admin --fjern   # tag rollen fra en igen, fx ved en mistet telefon
```

Genindlæs appen, og åbn **Indstillinger → Administrator**. Her kan du:

- oprette en husstand og få et link (7 dage, én gang), som du kopierer eller sender fra dit eget mailprogram.
  Serveren sender ingen mail og gemmer ingen mailadresser.
- se husstande, brugere og åbne links og trække et link tilbage.
- vælge, hvor mange brugere en husstand har plads til (6 fra start, højst 20). Et lavere tal fjerner ingen.
  Genoprettelseskoden virker altid, også når husstanden er fuld.
- slette en bruger eller en hel husstand. Det kræver din passkey igen, og for en husstand også, at du skriver
  navnet. Alt, husstanden har gemt på serveren, slettes med det samme. En sikkerhedskopi fra før har det stadig.

Siden viser aldrig allergier, ønsker, planer eller butikslogin. Din egen husstand kan ikke slettes derfra.

Appen er almindelig HTML, CSS og JavaScript uden byggetrin, i `src/madplan/web/`.


### Flere opskrifter til samme ret

Under en ret kan husstanden skifte til en anden opskrift. De ligger ét sted for alle, i
`src/madplan/variants/retter.txt`, og kun valget gemmes pr. husstand. Kun fakta kommer fra kilden
(ingredienser, mængder, tider): fremgangsmåden er skrevet af os, der er ingen billeder, og appen
linker til siden. Serveren henter aldrig siderne selv. Formatet og reglerne står øverst i
`src/madplan/variants/__init__.py`.

## Hvad den kan

- **Kalorier og næring pr. person** på hver ret og ingrediens, ud fra butikkernes næringstabeller
  (hentet om natten) og Livsmedelsverkets tal for råvarer (CC BY 4.0). Mangler et tal, står der
  "ukendt" eller "mindst", aldrig 0.
- **Familien**: 2 voksne + baby som standard. En baby under 1 år spiser altid med,
  en kvart portion. Appen gemmer ingen fødselsdato og spørger efter et halvt år, om barnet er fyldt 1.
  Flere personer og børn kan tilføjes.
- **Glutenfrit, altid**: med cøliaki i huset er hele planen glutenfri. Alle opskrifter er skrevet
  glutenfri fra start. Varer i butikken tjekkes efter navn, butikkens glutenfri-mærke og
  **butikkens varedeklaration**: nævner den hvede, rug, byg, spelt, malt eller havre, vælger appen
  selv en anden vare. Mangler deklarationen, eller er den ikke til at stole på, markeres varen
  **"tjek"** og kommer ikke i kurven, før I har tjekket etiketten og godkendt den én gang.
  Nævner deklarationen senere gluten, gælder godkendelsen ikke længere: appen advarer og finder en
  anden vare. Spor af gluten ændrer ikke en godkendelse.
- **Glutenfri eller almindelige varer**: alt er glutenfrit, til en husstand selv siger under Indstillinger, at
  alle tåler gluten. Så bruger madplanen almindelig pasta, brød, mel og sovs og også retter med gluten, og
  varerne bliver ikke tjekket for gluten. Slår nogen gluten til, er alt glutenfrit igen med det samme:
  retter med gluten bliver markeret, priserne hentes på ny, og godkendelser fra før gælder ikke for gluten.
- **Gluten og cøliaki**: tryk på gluten under Allergier. Derunder kan cøliaki slås til. Maden er glutenfri i
  begge tilfælde. Gluten alene spørger også om spor. Ved cøliaki vælger I selv, om spor skal tjekkes.
- **Allergier**: sæt en eller flere af de 14 EU-allergener på en person under Indstillinger. Så undgår
  hele husstandens madplan dem: aftensmad, madpakker, desserter, egne opskrifter, ❤️, ønsker og AI-forslag.
  Er der for få retter tilbage, siger planen det i stedet for at bryde reglen. Varer med allergenet kommer
  aldrig i kurven. Kan butikkens varedeklaration ikke afgøre det, eller står der "kan indeholde spor af",
  bliver varen **"tjek"**, til I har læst etiketten. En godkendelse gælder kun de allergener, I havde valgt,
  da I godkendte. Glutenreglerne er de samme som før. **Etiketten på pakken afgør det altid.** Valget
  gemmes hos husstanden, skrives ikke i loggen og sendes ikke til AI'en.
- **Undgå (købes aldrig)**: skriv fx koriander. Retten kan stadig komme, men ingrediensen købes ikke og er
  streget over i opskriften. Er det rettens hovedingrediens, det i rettens navn eller risene, pastaen eller
  kartoflerne til, kommer retten ikke. Det er smag og ikke allergi: se `src/madplan/omit.py`.
- **Helst undgå**: et valgt allergen er en allergi, til I sætter det til "Helst undgå". Så vælger planen
  retter uden det først, men må bruge en, når der er for få andre, eller I selv har valgt den, og siger det
  tydeligt. Er det en allergi for en anden i familien, gælder allergien. Gluten kan ikke sættes til "Helst undgå".
- **Fiskedage**: I vælger antallet (standard 2, 0 = ingen); planen rammer det. Kost kan også være pescetar.
- **Kostrådene**: 2 kødfri aftener, højst 2 med rødt kød, masser af grønt
  og glutenfri fuldkorn. Planen får en lille rapport med de 7 kostråd.
- **Tilbud tæller højt i alle valg**, også i "Byt": mest når hovedvaren er på tilbud, og mere jo flere kroner
  der spares. Appens egne opskrifter (uden kendt kilde) foreslås kun, når man slår "Appens egne retter" til.
  Nem mad er ellers hurtige, kendte retter (højst 30 min).
- **Kun tilbud** (standard, kan slås fra): ugens retter bygges op om varer på tilbud.
- **Budget og forbrug**: 1000 kr. om ugen som standard. Under Indstillinger kan I ændre det og se måned for
  måned, hvad de købte madplaner har kostet.
- **Prishistorik**: appen gemmer tilbudspriserne i godt et år og siger, om et tilbud er det laveste, den har
  set, eller om varen har været billigere. Den siger intet, før den har fulgt varen i fire uger.
- **Ønsker, kan lide / kan ikke lide**: "laks", "ikke rosenkål", "tacos fredag".
  Et ønske kommer på madplanen mindst hver 14. dag, til I fjerner det, også selv om retten er spist
  inden for den måned, hvor retter ellers ikke gentages. Gluten, allergier og "undgå" går altid forud.
  Ental, flertal og sammensatte ord tæller med: "jordskok" rammer også "jordskokker" og "jordskokkesuppe",
  men "is" rammer ikke "ris". Under Indstillinger kan I se, hvor mange retter hvert ord finder. Det er smag,
  ikke allergi: gluten og allergener har deres egne, strengere tjek.
- **AI-forslag** (valgfrit, slået fra som standard): skriv et frit ønske som "noget hurtigt, børnene kan lide",
  og få retter fra appen og nye opskrifter. AI'en afgør aldrig gluten: opskriften går gennem samme faste
  tjek som jeres egne. Serveren holder et månedligt loft. Se [docs/HOSTING.md](docs/HOSTING.md).
- **Madpakker** (valgfrit): rester fra aftensmaden eller glutenfrit rugbrød med pålæg.
- **Fornuftige mængder**: mangler der kun lidt til den sidste person, købes der ikke en ekstra
  pose. Så spiser I bare lidt mindre (15 % som standard, `pack_tolerance`).
- **Daglivarer**: mælk, kaffe, toiletpapir osv. ved siden af madplanen. Søg eller skriv, vælg antal, og
  køb igen med ét tryk eller hver uge. Mad får samme glutentjek som madplanens varer, og appen siger til,
  hvis madplanen allerede køber det samme.
- **Alt er fælles i husstanden**: retter, varer, valgt butik, kurv og krydser er ens på alle telefoner, og
  ændringer dukker selv op. Retter to den samme dag, siger appen til i stedet for at overskrive.
- **Kurven**: dyreste varer først, ét søgefelt til kurven og alle varer, og "Tøm kurven" tømmer butikken og appen.
  Ligger der varer i butikkens kurv i forvejen, advarer appen og spørger, før den lægger noget i.
- **Udsolgt?** Appen foreslår noget, der ligner, fx spinat for babyspinat, og tjekker det for gluten.
- **Krydser**: kryds varerne af i Kurven, når I handler i butikken. Uden internet
  i butikken gemmes krydserne og sendes bagefter.
- **Påmindelser** (valgfrit, pr. telefon): tag op af fryseren, bestil varerne, lav en ny madplan. Beskeden
  kan ses på en låst telefon og nævner derfor aldrig gluten eller allergi. Den er krypteret til den ene
  telefon, og serveren sender kun til Apples, Googles, Mozillas og Microsofts beskedtjenester. Kræver
  `MADPLAN_PUBLIC_URL` med https. På iPhone skal appen ligge på hjemmeskærmen.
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

## Butikslogin og andre familier

- **Jeres login** (den første husstand): kodeordet bruges til det ene login og bliver ikke gemt.
  Butikkens session ligger på serveren, og **Indstillinger → Butikker → Log ud** sletter den. Ingen anden husstand
  kan nå den: deres kald går gennem en særskilt handle-mcp på sit eget netværk.
- **Andre familiers login** til nemlig.com og BilkaToGo gemmes krypteret (AES-256-GCM). Nøglen kan kun
  åbnes med en passkey på deres egne telefoner, og serveren gemmer den ikke. Telefonen sender den med,
  når der skal findes priser eller fyldes kurv, og loginet ligger kun i hukommelsen imens. Uden login får
  de en indkøbsliste og fylder selv kurven.
- **Grænsen**: serverens filer og backups kan ikke åbne deres login. Men den, der har root, kan ændre
  programmet og i princippet fange nøglen eller kodeordet, mens det bruges. De skal altså stole på den,
  der driver serveren. Madplaner og jeres egen butikssession er ikke krypteret for root.
- Mister en familie alle telefoner, kan deres butikslogin ikke genskabes. Så logger de ind på butikken igen.
- Telefonen skal kunne låse med passkey (WebAuthn PRF). Ellers bruger familien indkøbslisten.

## Prøv det uden butikker (demo)

Kræver [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run madplan demo            # viser en eksempel-uge med opdigtede priser
uv run madplan serve           # app på http://127.0.0.1:8000, API-dokumentation på /docs
uv run pytest                  # tests
uv run --group browser pytest tests/test_browser*.py   # trykker på alle menuknapper i en rigtig browser
```

Uden indstillinger kører den i demo-tilstand: falske priser, ingen login, intet sendes ud.

## API (til appen)

Kør `uv run madplan serve`, og åbn `http://127.0.0.1:8000/docs` for den fulde, klikbare dokumentation
(slået fra på serveren). Det vigtigste:

| Kald | Hvad |
|---|---|
| `GET/PUT /profile` | Familien, kan lide/ikke lide, ønsker, budget, butikker |
| `POST /profile/approved-products` | "Vi har tjekket etiketten": glutenfri, og fri for allergenerne i `checked_for` |
| `POST /profile/blocked-products/{butik}/{id}` | "Aldrig den vare igen" |
| `GET /offers` | Ugens tilbud med gluten-vurdering |
| `GET /offers/tab?plan_id=` | Tilbud sorteret som i appen: madplanens varer, så største besparelse |
| `GET /offers/status` | Hvornår hver butiks tilbud er opdateret, og om nye er på vej. `wait=false` på de andre svarer straks med det, der er gemt |
| `GET /offers/household` | Sæbe, papir, opvask m.m. på tilbud, med det butikken oplyser om allergi |
| `POST /plans` | Lav næste uges plan |
| `GET /plans/{id}/dinners/{dag}/suggestions` | Seks andre retter til dagen, først dem på tilbud i planens butik |
| `POST /plans/{id}/dinners/{dag}/swap` | Byt en dag (0 = mandag) |
| `PUT /plans/{id}/ingredients` | Køb en ingrediens til en ret, eller lad være, fordi den er hjemme |
| `PUT /plans/{id}/dinners/{dag}/skipped` | Fravælg en dag, eller vælg den til igen |
| `GET /plans/{id}/shopping-list` | Indkøbslisten |
| `POST /plans/{id}/compare` | Priser i hver butik + anbefaling |
| `GET/POST /groceries?plan_id=` | Daglivarer til ugens indkøb, det I har købt før, og det der er tid til at købe igen |
| `POST /profile/favourite-products` | Fast favorit: en vare, eller mærke og krav (`only`: aldrig andet) |
| `DELETE /profile/favourite-products/{id}` | Fjern favoritten |
| `POST /picks` | Skift varen på én linje i én butik, kun nu eller fremover (`remember`). Uden vare: appen vælger igen |
| `PATCH/DELETE /groceries/{id}` | Ret antal eller vare, eller fjern den |
| `GET /groceries/search?q=` | Find varer i butikkerne (varer med gluten er skjult) |
| `GET /products?q=&store=&section=` | Søg i alle butikkernes varer fra i nat, eller gå en afdeling igennem |
| `GET /products/{butik}/{id}` | Én vare med varedeklarationen, og hvornår den er læst |
| `GET /product-pictures?keys=` | Adresserne på små billeder af varerne. De er signeret og kræver login at få |
| `GET /menus` og `/menus/{menu}?store=&on=` | Drikkevarer, dagligvarer og færdigretter i én butik fra nattens katalog, tilbud først |
| `POST /groceries/{id}/restore` | Fortryd: læg en fjernet vare tilbage |
| `POST /groceries/prices?plan_id=` | Læg daglivarernes priser til sammenligningen |
| `POST /plans/{id}/checkout` | Fyld kurven (`{"confirm": true}`), få linket til at betale |
| `GET/POST /recipes` | Opskrifter, og tilføj jeres egne (afvises hvis de har gluten) |
| `POST /recipes/own/check` og `/recipes/own` | Egen opskrift skrevet som tekst: tjek for gluten, og gem |
| `POST/DELETE /plans/{id}/extras` | Læg en dessert eller ekstra ret i planen, eller fjern den |

Alle kald kræver `Authorization: Bearer <MADPLAN_API_TOKEN>`, når tokenet er sat.

## Kode

| Fil | Indhold |
|---|---|
| `src/madplan/profile.py` | Familien og reglerne (`Profile`, `PlanRules`) |
| `src/madplan/gluten.py` | Gluten-tjek: `safe`, `uncertain`, `contains` |
| `src/madplan/ingredients.py` | Læser en varedeklaration: nævner den gluten, og er den hel? |
| `src/madplan/allergens.py` | De 14 allergener: hvad en ingrediens og en ret har i sig |
| `src/madplan/allergy.py` | Tjek af en vare mod husstandens allergier |
| `src/madplan/admin.py` | Administratorens kald: husstande, brugere og links |
| `src/madplan/declarations.py` | Henter varedeklarationer hos butikkerne (uden login, gemt i 36 timer) |
| `src/madplan/night.py` | Henter alle varer, tilbud og varedeklarationer hver nat fra kl. 1.30, roligt og uden login |
| `src/madplan/catalogue.py`, `shelves.py` | Gemmer nattens varer i én SQLite-fil, og søger i dem efter husstandens regler |
| `src/madplan/pictures.py` | Små varebilleder (240 px WebP), hentet én gang fra butikkernes egne billedservere |
| `src/madplan/recipes.py` | Glutenfri opskrifter og madpakker |
| `src/madplan/own_recipes.py` | Husstandens egne opskrifter: læser teksten og tjekker for gluten |
| `src/madplan/web/icons.js` | Hvilket ikon en vare får. Billedet laves af `scripts/make_goods.js` |
| `src/madplan/planner.py` | Ugeplanen |
| `src/madplan/kostraad.py` | Tjek mod kostrådene |
| `src/madplan/shopping.py` | Indkøbslisten |
| `src/madplan/favourites.py` | Faste favoritter og regler, fx laktosefri mælk fra Arla og 3-lags toiletpapir |
| `src/madplan/menus.py`, `fields.py`, `drink_words.py` | Menuerne under Indkøb, deres felter, og hvad der er øl, sodavand og vin |
| `src/madplan/groceries.py` | Daglivarer: faste varer, søgning, valg af vare og pris |
| `src/madplan/basket.py` | Prissammenligning, lager, gluten pr. vare, fyld kurv |
| `src/madplan/stores.py` | Forbindelsen til handle-mcp (hostet URL eller lokalt) |
| `src/madplan/demo.py` | Falske butiksdata til test og app-udvikling |
| `src/madplan/api.py` | HTTP API'et, og serverer appen |
| `src/madplan/web/` | Appen (PWA til iPhone og Android). Flag og kort: `places.js`, kilder i `icons/LICENSES.txt` |
| `scripts/make_flags.js` | Tegner flagene i ét billede, når et land kommer til |

## Vigtigt

- Gluten-tjekket læser butikkens varedeklaration på nettet, ikke pakken i hånden. Den kan være
  forældet, så kig altid på pakken af nye forarbejdede varer. Appen skriver, når et svar bygger på
  varedeklarationen, og viser den. Mel, gryn og flager skal altid være mærket glutenfri. Står der kun "kan indeholde spor af gluten",
  er varen fin ifølge Sundhedsstyrelsen, også brød og bagværk.
- handle-mcp er uofficielt og bruger butikkernes egne hjemmeside-API'er, så det kan gå i stykker,
  når butikkerne ændrer noget. Det kan aldrig bestille eller betale: det gør I selv.

## Data fra andre

Varer, som butikkens ingrediensliste lader være i tvivl om, slås op på
[Open Food Facts](https://world.openfoodfacts.org) med stregkoden. Data er under
[ODbL](https://opendatacommons.org/licenses/odbl/1-0/). Svaret kan kun udelukke en vare, aldrig godkende den.

## Home Assistant

Indstillinger → Home Assistant laver en nøgle, der kun kan læse aftenens ret (`GET /read/tonight`),
og viser opsætningen. Nøglen hører til én husstand og kan slettes samme sted.
