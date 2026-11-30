"""Siderne Telefoner og Arkiv: driftstelefoner registreret ved ERP-enhedsnavn og klargjort
fra pc'en.

Kun for brugere med modulet Telefoner (og administratorer). Siderne henter fra Supabase, når de
åbnes eller efter en handling – aldrig i baggrunden. Hvert minut regnes "Senest set" og
markeringerne om ud fra det hentede (tik) – uden netværk. Telefoner, der fjernes fra listen,
flyttes til Arkiv (ikke slettet), så nulstillingskoden mm. bevares.

Den valgte telefon vises i et panel til højre (app/ui/mdm_panel.py) med oplysninger, koder og
handlinger. Koderne vises i KodeDialog (store cifre, Kopiér, trin for trin).
"""
from datetime import date, datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QLabel, QMessageBox, QPushButton

from app import APP_NAVN
from app.domain import mdm_enhed as md
from app.ui.fejl import FEJL, udfoer
from app.ui.hjaelpere import lav_knap
from app.ui.liste_side import Filtervalg, Kolonne, ListeSide
from app.ui.mdm_dialoger import (
    FindTelefonDialog,
    KlargoeringDialog,
    KodeDialog,
    LaasOpDialog,
    OpdateringDialog,
    PakkeDialog,
    TelefonDialog,
    vis_tid,
)
from app.ui.mdm_panel import Handling, Oplysning, TelefonPanel
from app.ui.theme import TONER, status_stil

IKKE_SET, FORAELDET = "ikke_set", "foraeldet"
# Den hemmelige kode i Telefon-appen (åbner telefonens administrator-menu).
HEMMELIG_KODE = "*#*#46227#*#*"


def _advarsel() -> dict:
    """Rød prik og rød tekst i tabellen (fx "ikke set i 24 t"). Hentes ved hvert kald, så den
    følger temaet."""
    return {**TONER["roed"], "fremhaev": True}


