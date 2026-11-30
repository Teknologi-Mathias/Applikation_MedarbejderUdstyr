"""Telefoner (MDM): registrering og klargøring af driftstelefoner – uden server.

Klargøringen sker lokalt: IN-BASE viser en QR-kode og serverer styrings-appen
fra pc'en (app/infrastructure/mdm). Telefonen låser og klargør sig selv og
melder tilbage. Supabase får kun én række pr. telefon, og der skrives kun ved
oprettelse, rettelser og når en telefon melder sig klargjort.

Kun brugere med modulet Telefoner (og administratorer) bruger det – håndhæves af
RLS i migrering 010; her gives blot en pæn besked først.

Find telefon (migrering 024): telefonen kan ikke kaldes udefra, så IN-BASE gemmer en
anmodning, som telefonen ser ved sit næste tjek, og den svarer med én position. Lås skærmlåsen
op (migrering 025) går samme vej. Nye versioner af styrings-appen udgives til Supabase
(migrering 026), og telefonerne henter dem selv – evt. først kun til udvalgte telefoner
(pilot, migrering 030).

Telefoner, der fjernes fra listen, arkiveres (migrering 013) – nulstillingskoden
bevares, og telefonen kan gendannes. Alle telefoner og deres koder kan eksporteres
til en CSV-fil, der kan ligge offline.
"""
import csv
import hashlib
import json
import logging
import re
import secrets
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from app.domain import adgang
from app.domain import mdm_enhed as md
from app.domain.mdm_enhed import MdmEnhed
from app.domain.tid import nu
from app.infrastructure import stier
from app.infrastructure.mdm.apk_info import ApkInfo, apk_info
from app.infrastructure.mdm.qr import apk_kontrolsum, byg_qr_payload
from app.repositories.base import MdmRepository
from app.repositories.fejl import ValideringsFejl

log = logging.getLogger(__name__)

INGEN_ADGANG = "Du har ikke adgang til Telefoner. Kontakt en administrator."
APK = stier.ASSETS_MAPPE / "mdm" / "inbase-klargoering.apk"
APP_VERSION = APK.with_suffix(".json")   # Gradles output-metadata.json (byggescriptet)
FL_UPDATE_APK = APK.with_name("FL-Update.apk")   # kan installeres på én telefon (migrering 029)
STYRINGS_APP = "dk.instore.inbase.klargoering"
# Standardværdier i klargøringsvinduet. Wi-Fi og baggrund forudfyldes altid med dem
# (kan ændres pr. klargøring); de øvrige felter huskes på denne pc.
STANDARD = {
    "wifi_ssid": "FLFL",
    "wifi_kode": "frodefrode",
    "baggrund": str(stier.ASSETS_MAPPE / "INSTORE_LOCK.png"),
    "kontakt": "Kontakt din IT-administrator (Mathias – +45 8764 6576)",
}
HUSKEDE = ("wifi_type", "fl_kilde", "fl_fil", "fl_link", "ekstra_apps", "ekstra_apk", "kontakt")
INDSTILLINGER = HUSKEDE + ("wifi_ssid", "baggrund")
FL_FIL, FL_LINK = "fil", "link"        # hvor FL-UPDATE kommer fra
MAKS_APK = 200 * 1024 * 1024
MAKS_EKSTRA_APK = 10
PAKKENAVN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
# Sti på klargøringsserveren, når FL-UPDATE er valgt som fil på pc'en.
FL_UPDATE_STI = "/fl-update.apk"


def _excel_tekst(vaerdi: str) -> str:
    """Koder, IMEI mm. som tekst i Excel – ellers forsvinder foranstillede nuller
    ("01234567" -> 1234567), og lange tal vises som 3,5E+14."""
    return f'="{vaerdi}"' if vaerdi else ""


def er_apk(start: bytes) -> bool:
    """En APK er en ZIP-fil: starter med "PK\\x03\\x04"."""
    return start[:4] == b"PK\x03\x04"


