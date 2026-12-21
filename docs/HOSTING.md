# Sæt det op på en Contabo-server

Alt kører på én server: handle-mcp (butikkerne), vores madplan-API og Caddy, som giver HTTPS.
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
curl -fsSL https://get.docker.com | sh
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
- `MADPLAN_DOMAIN`: dit domæne fra trin 2.
- `HANDLE_STORES=nemlig,bilkatogo` (tilføj `rema1000` hvis I vil have Køb & Hent med).

## 5. Log ind i butikkerne (én gang)

Koden gemmes ikke, kun den "session" butikken giver tilbage (gemt i en Docker-volume).
Kodeordet skrives skjult og ryger ikke i historikken:

```sh
docker compose build
read -p "nemlig e-mail: " E; read -sp "nemlig kodeord: " P; echo
docker compose run --rm -e HANDLE_NEMLIG_EMAIL="$E" -e HANDLE_NEMLIG_PASSWORD="$P" \
  handle-mcp uvx handle-mcp@latest login nemlig --from-env
unset P
```

Gør det samme for BilkaToGo (`HANDLE_BILKATOGO_EMAIL`, `HANDLE_BILKATOGO_PASSWORD`,
`login bilkatogo`). På bilkatogo.dk skal I én gang have valgt **hjemmelevering** (ikke
afhentning), så læser handle-mcp leveringsprisen derfra.

nemlig-sessionen holder ca. et år. Når den udløber, kører I bare kommandoen igen.

## 6. Start

```sh
docker compose up -d --build
curl https://<dit-domæne>/health
```

Svarer den `{"status":"ok","store_mode":"url"}`, kører det. Den interaktive API-dokumentation
ligger på `https://<dit-domæne>/docs`.

Prøv med rigtige butikker:

```sh
T=<din MADPLAN_API_TOKEN>
curl -H "Authorization: Bearer $T" -X POST https://<dit-domæne>/plans -H 'content-type: application/json' -d '{}'
```

## Drift

- **Opdatering**: `git pull && docker compose up -d --build`. handle-mcp henter selv nyeste
  version (`@latest`) ved hver genstart, så butiks-rettelser kommer af sig selv.
- **Logs**: `docker compose logs -f madplan handle-mcp`.
- **Backup**: profil og planer ligger i volumen `madplan-data`
  (`docker run --rm -v madplan_madplan-data:/d -v $PWD:/b alpine tar czf /b/backup.tgz -C /d .`).
- **Sikkerhed**: del aldrig `.env`. handle-mcp har ingen port ud mod internettet. Skulle I
  senere ville bruge handle-mcp direkte fra Claude, så åbn det kun bag HTTPS og med
  `HANDLE_MCP_TOKEN`.

## Uden Docker (alternativ)

Kører det hele på samme maskine, kan madplan starte handle-mcp selv:

```sh
MADPLAN_STORE_MODE=stdio MADPLAN_API_TOKEN=... uv run madplan serve --host 0.0.0.0
```

Butikslogin gøres så med `uvx handle-mcp@latest login nemlig --from-env` på maskinen.

## Hvis noget driller

- `Kunne ikke nå handle-mcp`: tjek `docker compose logs handle-mcp`, og at de to
  `HANDLE_MCP_TOKEN` er ens (de læses fra samme `.env`).
- En butik svarer med login-fejl: kør trin 5 igen for den butik.
- Butikkerne kan i sjældne tilfælde afvise servere uden for Danmark. Virker det ikke fra
  Tyskland, så skriv, så finder vi en løsning (fx en lille maskine derhjemme).
