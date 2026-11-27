"""Telefoner (MDM): driftstelefoner, der klargøres direkte fra IN-STORE MDM (pc-appen).

Telefonen identificeres ved sit enhedsnavn fra virksomhedens ERP (fx ISM589)
– ikke ved en medarbejder. Tildeling til medarbejdere sker i ERP.

Forløb: telefonen oprettes (Afventer klargøring) → QR-koden scannes, og
styrings-appen låser og klargør telefonen → den melder tilbage med model,
serienr. og IMEI (Klargjort). Udgået sættes manuelt, når telefonen tages ud.

En telefon, der fjernes fra listen, slettes ikke, men arkiveres (Telefoner → Arkiv),
så nulstillingskoden mm. bevares og telefonen kan gendannes.

Find telefon (migrering 024): IN-BASE sætter find_anmodet, og telefonen svarer med én
position ved sit næste tjek (skærmen tændes, nettet kommer tilbage, eller hvert 15. minut).
Lås skærmlåsen op (migrering 025) går samme vej: telefonen sætter en midlertidig PIN, nemlig
skærmlåskoden (aendringskode(..., SKAERMLAAS)).

Statusserne svarer til check-betingelsen i migrering 008 – ændres de her,
skal de også ændres dér.
"""
import hashlib
import re
from dataclasses import dataclass, field, fields
from datetime import datetime, timedelta

AFVENTER = "Afventer klargøring"
KLARGJORT = "Klargjort"
UDGAAET = "Udgået"
STATUSSER = (AFVENTER, KLARGJORT, UDGAAET)

# Enhedsnavn fra ERP: store bogstaver, tal og bindestreg, 2-20 tegn (fx ISM589).
# Samme regel som check-betingelsen i migrering 007.
MAKS_NAVN = 20
NAVN_MOENSTER = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,19}$")

# Felter, som administratoren selv retter.
INFOFELTER = ("navn", "telefonnummer", "note")
# Felter, som telefonen melder tilbage ved klargøring.
RAPPORTFELTER = ("producent", "model", "serienummer", "imei", "android_version")
# Felter, der gemmes ved ændringer (svarer til inbase_mdm_update_devices i migrering 025).
GEMTE_FELTER = INFOFELTER + RAPPORTFELTER + ("status", "klargjort", "nulstillingskode", "mail",
                                            "arkiveret", "find_anmodet", "laas_op_anmodet")

# Ændringskoder: én kode pr. telefon og handling, tastes i telefonens administrator-menu.
CHROME = "chrome"          # supportkoden: vis/skjul Chrome
MAIL_TIL = "mail:til"
MAIL_FRA = "mail:fra"
SKAERMLAAS = "skaermlaas"  # godkend et skift af skærmlåsen (ellers registreres det)


@dataclass
class MdmEnhed:
    navn: str                       # enhedsnavn fra ERP, fx "ISM589" (unikt)
    telefonnummer: str = ""
    note: str = ""
    status: str = AFVENTER
    producent: str = ""
    model: str = ""
    serienummer: str = ""
    imei: str = ""
    android_version: str = ""
    klargjort: str = ""             # tidspunkt for seneste klargøring
    nulstillingskode: str = ""      # *#*#46227#*#* på telefonen → fabriksnulstilling
    mail: bool = False              # firma-mail (IMAP) i Gmail-appen
    arkiveret: str = ""             # tidspunkt, telefonen blev fjernet fra listen ("" = aktiv)
    find_anmodet: str = ""          # Find telefon: tidspunkt for anmodningen ("" = ingen)
    senest_set: str = ""            # telefonens seneste tjek (skrives højst hvert 10. minut)
    # Seneste svar på Find telefon: {lat, lng, noejagtighed, batteri, tid, modtaget} eller {fejl, …}
    position: dict = field(default_factory=dict)
    laas_op_anmodet: str = ""       # Lås skærmlåsen op: tidspunkt for anmodningen ("" = ingen)
    laas_op_klar: bool = False      # telefonens nulstillingsnøgle er aktiv (meldt af telefonen)
    laas_op_svar: dict = field(default_factory=dict)   # seneste svar: {ok, fejl, modtaget}
    app_version: str = ""           # styrings-appens version, meldt af telefonen (migrering 026)
    # Installér en app på telefonen (fx FL-UPDATE, migrering 029): pakkenavn og tidspunkt for
    # anmodningen ("" = ingen), seneste svar {pakke, ok, fejl, version, modtaget} og de
    # installerede versioner, telefonen har meldt {pakkenavn: versionCode}.
    pakke_anmodet: str = ""
    pakke_anmodet_tid: str = ""
    pakke_svar: dict = field(default_factory=dict)
    pakker: dict = field(default_factory=dict)
    oprettet_af: str = ""
    id: str = ""
    oprettet: str = ""
    opdateret: str = ""

    @property
    def visningsmodel(self) -> str:
        return " ".join(x for x in (self.producent, self.model) if x)

    def til_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def fra_dict(cls, data: dict) -> "MdmEnhed":
        navne = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in navne})