class _MdmListeSide(ListeSide):
    """Fælles for Telefoner og Arkiv: kolonner, låsning, koder og CSV-eksport."""

    def __init__(self, service, titel, undertitel, ekstra_kolonner=(), parent=None):
        self._nyeste = ""        # styrings-appens nyeste version (på pc'en), fx "8.4"
        kolonner = [
            Kolonne("Enhedsnavn", 130, lambda e: e.navn, tooltip=lambda e: e.note),
            Kolonne("Telefonnr.", 130, lambda e: e.telefonnummer),
            Kolonne("Status", 150, lambda e: e.status, stil=lambda e: status_stil(e.status),
                    sortering=lambda e: md.STATUSSER.index(e.status)
                    if e.status in md.STATUSSER else 99),
            Kolonne("Mail", 60, lambda e: "Ja" if e.mail else "",
                    tooltip=lambda e: "Firma-mail (IMAP) i Gmail" if e.mail else ""),
            Kolonne("Model", 160, lambda e: e.visningsmodel,
                    tooltip=lambda e: f"Android {e.android_version}" if e.android_version else ""),
            Kolonne("App", 70, lambda e: e.app_version,
                    stil=lambda e: _advarsel() if md.foraeldet_app(e, self._nyeste) else None,
                    tooltip=lambda e: "Styrings-appens version (meldt af telefonen)"
                    + (f" – nyeste er {self._nyeste}" if md.foraeldet_app(e, self._nyeste)
                       else "")),
            *ekstra_kolonner,
            Kolonne("Klargjort", 0, lambda e: vis_tid(e.klargjort), sortering=lambda e: e.klargjort),
        ]
        filtre = [Filtervalg("Status", lambda: list(md.STATUSSER), lambda e: e.status)]
        super().__init__(titel, undertitel, kolonner, filtre=filtre, sorter_efter=0,
                         parent=parent, soegning=lambda e: f"{e.imei} {e.serienummer} {e.android_version} {e.note}",
                         enhed=("telefon", "telefoner"))
        self.service = service
        self.soegefelt.setPlaceholderText("Søg på enhedsnavn, nummer, serienr., IMEI …")

        # Almindelige brugere ser siden, men den er låst (ingen data, ingen knapper).
        self.laast_label = QLabel("🔒  Du har ikke adgang til Telefoner (MDM). Kontakt en "
                                  "administrator, hvis du skal have adgang.")
        self.laast_label.setObjectName("advarsel")
        self.laast_label.setWordWrap(True)
        self.layout().insertWidget(0, self.laast_label)
        self._admin_widgets = [self.soegefelt, self.tabel, *self.filter_felter]
        self.tabel.doubleClicked.connect(lambda _i: self._paa_valgt(self.dobbeltklik))
        self.panel = None
        self.valg_aendret.connect(self._opdater_panel)

    def _tilfoej_knapper(self, *knapper) -> None:
        for knap in knapper:
            self.tilfoej_knap(knap)
        self._admin_widgets.extend(knapper)

    def _oplysninger(self) -> list:
        """Panelets oplysninger (rækker uden værdi skjules)."""
        def app(e):
            if md.foraeldet_app(e, self._nyeste):
                return f"{e.app_version or 'ukendt'} (nyeste er {self._nyeste})"
            return e.app_version

        return [
            Oplysning("Telefonnr.", lambda e: e.telefonnummer),
            Oplysning("Model", lambda e: e.visningsmodel),
            Oplysning("Android", lambda e: e.android_version),
            Oplysning("Serienr.", lambda e: e.serienummer),
            Oplysning("IMEI", lambda e: e.imei),
            Oplysning("Styrings-app", app),
            Oplysning("Firma-mail", lambda e: "Ja" if e.mail else "Nej"),
            Oplysning("Senest set", lambda e: md.siden(e.senest_set, datetime.now()),
                      tooltip=lambda e: vis_tid(e.senest_set)),
            Oplysning("Klargjort", lambda e: vis_tid(e.klargjort)),
            Oplysning("Arkiveret", lambda e: vis_tid(e.arkiveret)),
            Oplysning("Oprettet af", lambda e: e.oprettet_af),
            Oplysning("Note", lambda e: e.note),
        ]

    def _lav_panel(self, koder, grupper, opmaerksomhed=None) -> None:
        self.panel = TelefonPanel(self._oplysninger(), koder, grupper, opmaerksomhed)
        self.tilfoej_sidepanel(self.panel)
        self._admin_widgets.append(self.panel)

    def _valgt_enhed(self):
        enhed_id = self.valgt_id()
        return next((e for e in self._poster if e.id == enhed_id), None)

    def _opdater_panel(self) -> None:
        if self.panel is not None:
            self.panel.vis(self._valgt_enhed())

    def anvend_filter(self):
        super().anvend_filter()
        self._opdater_panel()       # også ved tik og temaskift (vis → anvend_filter)

    def ryd(self):
        super().ryd()
        self._opdater_panel()

    def _eksportknap(self):
        knap = lav_knap("Eksportér CSV…")
        knap.setToolTip("Alle telefoner (også arkiverede) med nulstillings- og ændringskoder "
                        "– til opbevaring offline.")
        knap.clicked.connect(self.eksporter)
        return knap

    def dobbeltklik(self, enhed) -> None:
        self.vis_kode(enhed)

    def anvend_rolle(self, admin: bool) -> None:
        self.laast_label.setVisible(not admin)
        for widget in self._admin_widgets:
            widget.setEnabled(admin)
        if self.panel is not None:
            self.panel.setVisible(admin)
        if not admin:
            self.ryd()

    def hent(self):
        raise NotImplementedError

    ### ----- data -----------------------------------------------------------

    def opdater(self) -> None:
        adgang = self.service.har_adgang()
        self.anvend_rolle(adgang)
        if not adgang:
            return
        alle = udfoer(self, self.hent)
        if alle is not FEJL:
            self.vis(alle)

    def _paa_valgt(self, funktion):
        enhed = self._valgt_enhed()
        if enhed is None:
            QMessageBox.information(self, "Ingen valgt", "Vælg en telefon i listen først.")
            return
        funktion(enhed)

    def _bekraeft(self, titel, tekst) -> bool:
        return QMessageBox.question(
            self, titel, tekst, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    ### ----- koder og eksport -----------------------------------------------

    def eksporter(self) -> None:
        sti, _ = QFileDialog.getSaveFileName(
            self, "Eksportér telefoner og koder",
            f"{APP_NAVN} telefoner {date.today().isoformat()}.csv", "CSV-fil (*.csv)")
        if not sti:
            return
        antal = udfoer(self, self.service.eksporter_csv, sti)
        if antal is not FEJL:
            QMessageBox.information(
                self, "Eksportér CSV",
                f"{antal} telefoner (inkl. arkiverede) med koder er gemt i:\n{sti}\n\n"
                "Filen kan åbnes i Excel. Opbevar den et sikkert sted.")

    def vis_kode(self, enhed) -> None:
        kode = enhed.nulstillingskode
        note = "Del ikke koden med brugeren af telefonen."
        if not kode:
            kode = self.service.reservekode()
            if not kode:
                QMessageBox.information(
                    self, "Nulstillingskode", f"{enhed.navn} er klargjort uden egen "
                    "nulstillingskode, og der findes ingen reservekode på denne pc.")
                return
            note = (f"{enhed.navn} er klargjort uden egen nulstillingskode – dette er "
                    "reservekoden. Kræver IN-BASE Klargøring version 2 på telefonen (opdatér den "
                    "via Bluetooth – se docs/MDM_OPSAETNING.md). " + note)
        KodeDialog(self, f"Nulstillingskode – {enhed.navn}", "Nulstillingskode", kode,
                   (f"Åbn Telefon-appen, og tast {HEMMELIG_KODE}.",
                    'Indtast koden, og vælg "Fabriksnulstil telefonen".'), note).exec()

    def vis_supportkode(self, enhed) -> None:
        kode = md.supportkode(enhed.nulstillingskode or self.service.reservekode())
        if not kode:
            QMessageBox.information(self, "Supportkode",
                                    f"{enhed.navn} har ingen nulstillingskode – og dermed ingen "
                                    "supportkode.")
            return
        KodeDialog(self, f"Supportkode – {enhed.navn}", "Supportkode (Chrome)", kode,
                   (f"Åbn Telefon-appen, og tast {HEMMELIG_KODE}.",
                    'Indtast supportkoden, og vælg "Vis Chrome".',
                    'Når fejlen er løst: samme sted, vælg "Skjul Chrome".'),
                   "Koden må gives til brugeren ved fejlfinding. Den kan kun vise og skjule "
                   "Chrome (uden Google-konto) – ikke nulstille telefonen.").exec()

    def vis_skaermlaaskode(self, enhed) -> None:
        kode = md.aendringskode(enhed.nulstillingskode or self.service.reservekode(),
                                md.SKAERMLAAS)
        if not kode:
            QMessageBox.information(self, "Skærmlås",
                                    f"{enhed.navn} har ingen nulstillingskode – klargør den igen.")
            return
        KodeDialog(self, f"Skærmlås – {enhed.navn}", "Skærmlåskode", kode,
                   (f'Åbn "IN-BASE indstillinger" (eller tast {HEMMELIG_KODE}).',
                    'Indtast koden, og vælg "Skift skærmlås (godkendt)".',
                    "Tegn standardmønsteret – advarslen nulstilles."),
                   "Android kan ikke forhindre, at medarbejderen ændrer mønsteret. Ændringer uden "
                   "kode registreres og vises øverst i telefonens administrator-menu. Er mønsteret "
                   'glemt, og telefonen er låst: brug "Lås skærmlåsen op…" i panelet '
                   "(kræver IN-BASE Klargøring 8.0 eller nyere).").exec()


class MdmSide(_MdmListeSide):
    def __init__(self, service, parent=None):
        super().__init__(
            service, "", "",
            [Kolonne("Senest set", 110, lambda e: md.siden(e.senest_set, datetime.now()),
                     sortering=lambda e: e.senest_set,
                     stil=lambda e: _advarsel() if md.ikke_set(e, datetime.now()) else None,
                     tooltip=lambda e: "\n".join(t for t in (
                         f"Seneste tjek: {vis_tid(e.senest_set)}" if e.senest_set else
                         "Har ikke tjekket ind endnu",
                         "Venter på position (Find telefon)" if e.find_anmodet else "") if t))],
            parent=parent)

        # Markeringer i tællelinjen – kun synlige, når noget kræver opmærksomhed. Et klik
        # viser kun de telefoner (klik igen for alle).
        self._valgt = None
        self.markeringer = {}
        for noegle, tip in (
                (IKKE_SET, f"Klargjorte telefoner, der ikke har tjekket ind i {md.IKKE_SET_TIMER} "
                           "timer – slukket, uden net eller væk? De tjekker ellers ind hvert "
                           "15. minut. Klik for kun at vise dem."),
                (FORAELDET, "Klargjorte telefoner med en ældre styrings-app end den på denne pc. "
                            "Opdater telefoner… → Udgiv til alle telefoner. Klik for kun at vise "
                            "dem.")):
            knap = QPushButton("")
            knap.setProperty("opmaerksom", True)
            knap.setCheckable(True)
            knap.setCursor(Qt.CursorShape.PointingHandCursor)
            knap.setToolTip(tip)
            knap.setVisible(False)
            knap.clicked.connect(lambda _=False, n=noegle: self._vaelg(n))
            self.markeringer[noegle] = knap
            self.tilfoej_markering(knap)

        self.mangler_label = QLabel("")
        self.mangler_label.setObjectName("advarsel")
        self.mangler_label.setWordWrap(True)
        self.layout().insertWidget(0, self.mangler_label)

        ny = lav_knap("+ Ny telefon", "primary")
        ny.clicked.connect(self.ny)
        opdater = lav_knap("Opdater telefoner…")
        opdater.setToolTip("Udgiv en ny styrings-app til alle telefoner (de opdaterer selv), eller "
                           "opdater ældre telefoner fra denne pc – uden nulstilling.")
        opdater.clicked.connect(self.opdater_telefoner)
        self._tilfoej_knapper(ny, opdater, self._eksportknap())

        def klargjort(e):
            return e.status == md.KLARGJORT

        self._lav_panel(
            (("Nulstillingskode", self.vis_kode), ("Supportkode (Chrome)", self.vis_supportkode),
             ("Skærmlåskode", self.vis_skaermlaaskode)),
            (("Telefon", (
                Handling("Klargør (QR-kode)…", self.klargoer, "primary",
                         lambda e: e.status == md.AFVENTER),
                Handling("Klargør igen (QR-kode)…", self.klargoer,
                         synlig=lambda e: e.status != md.AFVENTER),
                Handling("Ret oplysninger…", self.rediger),
                Handling("Slå firma-mail til…", lambda e: self.skift_mail(e, True),
                         synlig=lambda e: not e.mail),
                Handling("Slå firma-mail fra…", lambda e: self.skift_mail(e, False),
                         synlig=lambda e: e.mail))),
             ("Fjernhandlinger", (
                 Handling("Find telefon…", self.find_telefon, synlig=klargjort),
                 Handling("Lås skærmlåsen op…", self.laas_op, synlig=klargjort),
                 Handling("Installér FL-UPDATE…", self.installer_fl_update, synlig=klargjort))),
             ("Tag ud af drift", (
                 Handling("Markér som udgået", self.udgaaet,
                          synlig=lambda e: e.status != md.UDGAAET),
                 Handling("Fjern fra listen (til Arkiv)…", self.arkiver, "danger")))),
            self._opmaerksomhed)
        self.anvend_rolle(False)

    def dobbeltklik(self, enhed) -> None:
        self.rediger(enhed)

    def anvend_rolle(self, admin: bool) -> None:
        super().anvend_rolle(admin)
        if not admin:
            self.mangler_label.hide()

    def hent(self):
        return self.service.hent_alle()

    def opdater(self) -> None:
        if self.service.har_adgang():
            mangler = self.service.klargoering_mangler()
            self.mangler_label.setText(mangler)
            self.mangler_label.setVisible(bool(mangler))
            self._nyeste = self.service.app_paa_pc().get("version", "")
        super().opdater()

    def vis(self, poster):
        super().vis(poster)
        self._vis_overblik()

    def ryd(self):
        super().ryd()
        self._vis_overblik()

    def tik(self) -> None:
        """Hvert minut: "Senest set" og nøgletallene følger uret – intet hentes."""
        if self._poster:
            self.vis(self._poster)

    def _opmaerksomhed(self, e) -> list:
        """Panelets linjer øverst: [(tekst, "advarsel" eller "info")]."""
        nu = datetime.now()
        linjer = []
        if md.ikke_set(e, nu):
            linjer.append((f"Ikke set i {md.IKKE_SET_TIMER} timer" if e.senest_set
                           else "Har ikke tjekket ind endnu", "advarsel"))
        if md.foraeldet_app(e, self._nyeste):
            linjer.append(("Ældre styrings-app – brug Opdater telefoner…", "advarsel"))
        if e.find_anmodet:
            linjer.append(("Venter på position (Find telefon)", "info"))
        if e.laas_op_anmodet:
            linjer.append(("Venter på oplåsning af skærmlåsen", "info"))
        if e.pakke_anmodet:
            linjer.append(("Venter på installation af FL-UPDATE", "info"))
        return linjer

    ### ----- markeringer i tællelinjen --------------------------------------

    def _vis_overblik(self) -> None:
        o = md.overblik(self._poster, datetime.now(), self._nyeste)
        for noegle, antal, tekst in (
                (IKKE_SET, o.ikke_set, f"ikke set i {md.IKKE_SET_TIMER} t"),
                (FORAELDET, o.foraeldet, "med ældre styrings-app")):
            knap = self.markeringer[noegle]
            knap.setText(f"{antal} {tekst}" + ("  ✕" if self._valgt == noegle else ""))
            knap.setVisible(antal > 0 or self._valgt == noegle)
            knap.setChecked(self._valgt == noegle)

    def _vaelg(self, noegle: str) -> None:
        self._valgt = None if self._valgt == noegle else noegle
        nu = datetime.now()
        self.ekstra_filter = {IKKE_SET: lambda e: md.ikke_set(e, nu),
                              FORAELDET: lambda e: md.foraeldet_app(e, self._nyeste)
                              }.get(self._valgt)
        self._vis_overblik()
        self.anvend_filter()

    ### ----- handlinger -----------------------------------------------------

    def ny(self) -> None:
        dialog = TelefonDialog(self, self.service)
        if dialog.exec() and dialog.resultat is not None:
            self.opdater()
            self.klargoer(dialog.resultat)

    def rediger(self, enhed) -> None:
        if TelefonDialog(self, self.service, enhed).exec():
            self.opdater()

    def klargoer(self, enhed) -> None:
        if enhed.status == md.KLARGJORT and not self._bekraeft(
                "Klargør igen", f"{enhed.navn} er allerede klargjort. Klargøre den igen "
                "(telefonen skal fabriksnulstilles)?"):
            return
        dialog = KlargoeringDialog(self, self.service, enhed)
        dialog.exec()
        if dialog.klargjort:
            self.opdater()

    def skift_mail(self, enhed, til: bool) -> None:
        """Viser ændringskoden til telefonen og gemmer derefter, at mail er slået til/fra."""
        kode = md.aendringskode(enhed.nulstillingskode, md.MAIL_TIL if til else md.MAIL_FRA)
        if not kode:
            QMessageBox.information(self, "Firma-mail",
                                    f"{enhed.navn} har ingen nulstillingskode – klargør den igen.")
            return
        handling = "slå firma-mail til" if til else "slå firma-mail fra"
        if KodeDialog(
                self, f"Firma-mail – {enhed.navn}", f"Ændringskode: {handling}", kode,
                (f'Åbn "IN-BASE indstillinger" på telefonen (eller tast {HEMMELIG_KODE}).',
                 'Indtast koden, og vælg "Brug ændringskode".',
                 "Telefonen bekræfter ændringen."),
                f"Koden må gives til brugeren – den kan kun {handling}. Kræver IN-BASE "
                f"Klargøring 4.0 eller nyere på telefonen. Gem bagefter i {APP_NAVN}, så "
                "listen passer.",
                f"Gem: {'har' if til else 'ingen'} firma-mail").exec():
            if udfoer(self, self.service.saet_mail, enhed, til) is not FEJL:
                self.opdater()

    def find_telefon(self, enhed) -> None:
        """Beder telefonen om sin position (eller viser svaret, hvis den allerede er bedt)."""
        if not enhed.find_anmodet and not enhed.position:
            enhed = udfoer(self, self.service.find_telefon, enhed)
            if enhed is FEJL:
                return
        FindTelefonDialog(self, self.service, enhed).exec()
        self.opdater()

    def installer_fl_update(self, enhed) -> None:
        """Beder én telefon om at installere FL-UPDATE fra assets/mdm (hvis den mangler eller er
        ældre) – eller viser svaret, hvis den allerede er bedt."""
        if not enhed.pakke_anmodet:
            pc = udfoer(self, self.service.fl_update_paa_pc)
            if pc is FEJL:
                return
            if pc is None:
                QMessageBox.information(self, "Installér FL-UPDATE",
                                        "assets/mdm/FL-Update.apk findes ikke på denne pc.")
                return
            har = enhed.pakker.get(pc.pakke)
            if not self._bekraeft(
                    "Installér FL-UPDATE",
                    f"Bed {enhed.navn} om at installere FL-UPDATE {pc.version} "
                    f"(versionCode {pc.version_kode})?\n\n"
                    + (f"Telefonen har meldt versionCode {har}.\n\n" if har else "")
                    + "Telefonen installerer kun, hvis FL-UPDATE mangler eller er ældre. En nyere "
                    "version røres ikke. Kun denne ene telefon påvirkes."):
                return
            enhed = udfoer(self, self.service.installer_fl_update, enhed)
            if enhed is FEJL:
                return
        PakkeDialog(self, self.service, enhed).exec()
        self.opdater()

    def laas_op(self, enhed) -> None:
        """Glemt mønster: telefonen sætter skærmlåskoden som midlertidig PIN."""
        pin = md.aendringskode(enhed.nulstillingskode, md.SKAERMLAAS)
        if not enhed.laas_op_anmodet:
            if not self._bekraeft(
                    "Lås skærmlåsen op",
                    f"Skal {enhed.navn}s skærmlås nulstilles til PIN-koden {pin}?\n\n"
                    "Telefonen gør det, næste gang den tjekker ind – med det samme, når "
                    "nogen tegner et forkert mønster eller sætter den i laderen eller en pc."):
                return
            enhed = udfoer(self, self.service.laas_op, enhed)
            if enhed is FEJL:
                return
        LaasOpDialog(self, self.service, enhed, pin).exec()
        self.opdater()

    def opdater_telefoner(self) -> None:
        apk = udfoer(self, self.service.opdaterings_apk)
        if apk is not FEJL:
            OpdateringDialog(self, self.service, apk, self._poster).exec()
            self.opdater()

    def udgaaet(self, enhed) -> None:
        if self._bekraeft("Markér som udgået", f"Markér {enhed.navn} som udgået?"):
            if udfoer(self, self.service.marker_udgaaet, enhed) is not FEJL:
                self.opdater()

    def arkiver(self, enhed) -> None:
        if self._bekraeft("Fjern fra listen",
                          f"Fjern {enhed.navn} fra listen?\n\nTelefonen flyttes til Arkiv med "
                          "nulstillingskoden – intet slettes, og den kan gendannes derfra."):
            if udfoer(self, self.service.arkiver, enhed) is not FEJL:
                self.opdater()


class MdmArkivSide(_MdmListeSide):
    """Telefoner fjernet fra listen. Koderne kan stadig ses, og telefonen kan gendannes."""

    def __init__(self, service, parent=None):
        super().__init__(
            service, "",
            "Telefoner fjernet fra listen. De er ikke slettet – nulstillingskoder mm. "
            "er bevaret, og telefonerne kan gendannes.",
            [Kolonne("Arkiveret", 130, lambda e: vis_tid(e.arkiveret),
                     sortering=lambda e: e.arkiveret)], parent=parent)
        self._tilfoej_knapper(self._eksportknap())
        self._lav_panel(
            (("Nulstillingskode", self.vis_kode), ("Supportkode (Chrome)", self.vis_supportkode)),
            (("Arkiv", (Handling("Gendan til Telefoner", self.gendan, "primary"),
                        Handling("Slet permanent…", self.slet, "danger"))),))
        self.anvend_rolle(False)

    def hent(self):
        return self.service.hent_arkiverede()

    def gendan(self, enhed) -> None:
        if udfoer(self, self.service.gendan, enhed) is not FEJL:
            self.opdater()

    def slet(self, enhed) -> None:
        if self._bekraeft(
                "Slet permanent",
                f"Slet {enhed.navn} permanent?\n\nNulstillingskoden forsvinder, og telefonen kan "
                "ikke længere nulstilles med den. Eksportér evt. en CSV-fil først.\n\n"
                "Det kan ikke fortrydes."):
            if udfoer(self, self.service.slet, enhed) is not FEJL:
                self.opdater()
