# Sæt det op på en Contabo-server

Alt kører i Docker på én server: handle-mcp (butikkerne) og vores madplan-API i projektet
`madplan`, og Caddy, som giver HTTPS, i projektet `proxy`. Caddy er delt, så andre projekter på
serveren kan bruge den samme indgang. Intet af madplan er installeret direkte på serveren.
handle-mcp er kun synligt inde på serveren, aldrig på internettet, fordi det har jeres butikslogin.

```
App (iPhone/Android)  --HTTPS-->  Caddy  -->  madplan API  --MCP-->  handle-mcp  -->  nemlig / BilkaToGo
```

Tid: ca. 30 minutter. Pris: Contabos mindste Cloud VPS er rigeligt.

## 1. Bestil serveren

- Contabo **Cloud VPS** (den mindste), billede **Ubuntu 24.04**, region **EU (Tyskland)**.
- Vælg login med SSH-nøgle, hvis du kan. Ellers et stærkt kodeord.
- Notér serverens IP-adresse.

## 2. Et domæne

Appen skal tale med serveren over HTTPS, og det kræver et navn.

- Har I et domæne: lav en A-record, fx `madplan.jeresdomæne.dk`, der peger på IP-adressen.
- Ellers gratis: opret et navn på [duckdns.org](https://www.duckdns.org) og sæt IP-adressen ind.

## 3. Klargør serveren

Log ind (`ssh root@<IP>`) og kør:

```sh
apt update && apt upgrade -y
apt install -y docker.io docker-compose-v2 docker-buildx
docker network create web          # fælles net mellem Caddy og projekterne
ufw allow 22 && ufw allow 80 && ufw allow 443 && ufw --force enable
```

## 4. Hent koden

Repoet er privat. Lav et "fine-grained personal access token" på GitHub med læseadgang til
`madplan` (Settings → Developer settings), og:

```sh
git clone https://<dit-token>@github.com/Andreas563/madplan.git
cd madplan
cp .env.example .env
nano .env
```

Udfyld `.env`:

- `MADPLAN_API_TOKEN` og `HANDLE_MCP_TOKEN`: to forskellige lange tilfældige koder.
  Lav dem med `openssl rand -hex 32`.
- `HANDLE_STORES=nemlig,bilkatogo`. REMA 1000 afviser servere uden for
  Danmark ("not available in your region"), se "Hvis noget driller".

## 5. Log ind i butikkerne (én gang)

Det gør I i appen under **Indstillinger → Butikker → Log ind**, når den kører (trin 7). Kodeordet bruges kun til
dette ene login og gemmes ikke. Kun den "session", butikken giver tilbage, gemmes (i en
Docker-volume). `server/madplan-login <butik>` gør det samme fra en terminal.

REMA 1000 har siden december 2026 et bot-tjek på login, som vi ikke omgår. Priser og tilbud virker
uden login, men kurven kan ikke fyldes. Indkøbslisten linker i stedet til hver vare hos REMA 1000.
Afviser REMA et login på den måde, skjuler appen loginknappen et døgn, så ingen taster
kodeord forgæves. BilkaToGo kræver en dansk IP-adresse, se "Hvis noget driller".

På bilkatogo.dk skal I én gang have valgt **hjemmelevering** (ikke
afhentning), så læser handle-mcp leveringsprisen derfra.

nemlig-sessionen holder ca. et år. Når den udløber, logger I ind igen i appen.

## 6. Start

```sh
docker compose up -d --build                     # madplan
cd server/proxy
cp sites/madplan.caddy.example sites/madplan.caddy
nano sites/madplan.caddy                         # skriv dit domæne
docker compose up -d                             # Caddy (HTTPS)
curl https://<dit-domæne>/health
```

Svarer den `{"status":"ok","store_mode":"url"}`, kører det. Den interaktive API-dokumentation
(`/docs`) er slået fra på serveren, når `MADPLAN_PUBLIC_URL` er sat, så fremmede ikke får et kort over
alle kald. Se den på din egen computer med `uv run madplan serve`.

Prøv med rigtige butikker:

```sh
T=<din MADPLAN_API_TOKEN>
curl -H "Authorization: Bearer $T" -X POST https://<dit-domæne>/plans -H 'content-type: application/json' -d '{}'
```

## 7. Læg appen på telefonen

Sæt `MADPLAN_PUBLIC_URL=https://<dit-domæne>` i `.env` (passkeys er bundet til adressen).
Åbn `https://<dit-domæne>` på den første telefon med det samme efter opstarten, og opret
en passkey. Den første passkey låser appen til jer, og I får en genoprettelseskode, som kun vises
den ene gang: gem den. (Indtil da kan enhver, der kender adressen, sætte appen op. Gør det derfor
straks, og del ikke adressen før. Er det sket, så slet `auth.json` i volumen `madplan-data` og
start forfra.) Partnerens telefon tilføjes med **Indstillinger → Del madplanen med din partner**, som giver et
link, der virker én gang. Læg appen på hjemmeskærmen: på iPhone i Safari med Del → **Føj til hjemmeskærm**,
på Android i Chrome med ⋮ → **Installer app**.

Vil du invitere venner, så gør din egen passkey til administrator:
`docker compose exec madplan madplan admin`. Se "Administrator" i README.md.

Appen kommer fra samme server og adresse som API'et, så der skal ikke sættes noget ekstra op
(heller ikke `MADPLAN_CORS_ORIGINS`).

## 8. AI-forslag (valgfrit)

Uden en nøgle er AI slået fra, og resten af appen virker som altid. Sådan slås det til:

1. Opret en konto på [platform.claude.com](https://platform.claude.com), og køb kredit under
   **Billing** (mindst 5 dollars). Lad automatisk genopfyldning være slået fra.
2. Lav en nøgle under **API keys**. Nøglen vises kun én gang. Send den aldrig i en chat eller mail.
3. På serveren: `nano .env`, sæt nøglen ind efter `ANTHROPIC_API_KEY=`, og gem.
4. `chmod 600 .env && docker compose up -d`.

Så er der en knap, **✨ Få forslag med AI**, under Indstillinger og når I vælger en ret.

- **Pris**: under 5 øre pr. forslag med standardmodellen `claude-haiku-5-5`. Serveren stopper ved
  `MADPLAN_AI_MONTHLY_USD` (1 dollar om måneden). `MADPLAN_AI_MODEL=claude-sonnet-5-6` giver måske
  bedre opskrifter, men koster 20 gange så meget pr. ord.
- **Hvem**: kun husstanden, der ejer serveren. Andre husstande kan hverken se eller bruge knappen.
- **Hvad sendes**: ønsket og navnene på appens indbyggede retter. Familiens navne, sygdom, telefonnumre
  og mailadresser fjernes fra ønsket først. Profil, egne opskrifter og butikslogin sendes aldrig.
- **Gluten**: AI'en afgør intet. Dens egne "glutenfri" slettes, og opskriften går gennem samme faste
  tjek som jeres egne.
- **Slå fra**: tøm `ANTHROPIC_API_KEY`, kør `docker compose up -d`, og slet nøglen i Claude Console.

## Flere projekter på samme server

- `docker-overblik` viser alle projekter, deres containere, hukommelse og diskplads.
- Hvert projekt har sin egen mappe med en `docker-compose.yml` og et `name:` øverst, så dets
  containere, netværk og data ikke blandes med de andres.
- Et projekt, der skal kunne nås udefra, går på netværket `web` og får en lille fil i
  `server/proxy/sites/`. Genindlæs med
  `docker compose exec caddy caddy reload --config /etc/caddy/Caddyfile` i `server/proxy`.
- Kun `proxy` må bruge `ports:`. Docker går uden om firewallen (ufw), så en port, der åbnes med
  `ports:`, er åben for hele internettet.

## Drift

- **Tests**: `docker compose run --rm --build test`.

- **Token til udgivelse** (én gang): lav et "fine-grained" token kun til `madplan` med **Actions: Read-only**,
  og gem det på serveren (indsæt det, tryk Enter og Ctrl-D):
  `mkdir -p ~/.config/madplan && (umask 077; cat > ~/.config/madplan/github-token)`.
  Forny det, når det udløber.
- **Opdatering**: `server/udgiv`. Den venter, til GitHubs test af den nyeste `main` er grønne, bygger,
  genstarter og tjekker, at appen svarer. Svarer den ikke, kommer de gamle images tilbage (data rulles
  ikke tilbage). Kun én udgivelse kan køre ad gangen, og testene køres ikke igen på serveren. Butikscontainerne genstartes kun, når noget i dem er ændret.
  Appen er væk i cirka 20 sekunder. Er den åben imens, venter den og prøver selv igen, undtagen når
  noget skal i kurven. Butikkoden (handle-mcp og mcp-proxy, med alt de bygger på) er låst og opdateres
  aldrig af sig selv.
- **Opdatering af butikkoden**: et månedligt tjek siger til, når der er nyt. Ret versionerne i
  `deploy/handle-mcp.lock` eller `deploy/mcp-proxy.lock`, hent nye hashes med
  `uv pip compile --universal --python-version 3.12 --generate-hashes` og kør testene. Et nyt
  handle-mcp-nummer skal også stå i `src/madplan/config.py`, `stores.py` og `skills/madplan/README.md`.
- **Opdatering af appens grundsystem**: de to images i `Dockerfile` er låst til et bestemt digest og får ikke
  sikkerhedsrettelser af sig selv. Det månedlige tjek siger til. Ret begge Dockerfiler samtidig. Byggeværktøjet
  står i `deploy/build.lock` (hentes som ovenfor), og appens pakker i `uv.lock` (`uv lock --upgrade-package <navn>`).
- **Andre familier** bruger containeren `handle-mcp-guest`, som ikke kan nå jeres butikslogin. Deres data
  ligger i `households/` i volumen `madplan-data`, og deres egne butikslogin (`vault.json`) er krypteret.
- **Plads**: en familie fylder ca. 2 MB om året. Opskrifter, ikoner, tilbud og varedeklarationer ligger
  ét sted for alle. Hver dag pakker appen selv gemte priser og sletter dem, der hører til en madplan, som
  ikke blev købt og sluttede for over 30 dage siden. Madplaner, ønsker og køb slettes aldrig af sig selv.
  Det, der vokser, er Dockers byggefiler efter hver opdatering. De deles med serverens andre projekter,
  så ryd kun op i hånden: `docker builder prune --filter until=168h` (næste bygning tager lidt længere).
- **Alle varer** gemmes i `catalogue.sqlite` (ca. 30-50 MB) og hentes hver nat fra kl. 1.30. Første gang sker det, når
  serveren starter. nemlig's varedeklarationer læses én ad gangen og tager op til 3 timer. **Billeder** ligger i
  `pictures/`, højst 200 MB, og dem, ingen har set i 90 dage, slettes. Begge dele kan slettes og hentes igen.
- **Tilbud** gemmes i `offers.json.gz` (jeres butikker) og `offers-guests.json.gz` (de andre familiers) i
  volumen `madplan-data` og hentes hver morgen, dansk tid. De kan slettes uden tab: så hentes de igen.
- **Logs**: `docker compose logs -f madplan handle-mcp`. Hver nat skriver appen antal varer og læste
  varedeklarationer pr. butik, og aldrig noget om husstandene. Administratorsiden viser det samme.
- **Backup**: appen kopierer selv husstandenes data til volumen `madplan-backup`, højst en gang i
  timen og kun når noget er ændret. Varer, billeder, tilbud, priser og varedeklarationer er ikke med:
  de hentes igen. Over 1 GB i alt slettes de ældste. Butikslogin (`handle-logins`) er ikke med.
  Kopierne ligger på samme server, så de hjælper ikke, hvis serveren eller disken går tabt.
  Se dem: `docker compose exec madplan ls -l /backup`. Læg en tilbage (vælg filen):
  `docker compose stop madplan`, så
  `docker run --rm -v madplan_madplan-data:/d -v madplan_madplan-backup:/b alpine tar xzf /b/FIL -C /d`,
  og `docker compose up -d madplan`.
  En husstand, du sletter, ligger stadig i ældre kopier, også i øjebliksbilleder hos udbyderen. Lægger du
  en gammel kopi tilbage, kommer husstanden og dens adgang med, så slet den igen.
- **Alarm**: fejler nattens hentning eller sikkerhedskopien, ser administratorerne det øverst i appen,
  til det er lukket eller løst. Har de slået **Påmindelser** til, får telefonen også en besked (kl. 8-22,
  højst en om dagen).
- **Sikkerhed**: del aldrig `.env`. handle-mcp har ingen port ud mod internettet. Skulle I
  senere ville bruge handle-mcp direkte fra Claude, så åbn det kun bag HTTPS og med
  `HANDLE_MCP_TOKEN`.

## Hvis noget driller

- `Kunne ikke nå handle-mcp`: tjek `docker compose logs handle-mcp`, og at de to
  `HANDLE_MCP_TOKEN` er ens (de læses fra samme `.env`).
- En butik svarer med login-fejl: kør trin 5 igen for den butik.
- **BilkaToGo og REMA 1000 svarer "403" til servere i udlandet** (testet december 2026). nemlig.com
  virker fint. Løsningen er at sende de to butikkers trafik ud gennem en maskine derhjemme, som er
  på Tailscale (fx Home Assistant): slå **Advertise exit node** til på den, godkend den i Tailscale
  (Machines → ⋯ → Edit route settings → Use as exit node), og kør
  `server/dansk-ip start <maskinens 100.x-adresse>`. nemlig og resten af serveren går stadig direkte.
  `server/dansk-ip status` viser, om butikkerne svarer; `stop` slår det fra igen.
