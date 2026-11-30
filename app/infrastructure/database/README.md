# Database (Supabase / PostgreSQL)

Supabase er IN-BASE's fælles datakilde. Opsætning og drift:
[docs/SUPABASE_OPSAETNING.md](../../../docs/SUPABASE_OPSAETNING.md).

## Hvor ligger hvad?

| Fil | Indhold |
|---|---|
| `config.py` | Den ENESTE læsning af konfiguration (`%APPDATA%\IN-BASE\.env`, miljø). Afviser privilegerede nøgler. |
| `connection.py` | Det ENESTE sted, Supabase-klienten oprettes (én pr. kørsel, session kun i hukommelsen). |
| `trafik.py` | Måler datatrafikken pr. endpoint og skriver en opsummering i loggen hver time. |
| `migrations/001`–`005` | Skema, RLS/privilegier, brugere og login med brugernavn (internt login-alias), første administrator. |
| `migrations/007`–`013` | Telefoner (MDM): `mdm_devices`, lokal klargøring, nulstillingskode, moduladgang (`inbase_has_module`), firma-mail, signeringsnøgle, arkiv. |
| `migrations/019` | Skemaversion (`schema_migrations`), krav til klienten, central opdatering (`app_releases` + Storage `releases`), opdateringskanal pr. bruger. |
| `migrations/024`–`027` | Telefonernes anonyme tjek: Find telefon, Lås op, automatisk opdatering af styrings-appen, "senest set" hvert 10. minut. |
| `migrations/028` | Oprydning: onboarding/offboarding, Ønsker & Udvikling, kalender og minut-tjekket fjernes (IN-BASE 2.0). |
| `migrations/029` | Installér en app (fx FL-UPDATE) på én telefon ad gangen: `mdm_app_packages`, anmodning og svar på `mdm_devices` og "pakke" i telefonens tjek. |
| `migrations/030` | Pilot: ny styrings-app kun til udvalgte telefoner (`mdm_app_pilot`); telefonens tjek og hentning tilbyder piloten, hvis den gælder. |
| `../../repositories/supabase/` | ALLE kald til tabeller, RPC, Auth og Edge Functions. |
| `../../repositories/supabase/mapping.py` | Den ENESTE oversættelse domæne ↔ kolonner (feltkort). |
| `../../../supabase/functions/` | Edge Functions til brugeradministration (servernøgle kun dér). |
| `../../bootstrap.py` | Bygger services oven på Supabase-repositories. |

Migreringerne 006, 014–018 og 020–023 hørte til de fjernede moduler. De ligger
stadig her, så en ny database bygges op i samme rækkefølge som produktionen (028
fjerner deres tabeller og funktioner igen).

## Datamodel (efter 028)

```
auth.users ──1:1── user_profiles (brugernavn, rolle, active, module_access, tema,
                                   update_channel, client_version)
mdm_devices (én række pr. telefon: enhedsnavn, status, nulstillingskode, position,
             anmodninger og svar for Find telefon/Lås op, app_version, senest set)
mdm_app_release (én række: den udgivne styrings-app), mdm_signing_key
app_releases (IN-BASE-versioner), app_settings (min_klient_version), schema_migrations
```

## Skrivning

* Telefoner oprettes og ændres via `inbase_mdm_create_device` og
  `inbase_mdm_update_devices` (kun med modulet Telefoner; flere ændringer i ét kald).
  Læsning og sletning direkte (RLS: `inbase_has_module('telefoner')`).
* Telefonerne selv kalder kun de anonyme RPC'er `inbase_mdm_phone_checkin` og
  `inbase_mdm_phone_app` med deres nøgle (sha256 af "sporing:" + nulstillingskode).
  Ændres en af dem, skal signaturen og svaret forblive bagudkompatible – telefonerne i
  marken kalder dem med den version af styrings-appen, de har.
* Brugere oprettes, nulstilles, (de)aktiveres og slettes af Edge Functions; rolle,
  moduladgang og opdateringskanal via RPC'er (kun administratorer).

## Nyt felt – uden at duplikere databasekode

1. Ny migrering `0NN_<navn>.sql`: `alter table public.<tabel> add column ...;` – og til
   sidst `insert into public.schema_migrations (version, name) values (NN, '0NN_<navn>')
   on conflict do nothing;`. Hæv `KRAEVET_SKEMA` i `app/__init__.py` til NN, hvis
   klienten afhænger af kolonnen.
2. Én linje i det relevante feltkort i `repositories/supabase/mapping.py`,
   fx i `MDM_FELTER` – og i listen over tilladte felter i `inbase_mdm_update_devices`,
   hvis feltet kan ændres fra IN-BASE.
3. Feltet i domænet (`app/domain/mdm_enhed.py`).

Ny tabel/funktion: migrering (tabel + RLS-politik + grants), metode i et
repository i `repositories/supabase/`, evt. grænseflade i `repositories/base.py`
og valg i `bootstrap.py`.