@dataclass
class Klargoering:
    """Én klargøring: telefonen, engangskoden og de valgte indstillinger."""
    enhed: MdmEnhed
    token: str
    wifi_ssid: str = ""
    wifi_kode: str = ""
    wifi_type: str = "WPA"
    fl_update: str = ""                # APK-fil på pc'en eller https-link
    baggrund: str = ""                 # sti til billede på pc'en ("" = intet)
    ekstra_apps: str = ""              # kommaseparerede pakkenavne
    mail: bool = False                 # firma-mail (IMAP) i Gmail-appen
    kontakt: str = ""                  # låseskærm og spærrede funktioner
    nulstillingskode: str = field(default_factory=lambda: f"{secrets.randbelow(10**8):08d}")
    apk: Path = field(default=APK)
    # Problemer, der ikke stopper klargøringen (fx manglende FL-UPDATE) – vises ved QR-koden.
    advarsler: list[str] = field(default_factory=list)
    ekstra_apk: list[Path] = field(default_factory=list)   # apps, der installeres fra pc'en

    @property
    def fl_update_fil(self) -> Optional[Path]:
        """FL-UPDATE som fil på pc'en (serveres af klargøringsserveren) – ellers None."""
        if not self.fl_update or self.fl_update.startswith(("https://", "http://")):
            return None
        return Path(self.fl_update)

    def qr_tekst(self, server: str) -> str:
        # Standardlisten over tilladte apps (Kontakter, Kamera, Ur …) ligger i styrings-appen
        # (Politik.STANDARD_TILLADTE) – her sendes kun de ekstra, så QR-koden er let at scanne.
        ekstra = {
            "server": server, "token": self.token, "enhed_id": self.enhed.id,
            "navn": self.enhed.navn,
            "fl_update_url": server + FL_UPDATE_STI if self.fl_update_fil else self.fl_update,
            "baggrund": "1" if self.baggrund else "0", "mail": "1" if self.mail else "0",
            "nulstillingskode": self.nulstillingskode, "kontakt": self.kontakt,
            "tilladte": ",".join(p.strip() for p in self.ekstra_apps.split(",") if p.strip()),
        }
        if self.ekstra_apk:
            # Kun antallet – telefonen henter /ekstra-1.apk, /ekstra-2.apk … fra pc'en.
            ekstra["ekstra_apk"] = str(len(self.ekstra_apk))
        return byg_qr_payload(server, apk_kontrolsum(self.apk), ekstra, self.wifi_ssid,
                              self.wifi_kode, self.wifi_type)


def valider(enhed: MdmEnhed, andre: list[MdmEnhed] = ()) -> None:
    """andre: de øvrige telefoner (enhedsnavnet skal være unikt)."""
    if not enhed.navn:
        raise ValideringsFejl("Angiv telefonens enhedsnavn fra ERP, fx ISM589.")
    if not md.NAVN_MOENSTER.match(enhed.navn):
        raise ValideringsFejl(f"Enhedsnavnet \"{enhed.navn}\" er ugyldigt. Brug 2-{md.MAKS_NAVN} "
                              "bogstaver, tal eller bindestreg, fx ISM589.")
    samme = next((a for a in andre if a.navn == enhed.navn and a.id != enhed.id), None)
    if samme:
        raise ValideringsFejl(f"Der findes allerede en telefon med enhedsnavnet {enhed.navn}"
                              + (" i Arkiv – gendan den derfra." if samme.arkiveret else "."))
    tlf = enhed.telefonnummer.replace(" ", "").replace("+", "")
    if tlf and not tlf.isdigit():
        raise ValideringsFejl("Telefonnummeret må kun indeholde tal, mellemrum og +.")


