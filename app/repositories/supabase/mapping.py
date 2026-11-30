"""Oversættelse mellem domænet og Supabase-tabellerne – samlet ét sted.

Domænet bruger danske nøgler; her oversættes de til tabelrækker og tilbage via
feltkort: (domænenøgle, kolonne, konvertering). Kolonnenavne, tidspunkter og
UUID'er håndteres derfor kun her.

Nyt felt på en telefon:
  1. Ny migrering: alter table ... add column ... (app/infrastructure/database/migrations/).
  2. Én linje i MDM_FELTER nedenfor (og i inbase_mdm_update_devices, hvis det kan ændres).

Tidspunkter: domænet bruger lokal tid uden tidszone ("2026-10-22T14:03:00").
De gemmes som timestamptz og læses tilbage til samme lokale streng
(forudsætter samme tidszone på pc'erne – Danmark).
"""
import uuid
from dataclasses import asdict
from datetime import datetime

from app.domain.mdm_enhed import MdmEnhed
from app.domain.opdatering import Udgivelse
from app.repositories.fejl import ValideringsFejl

# ---------------------------------------------------------------------------
# Værdier
# ---------------------------------------------------------------------------


def til_tidspunkt(tekst) -> str | None:
    """Lokal tid ("2026-10-22T14:03:00") -> ISO med tidszone, til timestamptz."""
    if not tekst:
        return None
    try:
        tid = datetime.fromisoformat(str(tekst))
    except ValueError:
        return None
    if tid.tzinfo is None:
        tid = tid.astimezone()      # fortolkes som lokal tid
    return tid.isoformat()


def fra_tidspunkt(vaerdi) -> str:
    """timestamptz fra databasen -> lokal tid uden tidszone (domænets format)."""
    if not vaerdi:
        return ""
    tid = datetime.fromisoformat(str(vaerdi).replace("Z", "+00:00"))
    if tid.tzinfo is not None:
        tid = tid.astimezone().replace(tzinfo=None)
    return tid.isoformat(timespec="seconds")


def til_uuid(vaerdi) -> str | None:
    try:
        return str(uuid.UUID(str(vaerdi)))
    except (ValueError, TypeError):
        return None


def til_heltal(vaerdi) -> int:
    try:
        return int(float(str(vaerdi).strip() or 0))
    except ValueError as fejl:
        raise ValideringsFejl(f"'{vaerdi}' er ikke et helt tal.") from fejl


def _tekst_ind(v):
    return str(v or "")


def _tekst_ud(v):
    return v or ""


# konvertering: (til database, fra database)
TEKST = (_tekst_ind, _tekst_ud)
BOOL = (bool, bool)
HELTAL = (til_heltal, lambda v: int(v or 0))
TIDSPUNKT = (til_tidspunkt, fra_tidspunkt)
ID = (til_uuid, lambda v: str(v) if v else "")


def _til_raekke(data: dict, feltkort) -> dict:
    return {kolonne: konv[0](data.get(noegle)) for noegle, kolonne, konv in feltkort}


def _fra_raekke(raekke: dict, feltkort) -> dict:
    return {noegle: konv[1](raekke.get(kolonne)) for noegle, kolonne, konv in feltkort}


# ---------------------------------------------------------------------------
# Brugere og præferencer
# ---------------------------------------------------------------------------

# Supabase Auth logger på med e-mail. IN-BASE-brugere har derfor en intern,
# IKKE-leveringsbar adresse afledt af brugernavnet (".invalid" er reserveret
# og kan aldrig modtage post, RFC 2606). Aliaset vises aldrig og bruges aldrig
# til post. SAMME regel: inbase_login_alias() (migrering 005) og loginAlias()
# i supabase/functions/_shared/admin.ts. Ændres domænet, kan eksisterende
# konti ikke længere logge på.
LOGIN_ALIAS_DOMAENE = "brugere.in-base.invalid"


def login_alias(brugernavn: str) -> str:
    """Normaliseret brugernavn ("HAFRA") -> "hafra@brugere.in-base.invalid"."""
    return f"{brugernavn.strip().lower()}@{LOGIN_ALIAS_DOMAENE}"


def bruger_fra_profil(profil: dict) -> dict:
    """user_profiles-række -> brugerdict (som resten af programmet bruger)."""
    return {
        "id": profil.get("id", ""),
        "brugernavn": profil.get("username", ""),
        "navn": profil.get("display_name") or profil.get("username", ""),
        "rolle": profil.get("role", ""),
        "aktiv": bool(profil.get("active", True)),
        "oprettet": fra_tidspunkt(profil.get("created_at")),
        "skal_skifte_kode": bool(profil.get("must_change_password")),
        # None = standardmodulerne (migrering 010); ellers en liste af moduler.
        "moduler": (list(profil["module_access"])
                    if profil.get("module_access") is not None else None),
        # Central opdatering (migrering 019): kanal og senest kørte klientversion.
        "kanal": profil.get("update_channel") or "stabil",
        "klient_version": profil.get("client_version") or "",
        "klient_set": fra_tidspunkt(profil.get("client_seen_at")),
    }


PRAEFERENCE_FELTER = (
    ("tema", "theme", TEKST),
    ("windows_notifikationer", "windows_notifications", BOOL),
)


def praeference_til_raekke(praef: dict) -> dict:
    return {kolonne: konv[0](praef[noegle])
            for noegle, kolonne, konv in PRAEFERENCE_FELTER if noegle in praef}


