# IN-STORE MDM (tidligere IN-BASE)

**Telefoner (MDM) og administration.**
Klargøring, overblik og fjernhjælp til firmaets driftstelefoner – uden egen
server og uden ekstern MDM-tjeneste.

Moduler:

* **Telefoner (MDM)** – registrerer driftstelefoner ved ERP-enhedsnavn, klargør
  dem med QR-kode direkte fra IN-BASE, viser status og version, Find telefon,
  Lås skærmlåsen op og udgiver nye versioner af styrings-appen til alle
  telefoner. Telefonerne tjekker selv ind (hvert 15. minut, ved oplåsning og i
  laderen). Se [docs/MDM_OPSAETNING.md](docs/MDM_OPSAETNING.md).
* **Indstillinger** – tema, notifikationer og adgangskode samt (for
  administratorer) brugere, moduladgang og central opdatering af IN-BASE.

Nye moduler kan tilføjes igen (menuen i `app/ui/hovedvindue.py`, moduladgangen i
`app/domain/adgang.py`). Den fulde app med onboarding, offboarding, kalender,
arbejdsoverblik og Ønsker & Udvikling er arkiveret i git: tag `v1.0.6-fuld` og
grenen `arkiv/fuld-app`.

Data ligger i en fælles **Supabase**-database. Arkitekturen er beskrevet i
[docs/ARKITEKTUR.md](docs/ARKITEKTUR.md), opsætning og drift af Supabase i
[docs/SUPABASE_OPSAETNING.md](docs/SUPABASE_OPSAETNING.md) og databaselaget i
[app/infrastructure/database/README.md](app/infrastructure/database/README.md).

## Kom i gang (udvikling)

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Konfiguration (se `.env.example`) i `%APPDATA%\IN-BASE\.env` eller – under
udvikling – `.env` i projektmappen:

| Variabel | Betydning |
|---|---|
| `INBASE_SUPABASE_URL` | Projektets URL, `https://<ref>.supabase.co`. |
| `INBASE_SUPABASE_ANON_KEY` | Den OFFENTLIGE publishable/anon-nøgle (aldrig secret/service_role). |
| `INBASE_LOKAL` | Lokal mappe til log, hentede opdateringer og klargøringsindstillinger (standard: `Lokal/`, færdig app: `%LOCALAPPDATA%\IN-BASE`). |

Uden konfiguration starter IN-BASE ikke (der findes ingen lokal datakilde). Log på sker med brugernavn (fx `HAFRA`) og adgangskode – Supabase
Auth kontrollerer koden via et internt login-alias, og der bruges ingen e-mail.
Der findes ingen standardbruger; den første administrator oprettes efter
docs/SUPABASE_OPSAETNING.md (afsnit 5).

## Tests

```
python -m unittest discover -s tests -t .
```

Testene bruger små falske repositories (`tests/hjaelp.py`) og midlertidige
mapper og rører aldrig rigtige data. UI-testene kører offscreen. Integrationstests mod en lokal database i Docker og mod en
lokal Supabase er beskrevet i docs/SUPABASE_OPSAETNING.md, afsnit 12.

## Struktur

```
main.py                         Opstart: logning → services → skemavagt → log på → vindue
app/
  bootstrap.py                  Bygger alle services oven på Supabase
  session.py                    Hvem er logget ind
  domain/                       Regler uden I/O: mdm_enhed.py, adgang.py, bruger.py, opdatering.py
  services/                     Det eneste UI'en kalder: mdm_service.py, auth_service.py,
                                indstillinger_service.py, opdatering_service.py
  repositories/                 base.py (grænseflader), fejl.py,
    supabase/                   ALLE Supabase-kald + mapping.py (domæne ↔ kolonner)
    json/                       små lokale filer på pc'en (huskede klargøringsindstillinger)
  infrastructure/               stier.py, logning.py, opdatering.py, database/ (konfiguration,
                                forbindelse, SQL-migreringer)
    mdm/                        QR-kode og midlertidig klargøringsserver
  ui/                           Vinduer, sider og dialoger
supabase/functions/             Edge Functions: admin-create-user, admin-manage-user
android/                        IN-BASE Klargøring: Android-styrings-app (bygges til assets/mdm/)
tests/                          unittest-tests (+ SQL-tests og Supabase-stub i tests/sql/)
docs/ARKITEKTUR.md              Lag, indgangspunkter og begrænsninger
```

## Data, adgang og sikkerhed

* **Supabase** er den eneste fælles datakilde. Telefonerne taler kun med
  databasen gennem afgrænsede RPC'er med deres egen nøgle.
* **Adgang** håndhæves i databasen (Row Level Security): kun aktive brugere med
  modulet Telefoner (og administratorer) ser telefonerne; kun administratorer
  opretter brugere, giver moduladgang og udgiver nye versioner af IN-BASE.
* **Brugere** oprettes af en administrator i programmet (Edge Function med
  servernøgle – aldrig i klienten) og vælger egen kode ved første log på.
* **Ingen offline:** uden forbindelse vises en fejl, og intet gemmes lokalt.
* **Backup:** `scripts\backup_supabase.ps1` dumper databasen og afprøver gendannelsen
  i en midlertidig Docker-container (Supabase Free tager ingen backup) – se
  docs/SUPABASE_OPSAETNING.md, afsnit 13.

## Byg Windows-program og installer

Ret versionen i `app/__init__.py` (`__version__`) og kør:

```powershell
.\scripts\build_windows.ps1
```

Resultatet er `release\IN-BASE-Setup-v<version>.exe` + SHA-256-kontrolsum. Med
`-Udgiv` lægges den også i den centrale opdatering (pilotkanalen); klienterne
opdaterer sig selv, når den frigives (`tools\udgiv_version.py frigiv <version>`).
Opsætning, afprøvning og fejlfinding: [docs/RELEASE.md](docs/RELEASE.md).
Installeren lægger forbindelsen til Supabase (URL + offentlig nøgle fra
projektets `.env`) i `%APPDATA%\IN-BASE\.env`, hvis filen mangler – den ligger
ikke i selve .exe-filen og overskrives aldrig ved opgradering.

## Logo og ikon

* `assets/IN-STORE-MDM-ikon.svg` – programikonet (huset fra IN-STORE-logoet med en telefon).
* `assets/IN-BASE.ico` – Windows-ikonet (16–256 px), lavet ud fra ikonet med
  `python tools/lav_ikon.py`. Filnavnet bevares, fordi installer og spec peger på det.
* `assets/IN-STORE_logo_RGB-positiv.png` – firmalogoet. De gamle IN-BASE-logoer
  (`IN-BASE-logo.svg`, `IN-BASE-ikon.svg`, `IN-BASE logo.png`) bruges ikke længere.

Programmets viste navn står i `APP_NAVN` i `app/__init__.py`. Exe-fil, installer
(`IN-BASE-Setup-v*.exe`), `%APPDATA%\IN-BASE` og instans-låsen hedder stadig IN-BASE –
ændres de, kan installerede pc'er ikke opdatere sig selv.
