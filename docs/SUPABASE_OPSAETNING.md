# IN-BASE med Supabase – opsætning og drift

Vejledning til projektets ejer. Følg trinene i rækkefølge første gang.
Intet i IN-BASE ændrer skemaet, sletter data eller opretter administratorer af
sig selv – alt herunder er bevidste, manuelle handlinger.

| Del | Hvor |
|---|---|
| SQL-migreringer | `app/infrastructure/database/migrations/001`–`030` |
| Backup + gendannelsestest | `scripts/backup_supabase.ps1` (afsnit 13) |
| Edge Functions | `supabase/functions/admin-create-user`, `admin-manage-user` |
| Klientkonfiguration | `%APPDATA%\IN-BASE\.env` på hver pc |

**I kodebasen vs. manuelt:** Migreringer, Edge Functions og klient er færdige
i kodebasen. *Du* skal selv køre migreringerne i SQL Editor, rette
Auth-indstillingerne, deploye Edge Functions og oprette den første
administrator (trin 1, 2, 4 og 5). Det kan programmet ikke – og må ikke.

## Sådan virker login (brugernavn + adgangskode)

Brugerne logger på med **brugernavn** (fx `HAFRA`, `MASAN`, `SADAH`) og
adgangskode – ingen e-mail, ingen bekræftelsesmails, ingen
gendannelse via mail.

* Brugernavnet normaliseres altid: mellemrum fjernes, og der bruges STORE
  bogstaver (`" hafra"` = `HAFRA`). Det er unikt uanset store/små bogstaver,
  2-40 tegn (A-Z, 0-9, `.`, `-`, `_`) og er den identitet, der vises i
  programmet og står ved fx oprettede telefoner og udgivelser.
* Supabase Auth kan kun logge på med e-mail eller telefon. Hver konto har
  derfor et **internt login-alias**, som IN-BASE beregner ud fra
  brugernavnet: `HAFRA` → `hafra@brugere.in-base.invalid`. `.invalid` er et
  reserveret topdomæne (RFC 2606) – der kan aldrig sendes post dertil.
  Aliaset vises ikke i programmet, bruges ikke til kommunikation og er ikke
  brugerens private eller arbejdsmail.
* **Supabase Auth kontrollerer adgangskoden** – IN-BASE gemmer, hasher eller
  logger aldrig adgangskoder eller tokens. Sessionen ligger kun i
  hukommelsen (skrives ikke til disk) og fornyes automatisk.
* Forkert kode, ukendt brugernavn og deaktiveret konto giver **samme**
  besked, så login ikke afslører, hvilke brugernavne der findes.
* Reglen for aliaset står tre steder og skal være ens:
  `app/repositories/supabase/mapping.py` (`login_alias`),
  `supabase/functions/_shared/admin.ts` (`loginAlias`) og migrering 005
  (`inbase_login_alias`).

## 1. Opret databasen (SQL Editor)

Dashboard → **SQL Editor** → **New query**. Indsæt og kør hver fil for sig,
i denne rækkefølge, og tjek at hver giver "Success":

> **IN-BASE 2.0 (ren MDM):** En ny database bygges stadig med alle filer i rækkefølge.
> 006, 014–018 og 020–023 hørte til de fjernede moduler (onboarding, offboarding,
> Ønsker & Udvikling, kalender); 028 fjerner deres tabeller og funktioner igen. Den
> fulde app ligger i git (tag `v1.0.6-fuld`).

1. `001_initial_schema.sql` – tabeller, nøgler, statusser, versionstrigger.
2. `002_rls_policies.sql` – privilegier og Row Level Security.
3. `003_rpc_functions.sql` – beskyttede funktioner (gem sag, slet sag, gem
   skabelon, brugerliste).
4. `004_seed_standarder.sql` – de bevidste standarder: 4 områder, 4
   arbejdsgangsskabeloner, 2 mailskabeloner, 6 påmindelsesregler. Ingen
   forretningsdata. Kan køres igen uden dubletter.
5. `005_brugernavn_login.sql` – login med brugernavn, aktive/deaktiverede
   brugere, ny procedure for første administrator, e-mail fjernes fra
   profilerne. Flytter eksisterende konti over på login-aliasset (se
   "Fra e-mail- til brugernavnslogin" nedenfor).
