"""Autentificering og brugeradministration mod Supabase Auth + user_profiles.

Man logger på med BRUGERNAVN; repositoryet oversætter det til kontoens interne
login-alias. Rollen og om kontoen er aktiv afgøres af profilen i databasen;
andre brugeres konti oprettes, nulstilles, (de)aktiveres og slettes af Edge
Functions, der selv tjekker administratorrollen.

Brugernavne normaliseres altid (app/domain/bruger.py). Adgangskoder gemmes
aldrig i klartekst og logges aldrig.
"""
import logging

from app.domain import adgang
from app.domain.bruger import BRUGERNAVN_REGEL, er_gyldigt_brugernavn, normaliser_brugernavn
from app.domain.opdatering import KANALER
from app.repositories.base import KontoRepository
from app.repositories.fejl import (
    DataFejl,
    ForkertLoginFejl,
    SessionUdloebetFejl,
    ValideringsFejl,
)

log = logging.getLogger(__name__)

ROLLE_ADMIN = "Administrator"
ROLLE_BRUGER = "Bruger"
ROLLER = (ROLLE_ADMIN, ROLLE_BRUGER)

DEAKTIVERET = "Kontoen er deaktiveret. Kontakt en administrator."
INGEN_ADGANG = "Kontoen har ikke adgang til IN-BASE. Kontakt en administrator."
ADGANG_LUKKET = "Din adgang til IN-BASE er lukket. Kontakt en administrator."
ROLLE_AENDRET = "Din rolle er ændret af en administrator. Log på igen for at fortsætte."
ADGANG_AENDRET = "Din adgang er ændret af en administrator. Log på igen for at fortsætte."


def valider_brugernavn(tekst) -> str:
    """Det normaliserede brugernavn – eller ValideringsFejl."""
    brugernavn = normaliser_brugernavn(tekst)
    if not er_gyldigt_brugernavn(brugernavn):
        raise ValideringsFejl(BRUGERNAVN_REGEL)
    return brugernavn


def _samme(a, b) -> bool:
    return normaliser_brugernavn(a) == normaliser_brugernavn(b)


SUPABASE_MIN_KODE_LAENGDE = 8


