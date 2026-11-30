"""Fælles hjælp til tests: små falske repositories og færdigbyggede services.

Repositories i hukommelsen gør det samme som Supabase-RPC'erne, men uden
databasens adgangskontrol (rettigheder kontrolleres kun af services). Den rigtige
database testes i tests/test_supabase_lokal.py.
"""
import hashlib
import shutil
import tempfile
import unittest
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from app import session
from app.bootstrap import Tjenester
from app.domain import adgang
from app.domain.mdm_enhed import GEMTE_FELTER, INFOFELTER, MdmEnhed
from app.domain.tid import nu
from app.repositories.fejl import ForkertLoginFejl, ValideringsFejl
from app.repositories.json.json_fil import JsonLokalFil
from app.services.auth_service import ROLLE_ADMIN, SupabaseAuthService
from app.services.indstillinger_service import IndstillingerService
from app.services.mdm_service import MdmService

# Administratoren, som TjenesteTest opretter og logger på med.
ADMIN, ADMIN_KODE = "ADMIN", "admin-kode-1"


def dato(dage: int = 0) -> str:
    return (date.today() + timedelta(days=dage)).isoformat()


class FalskKontoRepository:
    """KontoRepository i hukommelsen: {id: profil} + adgangskoder i klartekst (kun tests)."""

    def __init__(self):
        self.profiler: dict[str, dict] = {}
        self.koder: dict[str, str] = {}
        self.aktuel: Optional[str] = None

    def _find(self, brugernavn: str) -> Optional[dict]:
        return next((p for p in self.profiler.values()
                     if p["brugernavn"].lower() == brugernavn.lower()), None)

    def log_ind(self, brugernavn: str, kode: str) -> str:
        profil = self._find(brugernavn)
        if profil is None or self.koder.get(profil["id"]) != kode:
            raise ForkertLoginFejl("Forkert brugernavn eller adgangskode.")
        self.aktuel = profil["id"]
        return profil["id"]

    def log_ud(self) -> None:
        self.aktuel = None

    def profil(self, bruger_id: str) -> Optional[dict]:
        profil = self.profiler.get(bruger_id)
        return dict(profil) if profil else None

    def alle_profiler(self) -> list[dict]:
        return [dict(p) for p in sorted(self.profiler.values(), key=lambda p: p["brugernavn"])]

    def katalog(self) -> list[dict]:
        return [{"brugernavn": p["brugernavn"], "navn": p["navn"]}
                for p in self.alle_profiler() if p["aktiv"]]

    def skift_egen_kode(self, ny_kode: str) -> None:
        self.koder[self.aktuel] = ny_kode
        self.profiler[self.aktuel]["skal_skifte_kode"] = False

    def opret(self, brugernavn: str, navn: str, rolle: str, kode: str) -> dict:
        if self._find(brugernavn):
            raise ValideringsFejl(f"Brugernavnet '{brugernavn}' findes allerede.")
        bruger_id = str(uuid.uuid4())
        self.profiler[bruger_id] = {
            "id": bruger_id, "brugernavn": brugernavn, "navn": navn, "rolle": rolle,
            "aktiv": True, "oprettet": nu(), "skal_skifte_kode": True, "moduler": None,
            "kanal": "stabil", "klient_version": "", "klient_set": ""}
        self.koder[bruger_id] = kode
        return dict(self.profiler[bruger_id])

    def nulstil_kode(self, bruger_id: str, kode: str) -> None:
        self.koder[bruger_id] = kode

    def saet_aktiv(self, bruger_id: str, aktiv: bool) -> None:
        self.profiler[bruger_id]["aktiv"] = aktiv

    def saet_rolle(self, bruger_id: str, rolle: str) -> None:
        self.profiler[bruger_id]["rolle"] = rolle

    def saet_moduler(self, bruger_id: str, moduler: list[str]) -> None:
        self.profiler[bruger_id]["moduler"] = list(moduler)

    def saet_opdateringskanal(self, bruger_id: str, kanal: str) -> None:
        self.profiler[bruger_id]["kanal"] = kanal

    def slet(self, bruger_id: str) -> None:
        self.profiler.pop(bruger_id)
        self.koder.pop(bruger_id, None)


class FalskPraeferenceRepository:
    def __init__(self):
        self.data: dict[str, dict] = {}

    def hent(self, brugernavn: str) -> dict:
        return dict(self.data.get(brugernavn.lower(), {}))

    def gem(self, brugernavn: str, praeferencer: dict) -> None:
        self.data[brugernavn.lower()] = dict(praeferencer)