6. `006_oensker_udvikling.sql` – tabeller, RLS og funktioner til Ønsker & Udvikling.
7. `007_mdm_enheder.sql` – tabellen `mdm_devices` og funktionerne til Telefoner
   (MDM). Kun administratorer har adgang (se docs/MDM_OPSAETNING.md).
8. `008_mdm_lokal_klargoering.sql` – Telefoner klargøres lokalt fra IN-BASE
   (statusser og felter uden Google AMAPI).
9. `009_mdm_nulstillingskode.sql` – nulstillingskode pr. telefon (kun administratorer).
10. `010_moduladgang.sql` – adgang pr. modul på brugerprofilen (Indstillinger → Brugere →
    Moduladgang). Telefoner åbnes for brugere med modulet.
11. `011_aaben_opsaetning.sql` – alle brugere ændrer skabeloner (i deres moduler),
    påmindelser og Organisation. Brugere, moduladgang, backup/slettepolitik og
    permanent sletning er stadig kun for administratorer.
12. `012_mdm_mail_og_signering.sql` – Telefoner: om telefonen har firma-mail (kan slås til/fra
    med en ændringskode) og styrings-appens signeringsnøgle, kun for administratorer
    (se docs/MDM_OPSAETNING.md).
13. `013_mdm_arkiv.sql` – Telefoner: "Fjern fra listen" arkiverer i stedet for at slette
    (Telefoner → Arkiv), så nulstillingskoden bevares, og telefonen kan gendannes.
14. `014_arbejdsspor.sql` – parallelle arbejdsspor: opgaver får nøgle, spor, afdeling,
    forudsætninger, betingelse og planlagt tidspunkt; sager får HR's behov (`needs`);
    brugere får afdelinger (`roles`, sættes af administratorer via `inbase_set_roles`).
    Kun tilføjelser – ingen data ændres eller slettes.
15. `015_seed_standarder.sql` – standarderne igen (genereret), nu med onboarding-
    skabelonerne "Onboarding – arbejdsspor" (+ FM/DM). De gamle onboarding-
    standarder fra 004 deaktiveres (slettes ikke). Kan køres igen uden dubletter.
16. `016_udstyrsprofiler.sql` – standardprofiler for udstyr pr. stilling
    (`app_settings.udstyrsprofiler`, tom som standard). Medlemmer må ændre nøglen
    (Indstillinger → Organisation). Kun tilføjelser; kan køres igen. Indtil den er
    kørt, kan kun administratorer gemme Organisation.

17. `017_loennr_foer_kontrakt.sql` – onboardingskabelonerne: "Lønnr. tildelt" er en
    HR-opgave i kandidatfasen, og kontrakten venter på den (lønnr. står på
    kontrakten). Ny skabelonversion; sager påvirkes ikke. Kan køres igen.

18. `018_enkelt_onboardingflow.sql` – ny standardskabelon "Onboarding" (5 opgaver,
    alle stillinger); de tidligere arbejdsspor-standarder deaktiveres (slettes
    ikke). Sletning af skabeloner: RPC `inbase_delete_workflow_template` (modultjek)
    og delete for mails og påmindelser. Sager påvirkes ikke. Kan køres igen.

19. `019_opdatering_og_skemaversion.sql` – skemaversion (`schema_migrations`, registrerer
    001–019 som kørt – **kør derfor 001–018 først**), krav til klienten
    (`inbase_client_requirements`, også før log på), delt signatur for aktive/arkiv,
    central opdatering (`app_releases`, privat Storage-bucket `releases`, højst 50 MB pr.
    fil) og opdateringskanal + klientversion på brugerne. Kun tilføjelser; kan køres
    igen. Krævet af IN-BASE 0.10 og nyere – en nyere klient mod en ældre database
    stopper med en besked.

20. `020_kalender.sql` – Kalender (fase 1): egne kalendere og begivenheder med
    gentagelser, påmindelser og import. Modulet `kalender` (slået til for alle – også
    brugere med valgte moduler). Tabellerne kan kun bruges gennem RPC'erne
    `inbase_calendar_*`. Opretter tabeller; kør den kun én gang.