class SupabaseAuthService:
    """Login og brugeradministration mod Supabase Auth.

    - Log på sker med brugernavn + adgangskode. Supabase Auth kontrollerer
      koden (mod kontoens interne login-alias, se SupabaseKontoRepository).
    - Uden en AKTIV user_profiles-række har kontoen ingen adgang (RLS) – også
      selvom login lykkes. kontroller_session() opdager en lukket adgang
      eller udløbet session, mens programmet kører.
    - Rollen kommer fra profilen i databasen, aldrig fra klienten.
    - Nye brugere får en midlertidig kode af administratoren og skal skifte
      den ved første log på (skal_skifte_kode).
    """

    LOGIN_FELT = "Brugernavn"
    # Samme besked for ukendt brugernavn, forkert kode og deaktiveret konto,
    # så login ikke afslører, hvilke brugernavne der findes.
    LOGIN_FEJL = ("Forkert brugernavn eller adgangskode. Er du sikker på, at de er rigtige, "
                  "så kontakt en administrator.")
    MIDLERTIDIG_KODE = True
    MIN_KODE = SUPABASE_MIN_KODE_LAENGDE

    def __init__(self, repo: KontoRepository):
        self.repo = repo
        self._aktuel: dict | None = None

    @staticmethod
    def valider_ny_kode(kode: str, gentag: str | None = None) -> None:
        if len(kode or "") < SUPABASE_MIN_KODE_LAENGDE:
            raise ValideringsFejl(
                f"Adgangskoden skal være mindst {SUPABASE_MIN_KODE_LAENGDE} tegn.")
        if gentag is not None and kode != gentag:
            raise ValideringsFejl("De to adgangskoder er ikke ens.")

    ### ----- log på ---------------------------------------------------------

    def log_ind(self, brugernavn: str, kode: str) -> dict | None:
        """Brugeren (profil) ved korrekt login, ellers None. DataFejl ved andre fejl."""
        brugernavn = normaliser_brugernavn(brugernavn)
        if not er_gyldigt_brugernavn(brugernavn) or not kode:
            return None
        try:
            bruger_id = self.repo.log_ind(brugernavn, kode)
        except ForkertLoginFejl:
            log.info("Mislykket log på for %r", brugernavn)
            return None
        profil = self.repo.profil(bruger_id)
        if profil is None or not profil["aktiv"]:
            self.repo.log_ud()
            log.warning("Konto uden aktiv IN-BASE-profil forsøgte at logge på: %s", brugernavn)
            raise DataFejl(DEAKTIVERET if profil else INGEN_ADGANG)
        self._aktuel = profil
        log.info("Bruger %s logget på", profil["brugernavn"])
        return profil

    def log_ud(self) -> None:
        self._aktuel = None
        self.repo.log_ud()

    def kontroller_session(self) -> None:
        """Kaster SessionUdloebetFejl, hvis sessionen er udløbet, eller adgangen er lukket.

        Kaldes jævnligt af hovedvinduet. Databasen afviser i forvejen al adgang
        for en deaktiveret konto (RLS) – her lukkes også programmet ned.
        """
        if self._aktuel:
            self.kontroller_profil(self.repo.profil(self._aktuel["id"]))

    def kontroller_profil(self, profil: dict | None) -> None:
        """Som kontroller_session(), men med en profil, der allerede er hentet
        (fx fra et samlet kald)."""
        if not self._aktuel:
            return
        if profil is None or not profil["aktiv"]:
            raise SessionUdloebetFejl(ADGANG_LUKKET)
        if profil["rolle"] != self._aktuel["rolle"]:
            raise SessionUdloebetFejl(ROLLE_AENDRET)
        if profil.get("moduler") != self._aktuel.get("moduler"):
            raise SessionUdloebetFejl(ADGANG_AENDRET)

    def brugere(self) -> list[dict]:
        """Administratorer: alle profiler. Brugere: kun aktive navne."""
        if self._aktuel and self._aktuel.get("rolle") == ROLLE_ADMIN:
            return self.repo.alle_profiler()
        return self.repo.katalog()

    ### ----- egen adgangskode -----------------------------------------------

    def skift_egen_kode(self, brugernavn: str, nuvaerende: str, ny: str, gentag: str) -> None:
        if not self._aktuel:
            raise ValideringsFejl("Du er ikke logget på.")
        self.valider_ny_kode(ny, gentag)
        if ny == nuvaerende:
            raise ValideringsFejl("Den nye adgangskode skal være forskellig fra den gamle.")
        try:   # bekræft den nuværende kode, før den skiftes
            self.repo.log_ind(self._aktuel["brugernavn"], nuvaerende)
        except ForkertLoginFejl as fejl:
            raise ValideringsFejl("Den nuværende adgangskode er forkert.") from fejl
        self.repo.skift_egen_kode(ny)
        self._aktuel["skal_skifte_kode"] = False
        log.info("Adgangskode skiftet for %s", self._aktuel["brugernavn"])

    def skift_midlertidig_kode(self, ny: str, gentag: str) -> None:
        """Første log på: brugeren vælger sin egen kode i stedet for den midlertidige."""
        if not self._aktuel:
            raise ValideringsFejl("Du er ikke logget på.")
        self.valider_ny_kode(ny, gentag)
        self.repo.skift_egen_kode(ny)
        self._aktuel["skal_skifte_kode"] = False
        log.info("Midlertidig adgangskode skiftet for %s", self._aktuel["brugernavn"])

    ### ----- administration (Edge Functions tjekker selv administratorrollen) -

    def _profil_for(self, brugernavn: str) -> dict:
        for profil in self.repo.alle_profiler():
            if _samme(profil["brugernavn"], brugernavn):
                return profil
        raise ValideringsFejl("Brugeren findes ikke længere.")

    def _ikke_mig(self, profil: dict, aktuel_brugernavn: str, handling: str) -> None:
        if _samme(profil["brugernavn"], aktuel_brugernavn):
            raise ValideringsFejl(f"Du kan ikke {handling} den bruger, du er logget ind med.")

    def opret(self, brugernavn: str, navn: str, rolle: str, kode: str) -> None:
        brugernavn = valider_brugernavn(brugernavn)
        if rolle not in ROLLER:
            raise ValideringsFejl("Ukendt rolle.")
        self.valider_ny_kode(kode)
        self.repo.opret(brugernavn, (navn or "").strip() or brugernavn, rolle, kode)
        log.info("Bruger %s oprettet med rollen %s", brugernavn, rolle)

    def nulstil_kode(self, brugernavn: str, kode: str) -> None:
        """Administrator sætter en ny midlertidig kode for en anden bruger."""
        self.valider_ny_kode(kode)
        self.repo.nulstil_kode(self._profil_for(brugernavn)["id"], kode)

    def saet_aktiv(self, brugernavn: str, aktiv: bool, aktuel_brugernavn: str) -> None:
        profil = self._profil_for(brugernavn)
        self._ikke_mig(profil, aktuel_brugernavn, "deaktivere")
        self.repo.saet_aktiv(profil["id"], bool(aktiv))
        log.info("Bruger %s %s", profil["brugernavn"], "aktiveret" if aktiv else "deaktiveret")

    def saet_rolle(self, brugernavn: str, rolle: str, aktuel_brugernavn: str) -> None:
        if rolle not in ROLLER:
            raise ValideringsFejl("Ukendt rolle.")
        profil = self._profil_for(brugernavn)
        if _samme(profil["brugernavn"], aktuel_brugernavn):
            raise ValideringsFejl("Du kan ikke ændre din egen rolle.")
        self.repo.saet_rolle(profil["id"], rolle)
        log.info("Bruger %s har nu rollen %s", profil["brugernavn"], rolle)

    def saet_moduler(self, brugernavn: str, moduler) -> None:
        profil = self._profil_for(brugernavn)
        self.repo.saet_moduler(profil["id"], adgang.normaliser(moduler))
        log.info("Bruger %s har nu adgang til: %s", profil["brugernavn"],
                 ", ".join(adgang.normaliser(moduler)) or "ingen moduler")

    def saet_opdateringskanal(self, brugernavn: str, kanal: str) -> None:
        """Pilot eller stabil (migrering 019, kun administratorer)."""
        if kanal not in KANALER:
            raise ValideringsFejl("Ukendt opdateringskanal.")
        profil = self._profil_for(brugernavn)
        self.repo.saet_opdateringskanal(profil["id"], kanal)
        log.info("Bruger %s er nu på opdateringskanalen %s", profil["brugernavn"], kanal)

    def slet(self, brugernavn: str, aktuel_brugernavn: str) -> None:
        profil = self._profil_for(brugernavn)
        self._ikke_mig(profil, aktuel_brugernavn, "slette")
        self.repo.slet(profil["id"])
