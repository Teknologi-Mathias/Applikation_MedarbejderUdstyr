"""Applikationens opsætning (composition root).

Her – og kun her – vælges konkrete implementeringer: hvilke repositories
services skal bruge. Brugerfladen får et færdigt Tjenester-objekt og kender
aldrig til databasen.

- byg_fra_konfiguration(): det programmet bruger. Mangler Supabase-
  konfigurationen, kastes en KonfigurationsFejl.
- byg_supabase_tjenester(): services oven på app/repositories/supabase/.
"""
import logging
from dataclasses import dataclass
from pathlib import Path

from app import session
from app.infrastructure import stier
from app.infrastructure.database.config import (
    DatabaseKonfiguration,
    KonfigurationsFejl,
    hent_konfiguration,
    mangler_tekst,
)
from app.repositories.fejl import OfflineFejl
from app.repositories.json.json_fil import JsonLokalFil
from app.services.auth_service import SupabaseAuthService
from app.services.indstillinger_service import IndstillingerService
from app.services.mdm_service import MdmService
from app.services.opdatering_service import OpdateringService

log = logging.getLogger(__name__)


@dataclass
class Tjenester:
    kilde: str                            # vises under Indstillinger, fx "Supabase (xyz.supabase.co)"
    auth: SupabaseAuthService
    indstillinger: IndstillingerService   # brugerens præferencer
    mdm: MdmService                       # Telefoner (MDM)
    opdatering: OpdateringService | None = None   # central opdatering (None i tests)


def byg_fra_konfiguration(konfig: DatabaseKonfiguration | None = None) -> Tjenester:
    """Bygger tjenesterne ud fra konfigurationen (app/infrastructure/database/config.py)."""
    konfig = konfig or hent_konfiguration()
    if not konfig.er_konfigureret:
        raise KonfigurationsFejl(mangler_tekst(konfig))
    from app.infrastructure.database.connection import opret_klient
    return byg_supabase_tjenester(opret_klient(konfig), stier.LOKAL_MAPPE,
                                  f"Supabase ({konfig.url.removeprefix('https://')})")


def byg_supabase_tjenester(klient, lokal_mappe: Path, kilde: str = "Supabase") -> Tjenester:
    """Services oven på Supabase. klient: supabase-klienten (eller en testklient)."""
    from app.repositories.supabase.konto_repository import SupabaseKontoRepository
    from app.repositories.supabase.mdm_repository import SupabaseMdmRepository
    from app.repositories.supabase.opdatering_repository import SupabaseOpdateringRepository
    from app.repositories.supabase.opsaetning_repository import SupabasePraeferenceRepository

    return Tjenester(
        kilde=kilde,
        auth=SupabaseAuthService(SupabaseKontoRepository(klient)),
        indstillinger=IndstillingerService(SupabasePraeferenceRepository(klient)),
        mdm=MdmService(SupabaseMdmRepository(klient),
                       JsonLokalFil(lokal_mappe / stier.MDM_LOKAL_FIL.name), session.bruger),
        opdatering=OpdateringService(SupabaseOpdateringRepository(klient),
                                     lokal_mappe / stier.OPDATERING_MAPPE.name),
    )


def klargoer(tjenester: Tjenester) -> None:
    """Kaldes én gang ved opstart (før log på): skemavagten.

    Er databasen ældre end klienten kræver, kastes KompatibilitetsFejl. Uden
    forbindelse fortsættes til log på (tjekkes igen efter log på). Skemaet
    ændres aldrig af programmet.
    """
    if tjenester.opdatering is None:
        return
    try:
        tjenester.opdatering.kontroller_skema()
    except OfflineFejl:
        log.warning("Skemaversionen kunne ikke kontrolleres (ingen forbindelse)")