21. `021_kalender_deling.sql` – Kalender (fase 2): deling med personer (kun
    ledig/optaget, se detaljer, redigere) i `calendar_shares`. Titler maskeres i
    databasen ("Optaget"); private begivenheder ses kun af ejeren. Administratorer ser
    alle kalendere og kan – ligesom ejeren – dele, fjerne delinger og slette. Opretter en
    tabel; kør den kun én gang (efter 020).

22. `022_kalender_alle_ser_alle.sql` – Kalender forenklet: alle ser alle kalendere med
    alle detaljer (private stadig som "Optaget"); kun ejeren ændrer, administratorer
    kan slette. Delingen fra 021 fjernes (delinger slettes, dele-RPC'erne droppes;
    tabellen bliver stående tom), og kalendere med samme farve får hver sin. Kør den
    kun én gang (efter 021).

23. `023_minut_tjek.sql` – Minut-tjekket i ét kald (`inbase_tick`): profil og signaturer
    for sager, kalender, indstillinger og skabeloner. Klienten henter kun det ændrede
    (mindre egress på Free-planen). Bruges kun af IN-BASE 1.x.

24. `024_mdm_find_telefon.sql`, 25. `025_mdm_laas_op.sql`, 26. `026_mdm_app_opdatering.sql` –
    telefonernes anonyme tjek: Find telefon, Lås skærmlåsen op og automatisk opdatering
    af styrings-appen (se docs/MDM_OPSAETNING.md). `KRAEVET_SKEMA = 26`.

27. `027_mdm_tjek_hvert_kvarter.sql` – "Senest set" skrives højst hvert 10. minut (før:
    hver time), så det passer med styrings-app 8.4's tjek hvert 15. minut. Samme funktion
    og samme svar – kan køres med det samme.

28. `028_mdm_oprydning.sql` – IN-BASE 2.0: fjerner tabeller og funktioner for
    onboarding/offboarding, Ønsker & Udvikling, kalender og det gamle minut-tjek.
    **Kør den først, når alle pc'er kører IN-BASE 2.0** (Indstillinger → Brugere →
    Version) – IN-BASE 1.x holder op med at virke bagefter. Tag en backup først. Den
    stopper selv, hvis en aktiv bruger har meldt en 1.x-version inden for 30 dage.
    Telefoner, brugere og central opdatering røres ikke.

29. `029_mdm_app_pakker.sql` – installér en app (fx FL-UPDATE) på én telefon ad gangen
    (Telefoner → Handling → Installér FL-UPDATE…). Kun den telefon, der er bedt om det, får
    "pakke" i svaret på sit tjek; styrings-app 8.4 og ældre ignorerer den – kan køres med det
    samme. Kræver styrings-app 8.5 på telefonen for at virke.
30. `030_mdm_app_pilot.sql` – pilot: en ny styrings-app udgives først kun til udvalgte telefoner
    (Telefoner → Opdater telefoner → Udgiv til udvalgte telefoner…). Telefonernes tjek får blot
    en anden version tilbudt – virker med styrings-app 8.0+ uden ændringer. Kør efter 029.

Kør aldrig filerne igen på en database, hvor de allerede er anvendt (bortset
fra 004, 015, 016, 017, 018 og 019). Fremtidige ændringer kommer som nye filer `030_...`,
og **hver ny migrering slutter med**
`insert into public.schema_migrations (version, name) values (30, '030_...') on conflict do nothing;`.
Afhænger klienten af migreringen, hæves `KRAEVET_SKEMA` i `app/__init__.py` (se
docs/RELEASE.md, "Central opdatering"). Tag en backup før hver migrering (afsnit 13).

### Fra e-mail- til brugernavnslogin (hvis 001-004 allerede er kørt)

Har du allerede kørt 001-004 og oprettet en administrator med e-mail, så kør
blot 005 og 006. 005 flytter alle konti, der har en IN-BASE-profil, over på
deres login-alias og normaliserer brugernavnene. Herefter logger du på med
brugernavnet (fx `MASAN`) og den **samme** adgangskode som før.

* Giver 005 advarslen *"Eksisterende konti kunne ikke flyttes til
  login-aliasset"*, har SQL Editor ikke fået lov til at ændre `auth.users`.
  Så er det nemmest at starte forfra med brugerne (programmet er ikke i
  produktion): slet de gamle konti under **Authentication → Users**, og opret
  den første administrator igen efter trin 5.