class MdmService:
    def __init__(self, repo: MdmRepository, lokal=None,
                 aktuel_bruger: Callable[[], Optional[dict]] = lambda: None):
        """lokal: JsonLokalFil til de huskede klargøringsindstillinger (eller None)."""
        self.repo = repo
        self.lokal = lokal
        self._aktuel_bruger = aktuel_bruger

    ### ----- adgang ---------------------------------------------------------

    def har_adgang(self) -> bool:
        """Administratorer og brugere med modulet Telefoner (app/domain/adgang.py)."""
        return adgang.har_adgang(self._aktuel_bruger(), adgang.TELEFONER)

    def _kraev_admin(self) -> None:
        if not self.har_adgang():
            raise ValideringsFejl(INGEN_ADGANG)

    ### ----- telefoner ------------------------------------------------------

    def hent_alle(self) -> list[MdmEnhed]:
        """Telefonerne i listen (ikke de arkiverede)."""
        return [e for e in self._alle() if not e.arkiveret]

    def hent_arkiverede(self) -> list[MdmEnhed]:
        return [e for e in self._alle() if e.arkiveret]

    def _alle(self) -> list[MdmEnhed]:
        return sorted(self.repo.hent_alle(), key=lambda e: e.navn)

    @staticmethod
    def _rens(data: dict) -> dict:
        rene = {k: str(data.get(k) or "").strip() for k in md.INFOFELTER if k in data}
        if "navn" in rene:
            rene["navn"] = md.normaliser_navn(rene["navn"])
        return rene

    def opret(self, data: dict) -> MdmEnhed:
        self._kraev_admin()
        enhed = MdmEnhed(**self._rens({k: data.get(k, "") for k in md.INFOFELTER}),
                         id=str(uuid.uuid4()))
        valider(enhed, self.repo.hent_alle())
        ny = self.repo.opret(enhed)
        log.info("Telefon %s oprettet", ny.navn)
        return ny

    def opdater_info(self, enhed: MdmEnhed, data: dict) -> MdmEnhed:
        self._kraev_admin()
        rene = {k: v for k, v in self._rens(data).items() if v != getattr(enhed, k)}
        if not rene:
            return enhed
        ny = MdmEnhed.fra_dict({**enhed.til_dict(), **rene})
        valider(ny, self.repo.hent_alle())
        self.repo.opdater([{"id": enhed.id, **rene}])
        return ny

    def saet_mail(self, enhed: MdmEnhed, mail: bool) -> MdmEnhed:
        """Gemmer, at firma-mail er slået til/fra – efter ændringskoden er brugt på telefonen."""
        self._kraev_admin()
        self.repo.opdater([{"id": enhed.id, "mail": mail}])
        log.info("Telefon %s: firma-mail %s", enhed.navn, "til" if mail else "fra")
        return MdmEnhed.fra_dict({**enhed.til_dict(), "mail": mail})

    def marker_udgaaet(self, enhed: MdmEnhed) -> None:
        self._kraev_admin()
        self.repo.opdater([{"id": enhed.id, "status": md.UDGAAET}])

    def arkiver(self, enhed: MdmEnhed) -> None:
        """Fjerner telefonen fra listen uden at slette den (koderne bevares)."""
        self._kraev_admin()
        self.repo.opdater([{"id": enhed.id, "arkiveret": nu()}])
        log.info("Telefon %s arkiveret", enhed.navn)

    def gendan(self, enhed: MdmEnhed) -> None:
        self._kraev_admin()
        self.repo.opdater([{"id": enhed.id, "arkiveret": ""}])
        log.info("Telefon %s gendannet fra arkivet", enhed.navn)

    ### ----- find telefon (migrering 024) ------------------------------------

    def find_telefon(self, enhed: MdmEnhed) -> MdmEnhed:
        """Beder telefonen om sin position. Den svarer ved sit næste tjek (skærmen tændes,
        nettet kommer tilbage eller hvert 15. minut) – anmodningen står, til den svarer."""
        self._kraev_admin()
        if not enhed.nulstillingskode:
            raise ValideringsFejl(f"{enhed.navn} er ikke klargjort og kan ikke findes.")
        tid = nu()
        self.repo.opdater([{"id": enhed.id, "find_anmodet": tid}])
        log.info("Telefon %s: position anmodet", enhed.navn)
        return MdmEnhed.fra_dict({**enhed.til_dict(), "find_anmodet": tid})

    def annuller_find(self, enhed: MdmEnhed) -> None:
        self._kraev_admin()
        self.repo.opdater([{"id": enhed.id, "find_anmodet": ""}])

    ### ----- lås skærmlåsen op (migrering 025) ------------------------------

    def laas_op(self, enhed: MdmEnhed) -> MdmEnhed:
        """Beder telefonen om at sætte skærmlåskoden som midlertidig PIN (glemt mønster). Den
        svarer, når nogen tegner et forkert mønster, når den sættes i laderen/pc'en eller
        senest inden for ca. 15 minutter."""
        self._kraev_admin()
        if not enhed.nulstillingskode:
            raise ValideringsFejl(f"{enhed.navn} har ingen nulstillingskode og kan ikke låses op "
                                  "herfra.")
        tid = nu()
        self.repo.opdater([{"id": enhed.id, "laas_op_anmodet": tid}])
        log.info("Telefon %s: oplåsning anmodet", enhed.navn)
        return MdmEnhed.fra_dict({**enhed.til_dict(), "laas_op_anmodet": tid})

    def annuller_laas_op(self, enhed: MdmEnhed) -> None:
        self._kraev_admin()
        self.repo.opdater([{"id": enhed.id, "laas_op_anmodet": ""}])

    def hent(self, enhed: MdmEnhed) -> Optional[MdmEnhed]:
        """Henter én telefon igen (fx for at se, om den har svaret på Find telefon)."""
        self._kraev_admin()
        return self.repo.hent(enhed.id)

    def slet(self, enhed: MdmEnhed) -> None:
        """Sletter permanent – kun fra arkivet."""
        self._kraev_admin()
        if not enhed.arkiveret:
            raise ValideringsFejl("Kun arkiverede telefoner kan slettes permanent.")
        self.repo.slet(enhed.id)
        log.info("Telefon %s slettet permanent", enhed.navn)

    def eksporter_csv(self, sti) -> int:
        """Alle telefoner (også arkiverede) med koder til en CSV-fil, der kan åbnes i Excel.
        Returnerer antal telefoner."""
        self._kraev_admin()
        enheder = self._alle()
        with open(sti, "w", encoding="utf-8-sig", newline="") as fil:
            skriver = csv.writer(fil, delimiter=";")
            skriver.writerow(["Enhedsnavn", "Telefonnr.", "Status", "Arkiveret", "Nulstillingskode",
                              "Supportkode (Chrome)", "Kode: mail til", "Kode: mail fra",
                              "Kode: skærmlås", "Firma-mail", "Producent", "Model", "Serienr.",
                              "IMEI", "Android",
                              "Klargjort", "Note"])
            for e in enheder:
                kode = e.nulstillingskode
                tekst = [_excel_tekst(v) for v in (
                    e.telefonnummer, kode, md.supportkode(kode),
                    md.aendringskode(kode, md.MAIL_TIL), md.aendringskode(kode, md.MAIL_FRA),
                    md.aendringskode(kode, md.SKAERMLAAS), e.serienummer, e.imei)]
                skriver.writerow([
                    e.navn, tekst[0], e.status, e.arkiveret[:16].replace("T", " "), *tekst[1:6],
                    "Ja" if e.mail else "Nej", e.producent, e.model, tekst[6], tekst[7],
                    e.android_version, e.klargjort[:16].replace("T", " "), e.note])
        log.info("%s telefoner eksporteret til %s", len(enheder), sti)
        return len(enheder)

    ### ----- klargøring -----------------------------------------------------

    def klargoering_mangler(self) -> str:
        return "" if APK.is_file() else (
            f"Styrings-appen mangler ({APK}). Byg den med scripts\\byg_klargoering_apk.ps1.")

    def opdaterings_apk(self) -> Path:
        """Styrings-appen, som klargjorte telefoner henter under Opdater telefoner."""
        self._kraev_admin()
        mangler = self.klargoering_mangler()
        if mangler:
            raise ValideringsFejl(mangler)
        return APK

    ### ----- automatisk opdatering (migrering 026) ---------------------------

    def app_paa_pc(self) -> dict:
        """Versionen af styrings-appen i assets/mdm ({"version_kode", "version"} – {} hvis den
        mangler). Byggescriptet lægger Gradles output-metadata.json ved siden af APK'en."""
        try:
            element = json.loads(APP_VERSION.read_text(encoding="utf-8"))["elements"][0]
            return {"version_kode": int(element["versionCode"]),
                    "version": str(element["versionName"])}
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return {}

    def app_udgivet(self) -> dict:
        """Den version, telefonerne henter selv ({} = intet udgivet)."""
        self._kraev_admin()
        return self.repo.app_info()

    def udgiv_app(self) -> dict:
        """Udgiver styrings-appen fra assets/mdm. Telefonerne (8.0+) henter og installerer den
        ved deres næste tjek – uden kode."""
        self._kraev_admin()
        mangler = self.klargoering_mangler()
        if mangler:
            raise ValideringsFejl(mangler)
        version = self.app_paa_pc()
        if not version:
            raise ValideringsFejl(f"Versionen af styrings-appen kendes ikke ({APP_VERSION} mangler). "
                                  "Byg den med scripts\\byg_klargoering_apk.ps1.")
        info = self.repo.udgiv_app(version["version_kode"], version["version"], APK.read_bytes())
        log.info("Styrings-app %s udgivet til telefonerne", version["version"])
        return info

    ### ----- pilot: styrings-appen til udvalgte telefoner (migrering 030) ----

    def pilot_info(self) -> dict:
        """Pilotudgivelsen ({} = ingen): som app_udgivet() + "enheder" (telefonernes id'er)."""
        self._kraev_admin()
        return self.repo.pilot_info()

    def udgiv_pilot(self, enhed_ids: list[str]) -> dict:
        """Udgiver styrings-appen fra assets/mdm kun til de valgte telefoner (erstatter en
        tidligere pilot). De henter den som ved Udgiv til alle; de andre mærker intet."""
        self._kraev_admin()
        if not enhed_ids:
            raise ValideringsFejl("Vælg mindst én telefon.")
        mangler = self.klargoering_mangler()
        if mangler:
            raise ValideringsFejl(mangler)
        version = self.app_paa_pc()
        if not version:
            raise ValideringsFejl(f"Versionen af styrings-appen kendes ikke ({APP_VERSION} mangler). "
                                  "Byg den med scripts\\byg_klargoering_apk.ps1.")
        info = self.repo.udgiv_pilot(version["version_kode"], version["version"], APK.read_bytes(),
                                     list(enhed_ids))
        log.info("Styrings-app %s udgivet som pilot til %d telefon(er)", version["version"],
                 len(enhed_ids))
        return info

    def stop_pilot(self) -> None:
        self._kraev_admin()
        self.repo.stop_pilot()
        log.info("Pilotudgivelsen af styrings-appen er stoppet")

    ### ----- installér FL-UPDATE på én telefon (migrering 029) --------------

    def fl_update_paa_pc(self) -> ApkInfo | None:
        """FL-UPDATE i assets/mdm (pakkenavn og version) – None, hvis filen mangler."""
        return apk_info(FL_UPDATE_APK) if FL_UPDATE_APK.is_file() else None

    def installer_fl_update(self, enhed: MdmEnhed, sti: Path = FL_UPDATE_APK) -> MdmEnhed:
        """Beder telefonen om at installere FL-UPDATE fra assets/mdm. Filen lægges kun i Supabase,
        hvis den ikke allerede ligger der i samme udgave. Telefonen (styrings-app 8.5+) svarer ved
        sit næste tjek; har den samme eller en nyere version, installeres intet."""
        self._kraev_admin()
        if not enhed.nulstillingskode:
            raise ValideringsFejl(f"{enhed.navn} er ikke klargjort og kan ikke få apps herfra.")
        if not Path(sti).is_file():
            raise ValideringsFejl(f"{Path(sti).name} findes ikke i assets/mdm.")
        info = apk_info(sti)
        if info.pakke == STYRINGS_APP:
            raise ValideringsFejl("Styrings-appen udgives med \"Opdater telefoner\".")
        data = Path(sti).read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if not any(p["pakke"] == info.pakke and p["sha256"] == sha for p in self.repo.pakker_info()):
            self.repo.gem_pakke(info.pakke, info.version_kode, info.version, data)
            log.info("App %s %s lagt i Supabase", info.pakke, info.version)
        self.repo.anmod_pakke(enhed.id, info.pakke)
        log.info("Telefon %s: installation af %s %s anmodet", enhed.navn, info.pakke, info.version)
        return MdmEnhed.fra_dict({**enhed.til_dict(), "pakke_anmodet": info.pakke,
                                  "pakke_anmodet_tid": nu()})

    def annuller_pakke(self, enhed: MdmEnhed) -> None:
        self._kraev_admin()
        self.repo.anmod_pakke(enhed.id, None)

    def reservekode(self) -> str:
        """Kode til telefoner klargjort uden egen nulstillingskode (styrings-app v1)."""
        self._kraev_admin()
        fil = APK.with_name("reservekode.txt")
        return fil.read_text(encoding="utf-8").strip() if fil.is_file() else ""

    def huskede_indstillinger(self) -> dict:
        """Startværdier i klargøringsvinduet: standardværdierne + det, der huskes på pc'en."""
        data = self.lokal.hent() if self.lokal else {}
        start = {k: str(data.get(k, "")) for k in HUSKEDE}
        start.update(wifi_ssid=STANDARD["wifi_ssid"], wifi_kode=STANDARD["wifi_kode"],
                     baggrund=STANDARD["baggrund"] if Path(STANDARD["baggrund"]).is_file() else "",
                     kontakt=start["kontakt"] or STANDARD["kontakt"])
        return start

    def ny_klargoering(self, enhed: MdmEnhed, indstillinger: dict) -> Klargoering:
        """indstillinger: wifi_ssid, wifi_kode, wifi_type, fl_kilde (fil/link), fl_fil, fl_link,
        baggrund, ekstra_apps, ekstra_apk (APK-filer på pc'en, én pr. linje), kontakt, mail.

        Kun manglende adgang/styrings-app stopper klargøringen. Fejl i FL-UPDATE, baggrund og
        ekstra apps bliver til advarsler – så QR-koden altid kan vises og telefonen testes."""
        self._kraev_admin()
        mangler = self.klargoering_mangler()
        if mangler:
            raise ValideringsFejl(mangler)
        v = {k: str(indstillinger.get(k) or "").strip() for k in INDSTILLINGER}
        v["kontakt"] = v["kontakt"][:120]
        v["fl_kilde"] = FL_LINK if v["fl_kilde"] == FL_LINK else FL_FIL
        advarsler = []
        try:
            fl = self._fl_update(v)
        except ValideringsFejl as fejl:
            advarsler.append(f"{fejl}\nTelefonen klargøres uden FL-UPDATE.")
            fl = ""
        apps = [p for p in v["ekstra_apps"].replace(" ", "").split(",") if p]
        ugyldige = [p for p in apps if not PAKKENAVN.match(p)]
        if ugyldige:
            advarsler.append(
                f"\"{', '.join(ugyldige)}\" er ikke et pakkenavn og springes over. Ekstra apps "
                "angives som pakkenavne, fx com.google.android.apps.photos (Google Fotos).")
        ekstra_apk = self._ekstra_apk(v["ekstra_apk"], advarsler)
        v["ekstra_apk"] = "\n".join(str(f) for f in ekstra_apk)
        baggrund = v["baggrund"]
        if baggrund and not Path(baggrund).is_file():
            advarsler.append(f"Baggrundsbilledet findes ikke og springes over: {baggrund}")
            baggrund = ""
        if self.lokal:
            self.lokal.gem({k: v[k] for k in HUSKEDE})
        # Nulstillingskoden gemmes, FØR QR-koden vises, og genbruges ved hver ny QR-kode til
        # samme telefon – ellers er koden tabt, hvis telefonen aldrig når at melde tilbage.
        kode = enhed.nulstillingskode or f"{secrets.randbelow(10**8):08d}"
        if kode != enhed.nulstillingskode:
            self.repo.opdater([{"id": enhed.id, "nulstillingskode": kode}])
            enhed.nulstillingskode = kode
        # Kort engangskode (16 tegn) – den gælder kun på det lokale net, mens vinduet er
        # åbent, og hvert tegn gør QR-koden tættere og sværere at scanne.
        return Klargoering(enhed, secrets.token_urlsafe(12), v["wifi_ssid"],
                           str(indstillinger.get("wifi_kode") or ""), v["wifi_type"] or "WPA",
                           fl, baggrund, ",".join(p for p in apps if p not in ugyldige),
                           bool(indstillinger.get("mail")), v["kontakt"], kode,
                           ekstra_apk=ekstra_apk, advarsler=advarsler)

    @staticmethod
    def _ekstra_apk(tekst: str, advarsler: list[str]) -> list[Path]:
        """De ekstra APK-filer, der findes og er APK'er. Resten bliver til advarsler."""
        filer = []
        for linje in dict.fromkeys(t.strip() for t in tekst.splitlines() if t.strip()):
            fil = Path(linje)
            if not fil.is_file():
                advarsler.append(f"Ekstra app findes ikke og springes over: {fil}")
            elif not er_apk(fil.read_bytes()[:4]):
                advarsler.append(f"Ekstra app er ikke en Android-app (APK) og springes over: {fil}")
            elif len(filer) == MAKS_EKSTRA_APK:
                advarsler.append(f"Højst {MAKS_EKSTRA_APK} ekstra apps – {fil.name} springes over.")
            else:
                filer.append(fil)
        return filer

    def _fl_update(self, v: dict) -> str:
        """Sti til FL-UPDATE på pc'en (linket hentes først) – ValideringsFejl ved problemer."""
        if v["fl_kilde"] == FL_LINK:
            # Linket hentes og kontrolleres her – telefonen får filen fra pc'en.
            return str(self._hent_link(v["fl_link"]))
        fl = v["fl_fil"]
        if not fl:
            raise ValideringsFejl("Ingen FL-UPDATE.apk valgt.")
        if not Path(fl).is_file():
            raise ValideringsFejl(f"FL-UPDATE-filen findes ikke: {fl}")
        if not er_apk(Path(fl).read_bytes()[:4]):
            raise ValideringsFejl(f"Filen er ikke en Android-app (APK): {fl}")
        return fl

    def _hent_link(self, link: str) -> Path:
        """Henter FL-UPDATE fra linket til en lokal fil og kontrollerer, at det er en APK."""
        if not link.startswith(("https://", "http://")):
            raise ValideringsFejl("Skriv linket til FL-UPDATE.apk (skal starte med https://).")
        try:
            with urllib.request.urlopen(link, timeout=30) as svar:
                data = svar.read(MAKS_APK + 1)
        except (OSError, ValueError) as fejl:
            raise ValideringsFejl(f"FL-UPDATE kunne ikke hentes fra {link} ({fejl}).") from fejl
        if not er_apk(data[:4]):
            raise ValideringsFejl(
                f"Linket giver ikke en APK-fil, men fx en hjemmeside: {link}\nBrug det direkte "
                "link til FL-UPDATE.apk – eller hent filen og vælg \"APK-fil på pc'en\".")
        if len(data) > MAKS_APK:
            raise ValideringsFejl("Filen fra linket er for stor til at være FL-UPDATE.")
        fil = stier.LOKAL_MAPPE / "fl-update-hentet.apk"
        fil.parent.mkdir(parents=True, exist_ok=True)
        fil.write_bytes(data)
        log.info("FL-UPDATE hentet fra %s (%s KB)", link, len(data) // 1024)
        return fil

    def registrer_klargjort(self, klargoering: Klargoering, rapport: dict) -> MdmEnhed:
        """Telefonens rapport (efter tjek af engangskoden i serveren) -> én skrivning."""
        if str(rapport.get("enhed_id")) != klargoering.enhed.id:
            raise ValideringsFejl("Rapporten kom fra en anden telefon end den, der klargøres.")
        felter = {k: str(rapport.get(k) or "")[:100] for k in md.RAPPORTFELTER}
        felter.update(status=md.KLARGJORT, klargjort=nu(),
                      nulstillingskode=klargoering.nulstillingskode, mail=klargoering.mail)
        self.repo.opdater([{"id": klargoering.enhed.id, **felter}])
        log.info("Telefon %s klargjort (%s %s), fejl: %s", klargoering.enhed.navn,
                 felter["producent"], felter["model"], rapport.get("fejl") or "ingen")
        return MdmEnhed.fra_dict({**klargoering.enhed.til_dict(), **felter})