def praeference_fra_raekke(raekke: dict) -> dict:
    return _fra_raekke(raekke, PRAEFERENCE_FELTER)


# ---------------------------------------------------------------------------
# Telefoner (mdm_devices, migrering 007-026)
# ---------------------------------------------------------------------------

# Telefonens svar (location, unlock_result): modtaget er databasens tidspunkt – til lokal tid.
SVAR = (lambda v: dict(v or {}),
        lambda v: {**v, "modtaget": fra_tidspunkt(v.get("modtaget"))} if v else {})

MDM_FELTER = (
    ("id", "id", ID),
    ("navn", "name", TEKST),
    ("telefonnummer", "phone_number", TEKST),
    ("note", "note", TEKST),
    ("status", "status", TEKST),
    ("producent", "manufacturer", TEKST),
    ("model", "model", TEKST),
    ("serienummer", "serial_number", TEKST),
    ("imei", "imei", TEKST),
    ("android_version", "android_version", TEKST),
    ("klargjort", "provisioned_at", TIDSPUNKT),
    ("nulstillingskode", "reset_code", TEKST),
    ("mail", "mail", BOOL),
    ("arkiveret", "archived_at", TIDSPUNKT),
    ("find_anmodet", "locate_requested_at", TIDSPUNKT),
    ("senest_set", "last_checkin_at", TIDSPUNKT),
    ("position", "location", SVAR),
    ("laas_op_anmodet", "unlock_requested_at", TIDSPUNKT),
    ("laas_op_klar", "unlock_ready", BOOL),
    ("laas_op_svar", "unlock_result", SVAR),
    ("app_version", "app_version", TEKST),
    ("pakke_anmodet", "package_requested", TEKST),
    ("pakke_anmodet_tid", "package_requested_at", TIDSPUNKT),
    ("pakke_svar", "package_result", SVAR),
    ("pakker", "packages", (lambda v: dict(v or {}), lambda v: dict(v or {}))),
    ("oprettet_af", "created_by_username", TEKST),
    ("oprettet", "created_at", TIDSPUNKT),
    ("opdateret", "updated_at", TIDSPUNKT),
)
_MDM_KOLONNE = {noegle: (kolonne, konv) for noegle, kolonne, konv in MDM_FELTER}


def mdm_fra_raekke(raekke: dict) -> MdmEnhed:
    return MdmEnhed.fra_dict(_fra_raekke(raekke, MDM_FELTER))


def mdm_app_fra_rpc(data) -> dict:
    """Den udgivne styrings-app (migrering 026) -> {"version_kode", "version", "udgivet", …}."""
    if not isinstance(data, dict) or not data:
        return {}
    return {"version_kode": int(data.get("version_code") or 0),
            "version": data.get("version_name") or "", "sha256": data.get("sha256") or "",
            "stoerrelse": int(data.get("size_bytes") or 0),
            "udgivet": fra_tidspunkt(data.get("published_at")),
            "udgivet_af": data.get("published_by") or ""}


def mdm_pilot_fra_rpc(data) -> dict:
    """Pilotudgivelsen (migrering 030) -> som mdm_app_fra_rpc + "enheder" (telefonernes id'er)."""
    info = mdm_app_fra_rpc(data)
    if info:
        info["enheder"] = [str(e) for e in data.get("devices") or []]
    return info


def mdm_pakker_fra_rpc(data) -> list[dict]:
    """Apps i Supabase (migrering 029) -> [{"pakke", "version_kode", "version", "sha256", …}]."""
    if not isinstance(data, list):
        return []
    return [{"pakke": d.get("package") or "", "version_kode": int(d.get("version_code") or 0),
             "version": d.get("version_name") or "", "sha256": d.get("sha256") or "",
             "stoerrelse": int(d.get("size_bytes") or 0),
             "udgivet": fra_tidspunkt(d.get("published_at")),
             "udgivet_af": d.get("published_by") or ""} for d in data if isinstance(d, dict)]


def mdm_til_rpc(felter: dict) -> dict:
    """{"navn": "ISM589", "klargjort": "2026-..."} -> {"name": "ISM589", "provisioned_at": "...+01:00"}.
    Tomme tidspunkter sendes som null."""
    return {_MDM_KOLONNE[k][0]: _MDM_KOLONNE[k][1][0](v) for k, v in felter.items()}


# ---------------------------------------------------------------------------
# Udgivne versioner (app_releases, migrering 019)
# ---------------------------------------------------------------------------

UDGIVELSE_FELTER = (
    ("version", "version", TEKST),
    ("kanal", "channel", TEKST),
    ("sti", "storage_path", TEKST),
    ("sha256", "sha256", TEKST),
    ("stoerrelse", "size_bytes", HELTAL),
    ("min_skema", "min_schema", HELTAL),
    ("tvungen", "mandatory", BOOL),
    ("noter", "notes", TEKST),
    ("udrulning", "rollout_percent", HELTAL),
    ("trukket_tilbage", "withdrawn", BOOL),
    ("commit", "commit_hash", TEKST),
)


def udgivelse_fra_raekke(raekke: dict) -> Udgivelse:
    return Udgivelse(**_fra_raekke(raekke, UDGIVELSE_FELTER),
                     oprettet=fra_tidspunkt(raekke.get("created_at")),
                     oprettet_af=raekke.get("created_by") or "")


def udgivelse_til_raekke(udgivelse: Udgivelse) -> dict:
    return _til_raekke(asdict(udgivelse), UDGIVELSE_FELTER)
