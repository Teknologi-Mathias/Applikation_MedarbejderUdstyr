# IN-BASE – arkitektur

IN-STORE MDM (tidligere IN-BASE; teknisk hedder exe, installer og mapper stadig IN-BASE,
så den centrale opdatering virker) er en slank MDM-app: Telefoner (klargøring, overblik, Find telefon, Lås op,
automatisk opdatering af styrings-appen) plus administration (brugere, moduladgang,
central opdatering). Den fulde app med onboarding, offboarding, kalender, arbejdsoverblik
og Ønsker & Udvikling er arkiveret i git (tag `v1.0.6-fuld`, gren `arkiv/fuld-app`).

## Lag

```
main.py ─► app/bootstrap.py (bygger Tjenester oven på Supabase)
             │
 UI          app/ui/            vinduer, sider, dialoger
             │  kalder kun ▼
 Services    app/services/      forretningsregler (MDM, login, præferencer, opdatering)
             │  bruger ▼                         ▲ bruger
 Domain      app/domain/        telefoner, adgang, brugernavne, opdateringsregler
             │
 Repositories app/repositories/ base.py (grænseflader) + supabase/
             │                  + json/ (små lokale filer på pc'en)
 Infrastructure app/infrastructure/ stier, logning, opdatering, mdm/ (QR + klargøringsserver),
                                     database/ (konfiguration, forbindelse, SQL-migreringer)
 Server       supabase/functions/  Edge Functions til brugeradministration
 Telefon      android/             IN-BASE Klargøring (Device Owner-app)
```

Regler:
* UI indeholder ingen forretningsregler, ingen filadgang og ingen SQL.
* Services får deres repositories via konstruktøren (se `bootstrap.py`) og
  kender kun grænsefladerne i `repositories/base.py` – aldrig Supabase. Tests bruger
  små falske repositories (`tests/hjaelp.py`).
* Alle Supabase-kald ligger i `app/repositories/supabase/`; oversættelsen
  domæne ↔ kolonner kun i `mapping.py`. Forbindelse og konfiguration kun i
  `app/infrastructure/database/`. Ingen direkte PostgreSQL-forbindelse (ville omgå RLS).
* Domænet kender hverken UI, filer eller databaser.
* Fejl fra datalaget er typede (`app/repositories/fejl.py`) og vises ens via
  `app/ui/fejl.py`; uventede fejl logges i `Lokal/Logs/in-base.log`.

## Vigtigste indgangspunkter

| Hvad | Hvor |
|---|---|
| Opstart | `main.py` |
| Services sættes sammen | `app/bootstrap.py` |
| Telefoner (regler, koder, statusser) | `app/domain/mdm_enhed.py` |
| Telefoner (handlinger, klargøring, CSV) | `app/services/mdm_service.py` |
| Telefoner (sider og dialoger) | `app/ui/mdm_side.py`, `app/ui/mdm_dialoger.py` |
| QR-kode og klargøringsserver | `app/infrastructure/mdm/` |
| Styrings-appen på telefonen | `android/app/src/main/java/dk/instore/inbase/klargoering/` |
| Navigation (faner, tandhjul, forbindelse) | `app/ui/hovedvindue.py` (`SIDER`), `app/ui/topbjaelke.py` |
| Generisk tabelside (søgning, filtre) | `app/ui/liste_side.py` |
| Overblik (nøgletal, "Senest set", forældet app) | `app/domain/mdm_enhed.py` (`overblik`), `app/ui/mdm_side.py` (`Noegletal`) |
| Moduladgang | `app/domain/adgang.py` |
| Login og adgangskoder | `app/services/auth_service.py` (`SupabaseAuthService`) |
| Brugernavnsregler | `app/domain/bruger.py` |
| Login-alias (brugernavn → Supabase Auth) | `app/repositories/supabase/mapping.py` (`login_alias`) |
| Brugeradministration (server) | `supabase/functions/admin-create-user`, `admin-manage-user` |
| Brugerkartotek (UI) | `app/ui/bruger_side.py` |
| Tema | `app/ui/theme.py` |
| Central opdatering, skemavagt | `app/domain/opdatering.py`, `app/services/opdatering_service.py`, `app/infrastructure/opdatering.py`, `tools/udgiv_version.py` |
| Baggrundskald (UI fryser ikke) | `app/ui/baggrund.py` |
| Én instans pr. bruger | `app/ui/enkelt_instans.py` |
| Datatrafik (måling i loggen) | `app/infrastructure/database/trafik.py` |
| Backup + gendannelsestest | `scripts/backup_supabase.ps1` |
| Database | `app/infrastructure/database/`, `app/repositories/supabase/` |
| Opsætning og drift | `docs/SUPABASE_OPSAETNING.md`, `docs/MDM_OPSAETNING.md` |