* Brugernavne, der ikke overholder de nye regler (fx starter med `.`), får
  005 til at fejle. Ret dem først i `user_profiles`, eller slet kontoen.

## 2. Auth-indstillinger

Dashboard → **Authentication**:

* **Sign In / Providers → "Allow new users to sign up": SLÅ FRA.** Så kan
  ingen oprette sig selv; konti oprettes kun af administratorer i IN-BASE.
  (Selv hvis nogen fik en konto, har den ingen adgang uden en aktiv
  IN-BASE-profil.)
* **Lad e-mail-udbyderen (Email provider) være slået TIL.** Login-aliasset er
  teknisk set en e-mail-/adgangskodekonto – uden udbyderen blokeres alle
  logins ("Email logins are disabled"). Der sendes aldrig mails.
* **Minimum password length: 8** (samme krav som IN-BASE og Edge Functions).
* "Confirm email" er uden betydning: kontiene oprettes bekræftede.

## 3. Fjern resterne fra forbindelsestesten

1. SQL Editor: `drop table if exists public.integration_probe;`
2. **Authentication → Users**: find testkontoen (e-mailen i
   `SUPABASE_TEST_EMAIL` i projektets gamle `.env`) → ⋯ → **Delete user**.
   Slet kun denne konto. Den må ikke genbruges som administrator.
3. Slet linjerne `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`,
   `SUPABASE_TEST_EMAIL`, `SUPABASE_TEST_PASSWORD` fra projektets `.env`
   (forbindelsestesten er fjernet fra kodebasen). Navnene bruges ikke af IN-BASE.

## 4. Deploy Edge Functions

Funktionerne er den eneste vej til at oprette, nulstille, (de)aktivere,
ændre rolle på og slette ANDRE brugeres konti. De bruger servernøglen, som
kun findes på Supabases server. **Deploy dem igen, hver gang filerne i
`supabase/functions/` ændres** – den nye klient kalder handlinger
(`set_active`, `set_role`), som ældre udgaver ikke kender.

1. Installér Supabase CLI (fx `scoop install supabase`, eller hent
   `supabase_windows_amd64.tar.gz` fra github.com/supabase/cli/releases).
2. I projektmappen:
   ```
   supabase login
   supabase link --project-ref <projekt-ref>
   supabase functions deploy admin-create-user admin-manage-user --use-api
   ```
   `--use-api` lader Supabase bygge funktionerne – Docker er ikke nødvendig.
   `supabase/config.toml` sætter `verify_jwt = false`; funktionerne validerer
   selv sessionen (`auth.getUser`) og tjekker, at kalderen er **aktiv**
   administrator i `user_profiles`.
3. Servernøglen: `SUPABASE_URL` og projektets service-/secret-nøgle stilles
   automatisk til rådighed for funktionerne. Melder en funktion "Serveren
   mangler sin service-nøgle", så sæt den eksplicit (Project Settings → API
   Keys → *Secret keys*):
   ```
   supabase secrets set INBASE_SERVICE_KEY=<secret key>
   ```
   Secret-nøglen må **aldrig** i `.env` på en pc, i koden eller i `.exe`.

## 5. Den første administrator (engangsprocedure)

1. **Authentication → Users → Add user → Create new user**:
   * E-mail: login-aliasset for dit brugernavn, fx
     `masan@brugere.in-base.invalid` (brugernavnet med små bogstaver +
     `@brugere.in-base.invalid`).
   * En stærk adgangskode (mindst 8 tegn).
   * **"Auto Confirm User" slået til.**
