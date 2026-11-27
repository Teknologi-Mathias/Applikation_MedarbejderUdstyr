"""Alle stier programmet bruger, samlet ét sted.

- KONFIG_FIL (%APPDATA%\\IN-BASE\\.env): forbindelsen til Supabase (URL og
  offentlig nøgle). Læses af app/infrastructure/database/config.py.
- LOKAL_MAPPE: data, der hører til denne pc – log-filer, hentede opdateringer
  og huskede klargøringsindstillinger. Den færdige .exe bruger
  %LOCALAPPDATA%\\IN-BASE (aldrig mappen inde i/ved siden af programmet, som
  kan være skrivebeskyttet); fra kildekoden bruges Lokal/ i projektet.
  Kan flyttes med INBASE_LOKAL.

Databasen (Supabase) er den eneste fælles datakilde.
"""
import os
import sys
from pathlib import Path

ER_FROSSET = getattr(sys, "frozen", False)

if ER_FROSSET:
    # Mappen hvor .exe-filen ligger.
    PROGRAM_MAPPE = Path(sys.executable).resolve().parent
    # PyInstaller pakker medfølgende filer (assets) ud i en midlertidig mappe.
    RESSOURCE_MAPPE = Path(getattr(sys, "_MEIPASS", PROGRAM_MAPPE))
else:
    PROGRAM_MAPPE = Path(__file__).resolve().parents[2]
    RESSOURCE_MAPPE = PROGRAM_MAPPE

_APPDATA = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
_LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")

KONFIG_MAPPE = _APPDATA / "IN-BASE"
KONFIG_FIL = KONFIG_MAPPE / ".env"

LOKAL_MAPPE = Path(
    os.environ.get("INBASE_LOKAL")
    or (_LOCALAPPDATA / "IN-BASE" if ER_FROSSET else PROGRAM_MAPPE / "Lokal")
)

# Filer i den lokale mappe.
LOG_MAPPE = LOKAL_MAPPE / "Logs"
MDM_LOKAL_FIL = LOKAL_MAPPE / "mdm_klargoering.json"   # huskede klargøringsindstillinger
OPDATERING_MAPPE = LOKAL_MAPPE / "Opdateringer"         # hentede installere + installerlog

ASSETS_MAPPE = RESSOURCE_MAPPE / "assets"