## Nyt modul (senere udvidelse)

1. Domæne, service og repository i de respektive mapper; repositoryets grænseflade i
   `repositories/base.py`; servicen bygges i `bootstrap.py` og lægges på `Tjenester`.
2. Modulnavnet i `app/domain/adgang.py` (`MODULER`) og i check-betingelsen på
   `user_profiles.module_access` (migrering 010/020) + RLS med `inbase_has_module(...)`.
3. Modulets sider i `SIDER` i `app/ui/hovedvindue.py` (bliver faner i topbjælken) – siden
   skal have `opdater()` (hentes, når den vises) og evt. `ryd()` (ved log ud).

## Login, session og adgang

* Login med brugernavn + adgangskode. `SupabaseAuthService` normaliserer
  brugernavnet; `SupabaseKontoRepository` oversætter det til kontoens interne,
  ikke-leveringsbare login-alias (`hafra@brugere.in-base.invalid`), fordi
  Supabase Auth kun logger på med e-mail/telefon. Supabase Auth kontrollerer
  koden; aliaset forlader aldrig repository-laget.
* Adgang kræver en AKTIV profil i `user_profiles` (`inbase_is_member()`,
  migrering 005). Rollen læses altid fra databasen.
* Sessionen ligger kun i hukommelsen (`persist_session=False`). Hovedvinduet
  kalder hvert minut – i baggrunden – `auth.kontroller_session()` (én lille
  profilforespørgsel; hvert 5. minut, mens vinduet er skjult). Er sessionen udløbet,
  kontoen deaktiveret, eller rollen/moduladgangen ændret, kastes `SessionUdloebetFejl`,
  og hovedvinduet logger ud på én fælles måde (`ui/fejl.py` →
  `saet_session_haandtering`): åbne dialoger lukkes, timeren stoppes, data
  fjernes fra siderne, log på vises.
* Andre brugeres konti administreres kun af Edge Functions (servernøglen er
  aldrig i klienten). Den første administrator oprettes med
  `inbase_bootstrap_first_admin()` i SQL Editor – der findes ingen standardbruger.

## Adgang pr. modul

Administratorer ser alt. Andre brugere har en liste af moduler på profilen
(`user_profiles.module_access`, migrering 010). Listen sættes under Indstillinger →
Brugere → Moduladgang. NULL betyder ingen moduler (migrering 028). Reglerne ligger i
`app/domain/adgang.py`.

* Moduler uden adgang vises med 🔒 i menuen. I stedet for siden vises `LaastSide`,
  og modulets data hentes ikke. En bruger uden moduler starter på Indstillinger.