2. SQL Editor (kører som projektejer – funktionen kan ikke kaldes fra appen
   eller API'et):
   ```sql
   select public.inbase_bootstrap_first_admin('MASAN', 'Dit Navn');
   ```
   Funktionen finder Auth-kontoen ud fra aliasset og opretter profilen som
   administrator. Den afvises, hvis der allerede findes en aktiv
   administrator – det er ikke en permanent genvej. Ingen bliver automatisk
   administrator, og der findes ingen standardbruger (`admin/admin` er fjernet).
3. Start IN-BASE og log på med `MASAN` og adgangskoden.
4. Herefter oprettes ALLE andre brugere fra IN-BASE (trin 7).

## 6. Konfiguration på hver pc

**Med installeren sker det automatisk.** `scripts\build_windows.ps1` tager
URL og publishable-nøgle fra projektets `.env` (kun de to værdier), og
installeren lægger dem i `%APPDATA%\IN-BASE\.env` – men kun hvis brugeren
ikke allerede har filen. Den overskrives aldrig ved opgradering og slettes
ikke ved afinstallation. Den ligger ikke i selve `IN-BASE.exe`.

Skal en pc pege på et andet projekt, eller kører du appen uden installer,
så opret/ret filen `%APPDATA%\IN-BASE\.env` manuelt
(fx `C:\Users\<navn>\AppData\Roaming\IN-BASE\.env`):

```
INBASE_SUPABASE_URL=https://<projekt-ref>.supabase.co
INBASE_SUPABASE_ANON_KEY=sb_publishable_<offentlig nøgle>
```

Værdierne findes under Project Settings → API Keys (*Publishable key*).
PowerShell:

```powershell
New-Item -ItemType Directory -Force "$env:APPDATA\IN-BASE" | Out-Null
@"
INBASE_SUPABASE_URL=https://<projekt-ref>.supabase.co
INBASE_SUPABASE_ANON_KEY=sb_publishable_<offentlig nøgle>
"@ | Set-Content -Encoding utf8 "$env:APPDATA\IN-BASE\.env"
```

* IN-BASE afviser at starte med en secret-/service_role-nøgle.
* Mangler filen, viser IN-BASE en fejl med stien (der findes ingen lokal datakilde).
* Fra kildekoden læses også `.env` i projektmappen (kun under udvikling).
* Logfiler: `%LOCALAPPDATA%\IN-BASE\Logs\in-base.log` (færdig app). Der logges
  brugernavne, men aldrig adgangskoder eller tokens.

## 7. Brugere

Alt sker under **IN-BASE → Indstillinger → Brugere** (kun administratorer).
Knapperne kalder Edge Functions, som selv tjekker, at du er aktiv
administrator – en almindelig bruger kan ikke oprette brugere eller tildele
sig selv (eller andre) administratorrettigheder, heller ikke uden om programmet.

* **Opret:** brugernavn (fx `HAFRA`), evt. visningsnavn, rolle og en
  **midlertidig kode** (mindst 8 tegn). Giv brugernavn og kode til brugeren
  ad en sikker vej (helst hver for sig). Ved første log på skal brugeren
  vælge sin egen kode. Bag knappen opretter `admin-create-user` Auth-kontoen
  med login-aliasset (bekræftet, ingen mail) og præcis én profil med samme
  UUID. Fejler profilen, slettes den nye konto igen; er en tidligere
  oprettelse afbrudt (konto uden profil), fuldføres den ved næste forsøg.
* **Nulstil adgangskode:** ny midlertidig kode; brugeren skal vælge en ny ved
  næste log på. (Der er bevidst ingen "glemt kode"-mail – kontakt en
  administrator.)
* **Egen kode:** brugeren skifter selv kode under Indstillinger → Generelt
  (kræver den nuværende kode).
* **Deaktivér / aktivér:** en deaktiveret bruger mister *straks* adgangen til
  alle data (databasens `inbase_is_member()` kræver en aktiv profil), kontoen
  spærres i Supabase Auth (kan hverken logge på eller forny sin session), og
  et åbent IN-BASE logger selv brugeren ud inden for et minut. Historikken
  bevares. Foretræk deaktivering frem for sletning.
* **Skift rolle:** Administrator ↔ Bruger. Ændres en brugers rolle, mens
  vedkommende er logget på, logges brugeren ud og skal logge på igen.
* **Slet:** sletter Auth-kontoen og profilen.
* **Moduladgang:** hvilke moduler en almindelig bruger ser (i dag kun Telefoner).
  Administratorer har altid adgang til alt.

Man kan ikke deaktivere, slette eller ændre rolle på sig selv, og der skal
altid være mindst én **aktiv** administrator (tjekkes af Edge Functions og af
en trigger i databasen).

## 8. Afprøvning med to brugerprofiler

1. Pc/Windows-bruger A: start IN-BASE, log på som administratoren.
2. Opret brugeren `TEST.BRUGER` (rolle Bruger) med en midlertidig kode.
3. Pc/Windows-bruger B (med sin egen `%APPDATA%\IN-BASE\.env`): log på med
   `test.bruger` og den midlertidige kode → vælg ny kode.
4. B ser Telefoner med 🔒. A giver B modulet Telefoner (Brugere → Moduladgang) → B
   logges ud ved næste sessionstjek, logger på igen og ser nu telefonerne.
5. B kan ikke se *Brugere*/*Opdateringer* og får afslag, hvis B forsøger at ændre
   roller eller moduladgang – afslaget kommer fra databasen, ikke kun fra knapperne.
6. A deaktiverer `TEST.BRUGER` → B logges ud inden for et minut og kan ikke
   logge på igen. Slet eller deaktivér test.bruger, når afprøvningen er færdig.

Samme pc, to profiler: start én IN-BASE, log ud (sidebar), log på som den anden.

## 9. Gamle lokale data (JSON)

De gamle JSON-data overføres ikke og er afviklet, og JSON-tilstanden er fjernet i
IN-BASE 2.0. Ligger der stadig gamle filer på en pc, slettes de manuelt efter jeres
slettepolitik: `Data\*.json`, `Data\Backup\` og `Lokal\Offline\`.

## 10. (udgået) Nulstil forretningsdata

Nulstillingen af onboarding-/offboardingdata er fjernet sammen med modulerne
(migrering 028 fjerner tabellerne). Den ligger i git-arkivet (`v1.0.6-fuld`).

## 11. Byg Windows-appen

```
.venv\Scripts\activate
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm MedarbejderUdstyr.spec           # mappe: dist\IN-BASE\IN-BASE.exe
dist\IN-BASE\IN-BASE.exe --selvtest                      # exit-kode 0 = OK (se loggen)
```

Test mappe-udgaven på en pc med `%APPDATA%\IN-BASE\.env`. Derefter evt. én fil:

```
set INBASE_ONEFILE=1
pyinstaller --noconfirm MedarbejderUdstyr.spec           # dist\IN-BASE.exe
```

Appen kræver hverken Python, database-adgangskode eller servernøgle.
Installeren lægger `%APPDATA%\IN-BASE\.env` på plads, hvis den mangler (se
afsnit 6); den indlejres ikke i .exe-filen. Logs skrives i `%LOCALAPPDATA%\IN-BASE`.

## 12. Test

| Kommando | Kræver | Dækker |
|---|---|---|
| `python -m unittest discover -s tests -t .` | intet | domæne, MDM-service, QR/klargøringsserver, brugernavnsregler, moduladgang, central opdatering, konfiguration, mapping, Auth-service (falske repositories), brugerflade (offscreen) |
| `python tools/lokal_testdatabase.py` + `set INBASE_LOKAL_PGRST_URL=http://127.0.0.1:3999` + `python -m unittest tests.test_supabase_lokal` | Docker | repositories + SQL + RLS mod en lokal PostgreSQL/PostgREST: brugere og moduladgang, deaktivering, central opdatering, telefonernes anonyme tjek, konvertering af gamle e-mail-konti (005), administratorregler i SQL |
| `tests.test_supabase_e2e` (se filens docstring) | Docker + Supabase CLI (`supabase start` + `supabase functions serve`) | Auth-login med brugernavn, Edge Functions, oprettelse/nulstilling/deaktivering/sletning, to "pc'er" |

Den lokale testdatabase kører kun i Docker-containere på din pc – aldrig mod
Supabase-projektet. E2E-testen opretter og sletter konti og kører kun med
`INBASE_E2E_OPRET_BRUGERE=1`. Brug den mod en lokal `supabase start` eller et
separat testprojekt – aldrig mod produktionsdata.

## 13. Backup og gendannelse (Supabase Free har ingen automatisk backup)

`scripts\backup_supabase.ps1` (kun projektets ejer; kræver kun Docker Desktop – `pg_dump`
køres i en PostgreSQL-container, ingen Supabase CLI) laver en fuld kopi som **lokale
filer på pc'en** **og beviser, at den kan gendannes**:

```powershell
$env:INBASE_BACKUP_MAPPE = "D:\IN-BASE-backup"     # et sted med begrænset adgang
.\scripts\backup_supabase.ps1                       # eller VS Code-tasken "Backup: Supabase"
```

* Forbindelsesstrengen: Dashboard → **Connect** → *Session pooler* (indeholder
  databasens adgangskode). Den indtastes skjult, når scriptet spørger (eller sættes i
  `$env:INBASE_BACKUP_DB_URL` for den ene PowerShell-session) og skrives aldrig til disk.
* Pr. kørsel en mappe `yyyy-MM-dd_HHmm` med `schema.sql` (produktionens skema i
  `public` – til sammenligning med migreringerne), `data_public.sql` (alle
  IN-BASE-data – også MDM-signeringsnøglen og nulstillingskoderne), `data_auth.sql`
  (konti inkl. kode-hashes – følsom) og `manifest.json` (kontrolsummer, rækker pr.
  tabel, testresultat). De 12 nyeste beholdes (`-Behold`). IN-BASE har ingen egne
  databaseroller, så der er ingen rolle-dump.
* **Gendannelsestest:** en midlertidig container (samme PostgreSQL-hovedversion)
  får stubben + alle migreringer, `data_public.sql` indlæses, og rækkerne
  sammenlignes tabel for tabel. Fejler indlæsningen, afviger produktionens skema fra
  migreringerne – ret det, før næste migrering køres. En mappe **uden**
  `manifest.json` er ikke verificeret. Udviklingsdatabasen (docker compose) røres ikke.
* **Hvornår:** mindst ugentligt og altid før en migrering. Gem gerne en kopi uden for
  pc'en (krypteret). Gratis projekter pauses efter 7 dage uden aktivitet.

**Gendannelse** (fx til et nyt projekt efter et nedbrud – tjek, at du er i det rigtige
projekt). Samme vej som gendannelsestesten afprøver:

1. Kør migreringerne 001–023 i det nye projekt (afsnit 1).
2. Tøm standarddataene, som migreringerne lægger ind (SQL Editor):
   ```sql
   do $x$ declare t text; begin
     for t in select tablename from pg_tables where schemaname = 'public' loop
       execute format('truncate table public.%I cascade', t); end loop;
   end $x$;
   ```
3. Indlæs data fra backupmappen (PowerShell, kun Docker kræves – brug samme
   PostgreSQL-hovedversion som i `manifest.json`):
   ```powershell
   $env:INBASE_DB_URL = "<Session pooler-forbindelsesstreng til det nye projekt>"
   docker run --rm -e INBASE_DB_URL -e PGOPTIONS="-c session_replication_role=replica" `
     -v "D:\IN-BASE-backup\<yyyy-MM-dd_HHmm>:/ud" postgres:15-alpine `
     sh -c 'psql --dbname=$INBASE_DB_URL -v ON_ERROR_STOP=1 -1 -f /ud/data_public.sql'
   ```
4. Konti: indlæs `data_auth.sql` på samme måde. Fejler det (en anden Supabase-version
   af `auth`), oprettes brugerne igen (afsnit 5 og 7) – telefonerne er intakte.
5. Deploy Edge Functions (afsnit 4), og ret `%APPDATA%\IN-BASE\.env` på pc'erne, hvis
   projektets URL er ændret.

## Kendte begrænsninger

* **Ingen offline:** uden forbindelse vises en fejl; intet gemmes lokalt.
* **Backup** tages ikke af Supabase Free (og projektet sættes på pause efter en uge
  uden aktivitet) – brug `scripts\backup_supabase.ps1` (afsnit 13).
* **Tidszone:** tidspunkter vises i pc'ens lokale tid (forudsætter dansk tid).
* **Ingen selvbetjent "glemt kode":** en administrator nulstiller koden.
* **Login-aliasset** er afprøvet med en lokal stub, ikke mod Supabase Auth
  selv. Afviser Supabase Auth en dag `.invalid`-adresser ved oprettelse,
  skal domænet ændres samme tre steder (se "Sådan virker login") FØR der
  oprettes brugere – eksisterende konti skal så flyttes.
* **Deaktivering mens brugeren arbejder:** data lukkes med det samme, men
  programmet logger først brugeren ud ved næste kontrol (højst ca. et minut).