class FalskMdmRepository:
    """MdmRepository i hukommelsen – som RPC'erne i migrering 007-030."""

    def __init__(self):
        self.enheder: dict[str, dict] = {}
        self.app: dict = {}
        self.pilot: dict = {}
        self.pakker: dict[str, dict] = {}

    def hent_alle(self) -> list[MdmEnhed]:
        return [MdmEnhed.fra_dict(dict(e)) for e in self.enheder.values()]

    def hent(self, enhed_id: str) -> Optional[MdmEnhed]:
        post = self.enheder.get(enhed_id)
        return MdmEnhed.fra_dict(dict(post)) if post else None

    def opret(self, enhed: MdmEnhed) -> MdmEnhed:
        if enhed.id in self.enheder:
            raise ValideringsFejl("Telefonen findes allerede.")
        tid = nu()
        ny = MdmEnhed(**{k: getattr(enhed, k) for k in INFOFELTER}, id=enhed.id,
                      oprettet_af=session.brugernavn() or "", oprettet=tid, opdateret=tid)
        self.enheder[ny.id] = ny.til_dict()
        return ny

    def opdater(self, aendringer: list[dict]) -> int:
        antal = 0
        for aendring in aendringer:
            post = self.enheder.get(aendring["id"])
            if post is None:
                continue
            post.update({k: v for k, v in aendring.items() if k in GEMTE_FELTER})
            post["opdateret"] = nu()
            antal += 1
        return antal

    def slet(self, enhed_id: str) -> None:
        self.enheder.pop(enhed_id, None)

    def app_info(self) -> dict:
        return dict(self.app)

    def pakker_info(self) -> list[dict]:
        return [dict(p) for _, p in sorted(self.pakker.items())]

    def gem_pakke(self, pakke: str, version_code: int, version_name: str,
                  apk: bytes) -> list[dict]:
        self.pakker[pakke] = {"pakke": pakke, "version_kode": version_code,
                              "version": version_name, "stoerrelse": len(apk),
                              "sha256": hashlib.sha256(apk).hexdigest(), "udgivet": nu(),
                              "udgivet_af": session.brugernavn()}
        return self.pakker_info()

    def anmod_pakke(self, enhed_id: str, pakke: Optional[str]) -> None:
        if pakke is not None and pakke not in self.pakker:
            raise ValideringsFejl(f"Appen {pakke} ligger ikke i Supabase.")
        self.enheder[enhed_id].update(pakke_anmodet=pakke or "",
                                      pakke_anmodet_tid=nu() if pakke else "")

    def udgiv_app(self, version_code: int, version_name: str, apk: bytes) -> dict:
        self.app = {"version_kode": version_code, "version": version_name,
                    "stoerrelse": len(apk), "udgivet": nu(), "udgivet_af": session.brugernavn()}
        if self.pilot.get("version_kode", 0) <= version_code:
            self.pilot = {}
        return dict(self.app)

    def pilot_info(self) -> dict:
        return dict(self.pilot)

    def udgiv_pilot(self, version_code: int, version_name: str, apk: bytes,
                    enhed_ids: list[str]) -> dict:
        if version_code <= self.app.get("version_kode", 0):
            raise ValideringsFejl("Versionen er allerede udgivet til alle.")
        if not enhed_ids:
            raise ValideringsFejl("Vælg mindst én telefon.")
        self.pilot = {"version_kode": version_code, "version": version_name,
                      "stoerrelse": len(apk), "udgivet": nu(),
                      "udgivet_af": session.brugernavn(), "enheder": list(enhed_ids)}
        return dict(self.pilot)

    def stop_pilot(self) -> None:
        self.pilot = {}


def byg_test_tjenester(lokal_mappe: Path) -> Tjenester:
    """Tjenester oven på de falske repositories (ingen central opdatering)."""
    return Tjenester(
        kilde="Test",
        auth=SupabaseAuthService(FalskKontoRepository()),
        indstillinger=IndstillingerService(FalskPraeferenceRepository()),
        mdm=MdmService(FalskMdmRepository(), JsonLokalFil(lokal_mappe / "mdm_klargoering.json"),
                       session.bruger),
    )


class TjenesteTest(unittest.TestCase):
    """Giver self.t (Tjenester) med én administrator (ADMIN), der er logget på.

    self.central og self.lokal er tomme midlertidige mapper (filer til testene)."""

    def setUp(self):
        self._tmp = Path(tempfile.mkdtemp(prefix="inbase-test-"))
        self.central = self._tmp / "Data"
        self.lokal = self._tmp / "Lokal"
        self.central.mkdir()
        self.lokal.mkdir()
        self.t = byg_test_tjenester(self.lokal)
        self.t.auth.repo.opret(ADMIN, "Administrator", ROLLE_ADMIN, ADMIN_KODE)
        self.log_ind(ADMIN, ADMIN_KODE)

    def tearDown(self):
        session.log_ud()
        shutil.rmtree(self._tmp, ignore_errors=True)

    def log_ind(self, brugernavn: str, kode: str) -> dict:
        bruger = self.t.auth.log_ind(brugernavn, kode)
        session.log_ind(bruger)
        return bruger

    def ny_bruger(self, brugernavn: str = "HAFRA", kode: str = "kode-12345",
                  moduler=(adgang.TELEFONER,)) -> None:
        """En almindelig bruger (oprettet af ADMIN) med de givne moduler."""
        self.t.auth.opret(brugernavn, brugernavn.title(), "Bruger", kode)
        self.t.auth.saet_moduler(brugernavn, list(moduler))