def aendringskode(nulstillingskode: str, handling: str) -> str:
    """6-cifret kode til én handling (CHROME, MAIL_TIL, MAIL_FRA, SKAERMLAAS) i
    administrator-menuen.

    Udledes af nulstillingskoden – samme beregning som AdminActivity.aendringskode på
    telefonen – så den ikke skal gemmes, og nulstillingskoden ikke kan regnes baglæns."""
    if not nulstillingskode:
        return ""
    h = hashlib.sha256(f"{handling}:{nulstillingskode}".encode("utf-8")).digest()
    return f"{int.from_bytes(h[:4], 'big') % 10**6:06d}"


def sporingsnoegle(nulstillingskode: str) -> str:
    """Nøglen, telefonen bruger til sit tjek (Find telefon) – samme beregning som
    Sporing.noegle på telefonen og inbase_mdm_phone_checkin i migrering 024."""
    if not nulstillingskode:
        return ""
    return hashlib.sha256(f"sporing:{nulstillingskode}".encode("utf-8")).hexdigest()


def kortlink(position: dict) -> str:
    """Google Maps-link til positionen ("" uden koordinater)."""
    if position.get("lat") is None or position.get("lng") is None:
        return ""
    return f"https://maps.google.com/?q={position['lat']},{position['lng']}"


def supportkode(nulstillingskode: str) -> str:
    """Kode til brugeren: viser/skjuler Chrome i administrator-menuen (*#*#46227#*#*)."""
    return aendringskode(nulstillingskode, CHROME)


def normaliser_navn(navn: str) -> str:
    """" ism589 " -> "ISM589"."""
    return str(navn or "").strip().upper()


### ----- overblik (Telefoner-siden) -----------------------------------------

# En klargjort telefon, der ikke har tjekket ind så længe, markeres (den tjekker ellers ind
# hvert 15. minut med styrings-app 8.4 – også i dvale inden for få timer).
IKKE_SET_TIMER = 24


def _tid(tekst: str) -> datetime | None:
    try:
        return datetime.fromisoformat(tekst) if tekst else None
    except ValueError:
        return None


def ikke_set(enhed: MdmEnhed, nu: datetime) -> bool:
    """Klargjort, men ikke set i IKKE_SET_TIMER timer (eller aldrig)."""
    if enhed.status != KLARGJORT:
        return False
    sidst = _tid(enhed.senest_set)
    return sidst is None or nu - sidst > timedelta(hours=IKKE_SET_TIMER)


def _version(tekst: str) -> tuple:
    try:
        return tuple(int(del_) for del_ in tekst.strip().split("."))
    except ValueError:
        return ()


def foraeldet_app(enhed: MdmEnhed, nyeste: str) -> bool:
    """Klargjort med en ældre styrings-app end nyeste (fx "8.4"). Telefoner, der ikke melder
    en version (før 8.0), er altid forældede. Uden kendt nyeste version: aldrig."""
    if enhed.status != KLARGJORT or not _version(nyeste):
        return False
    return _version(enhed.app_version) < _version(nyeste)


def siden(tekst: str, nu: datetime) -> str:
    """"2026-11-27T17:54:00" -> "for 6 min" / "for 3 t" / "for 2 dage" ("" uden tidspunkt)."""
    tid = _tid(tekst)
    if tid is None:
        return ""
    minutter = max(0, int((nu - tid).total_seconds() // 60))
    if minutter < 1:
        return "lige nu"
    if minutter < 60:
        return f"for {minutter} min"
    if minutter < 48 * 60:
        return f"for {minutter // 60} t"
    return f"for {minutter // (24 * 60)} dage"


@dataclass(frozen=True)
class Overblik:
    i_alt: int
    klargjort: int
    afventer: int
    ikke_set: int
    foraeldet: int


def overblik(enheder: list, nu: datetime, nyeste: str) -> Overblik:
    """Tallene øverst på Telefoner-siden (enheder: telefonerne i listen, ikke Arkiv)."""
    return Overblik(
        i_alt=len(enheder),
        klargjort=sum(e.status == KLARGJORT for e in enheder),
        afventer=sum(e.status == AFVENTER for e in enheder),
        ikke_set=sum(ikke_set(e, nu) for e in enheder),
        foraeldet=sum(foraeldet_app(e, nyeste) for e in enheder),
    )