* Låsen gælder også i databasen (`inbase_has_module('telefoner')` i RLS og RPC'er).
  Modulet giver fuld adgang til telefonerne (også sletning af arkiverede).
* Kun administratorer har Indstillinger → Brugere og Opdateringer.
* Ændrer en administrator adgangen, logges brugeren ud ved næste sessionstjek,
  ligesom ved rolleskift.

## Telefoner (MDM)

Driftstelefoner registreres ved ERP-enhedsnavn (fx ISM589, unikt) og klargøres med
QR-kode direkte fra IN-BASE – uden server. Drift: [MDM_OPSAETNING.md](MDM_OPSAETNING.md).

* `android/` er IN-BASE Klargøring, en lille Device Owner-app i Java. Den bygges
  til `assets/mdm/inbase-klargoering.apk` (`scripts/byg_klargoering_apk.ps1`) og
  pakkes med i programmet. Den låser telefonen, skjuler apps, sætter baggrund,
  installerer FL-UPDATE og melder tilbage.
* QR-koden (`infrastructure/mdm/qr.py`) indeholder downloadadressen på pc'en,
  APK'ens SHA-256, Wi-Fi og ekstra-data (enhedsnavn, engangskode, FL-UPDATE-link).
* `infrastructure/mdm/lokal_server.py` er en midlertidig http-server (port 8765).
  Den kører kun, mens klargøringsvinduet er åbent. Rapporten fra telefonen kræver
  engangskoden og flyttes til UI-tråden med et Qt-signal.
* Supabase: én række pr. telefon (`mdm_devices`, migrering 007-027).
* **Telefonens tjek** (`Sporing.java`, RPC `inbase_mdm_phone_checkin`): telefonen kan
  ikke kaldes udefra (ingen push), så den spørger selv – hvert 15. minut (fra
  styrings-app 8.4; det korteste, Androids JobScheduler tillader), ved oplåsning eller
  forkert mønster (højst hvert 5. minut), i laderen (højst hvert 15. minut) og ved
  opstart. Svaret fortæller, om IN-BASE har bedt om position, oplåsning eller en ny
  styrings-app. "Senest set" skrives højst hvert 10. minut (migrering 027).
* IN-BASE henter telefonlisten, når siden åbnes – ikke hvert minut. Mens Find
  telefon/Lås op venter, hentes kun den ene telefon hvert 30. sekund.
* Google Android Management API blev fravalgt, fordi Google siden oktober 2025
  ikke tillader interne løsninger (kvote 0 uden godkendelse).
* **Senere serverflytning:** telefonernes Supabase-URL er bagt ind i APK'en
  (`R.string.supabase_url`). En flytning kræver først en styrings-app, der kan få en ny
  adresse tilsendt i tjekkets svar – med fallback til Supabase – og som rulles ud, før
  den gamle adresse lukkes.

## Central opdatering og skemavagt

* **Skemavagt:** `schema_migrations` (migrering 019) og `KRAEVET_SKEMA` i
  `app/__init__.py`. `bootstrap.klargoer` kalder `inbase_client_requirements()` før log
  på; er databasen ældre, stopper programmet (`KompatibilitetsFejl`).
  `min_client_version` tvinger gamle klienter til at opdatere, før de skriver.
* **Udgivelse:** administratorsiden *Indstillinger → Opdateringer*
  (`app/ui/opdatering_side.py`): træk installeren ind → `OpdateringService.kontroller_pakke`
  (filnavn, version i exe-filen, størrelse, kontrolsum, følgefil `.json` med skemakrav og
  commit, nyere end alt udgivet, databasen har skemaet) → `udgiv` uploader i baggrunden til
  den private Storage-bucket `releases` og registrerer den i `app_releases` som *pilot*;
  `frigiv` gør den *stabil* (evt. gradvis, `rollout_percent`), `tilbagetraek` stopper den.
  `tools/udgiv_version.py` er reserven med samme service. Regler for valg, udrulning,
  rollback og tvang: `app/domain/opdatering.py`.
* **Klient:** tjek ved log på og hver 4. time i baggrunden; en frivillig opdatering
  hentes med det samme (SHA-256 kontrolleres, `.part` + rename) og vises som knap i
  menuen; tvungen opdatering vises som blokerende dialog. "Opdater og genstart" frigiver
  instanslåsen, starter Inno-installeren stille (`/OPDATERING=1`) og lukker. Installeren
  har `AppMutex=IN-BASE-Instans` og starter programmet igen.
* **Pilotkanal** pr. bruger (`user_profiles.update_channel`, sættes af administratorer);
  klientens version meldes efter log på (`inbase_report_client`) og vises under
  Indstillinger → Brugere.

## Kendte begrænsninger

* Ingen offline: uden forbindelse vises en fejl, og intet gemmes lokalt.
* Telefonerne svarer først ved deres næste tjek (op til ca. 15 minutter, længere når
  Android udskyder jobbet i dvale, og først når de har net).
* Den centrale opdatering bruger SHA-256 fra `app_releases` (kun administratorer kan
  skrive) – installeren er ikke kodesigneret endnu. En administratorkonto kan derfor
  udgive til alle; beskyt administratorkonti godt.
* Domænet bruger lokal tid uden tidszone; den konverteres til/fra timestamptz
  i `mapping.py` (forudsætter samme tidszone på pc'erne).
