"""Hovedvinduet: sætter siderne sammen og styrer log på, roller, tema,
central opdatering og baggrundsdrift.

Hovedvinduet indeholder ingen forretningsregler. Siderne (Telefoner, Arkiv,
Indstillinger) henter selv deres data via services, når de vises.

Session: hvert minut kontrolleres det, at sessionen stadig er gyldig, og at
brugeren stadig er aktiv med samme rolle og moduladgang. Er den udløbet, eller
er adgangen lukket, logges brugeren ud på en kontrolleret måde (åbne dialoger
lukkes, data fjernes fra siderne, log på-skærmen vises).
"""
import logging
import time

from PySide6.QtCore import Qt, QTime, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAVN, session
from app.domain import adgang
from app.repositories.fejl import DataFejl, KompatibilitetsFejl, SessionUdloebetFejl
from app.ui import fejl as ui_fejl
from app.ui.baggrund import koer_i_baggrund
from app.ui.fejl import FEJL, udfoer
from app.ui.hjaelpere import lav_app_ikon, lav_sidehoved
from app.ui.indstillinger_side import IndstillingerSide
from app.ui.login_dialog import LoginDialog
from app.ui.mdm_side import MdmArkivSide, MdmSide
from app.ui.notifikationer import Notifikationer
from app.ui.opdatering_dialog import OpdateringDialog
from app.ui.sidebar import FORBINDER, INDSTILLINGER, MISTET, ONLINE, Sidebar
from app.ui.theme import anvend_tema

log = logging.getLogger(__name__)

LAAS = "  🔒"
STARTSIDE = "telefoner"

# Venstremenuen viser hovedområderne; et områdes undersider vises som faner øverst
# i arbejdsområdet (et område med én side har ingen faner). Indstillinger er
# tandhjulet ved brugerområdet. Sidenøglerne styrer adgangen (adgang.modul_for_side):
# alle områder ses af alle; moduler uden adgang vises med 🔒 og LaastSide.
# Nyt modul: et område her + modulet i app/domain/adgang.py.
# (nøgle, menutekst, ikon, [(side, fanetekst), ...])
OMRAADER = [
    ("telefoner", "Telefoner (MDM)", "telefon", [
        ("telefoner", "Telefoner"),
        ("telefoner_arkiv", "Arkiv"),
    ]),
]
# Side -> område (Indstillinger hører ikke til et område).
OMRAADE_FOR_SIDE = {side: noegle for noegle, _, _, sider in OMRAADER for side, _ in sider}
ALLE_SIDER = [side for _, _, _, sider in OMRAADER for side, _ in sider] + [INDSTILLINGER]


class LaastSide(QWidget):
    """Vises i stedet for et modul, brugeren ikke har adgang til."""

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        hoved, _ = lav_sidehoved("Ingen adgang", "")
        layout.addLayout(hoved)
        self.tekst = QLabel("")
        self.tekst.setObjectName("advarsel")
        self.tekst.setWordWrap(True)
        layout.addWidget(self.tekst)
        layout.addStretch()

    def vis(self, modul: str) -> None:
        navn = adgang.MODULER.get(modul, modul)
        self.tekst.setText(f"🔒  Du har ikke adgang til {navn}. Kontakt en administrator, hvis "
                           "du skal have adgang.")


class MainWindow(QMainWindow):
    OPDATERINGS_INTERVAL = 60_000  # 60 sekunder, angivet i millisekunder
    VERSIONS_TJEK = 4 * 3600       # sekunder mellem tjek for en ny version af IN-BASE
    BAGGRUNDS_TJEK = 5 * 60        # sekunder mellem sessionstjek, mens vinduet er skjult

    def __init__(self, tjenester):
        super().__init__()
        self.t = tjenester
        self.setWindowTitle(APP_NAVN)
        self.setWindowIcon(lav_app_ikon())
        self.resize(1360, 880)
        self.setMinimumSize(1100, 720)

        self.notifikationer = Notifikationer(lav_app_ikon(), self)
        self.notifikationer.vis_vindue.connect(self.vis_fra_baggrund)
        self.notifikationer.afslut.connect(self.afslut)
        self._afslutter = False
        self._baggrund_forklaret = False
        self._logger_ud = False
        # Central opdatering (app/services/opdatering_service.py).
        self.instans = None              # EnkeltInstans (main.py) – frigives før en opdatering
        self._opdatering = None          # seneste Status fra find()
        self._opdatering_fil = None      # hentet og kontrolleret installer
        self._opdatering_tjekker = False
        self._opdatering_tjekket = None  # time.monotonic() for seneste tjek
        self._opdatering_meldt = None    # version, der er vist en notifikation for
        self._tikker = False             # et sessionstjek kører i baggrunden
        self._tjekket = None             # time.monotonic() for seneste sessionstjek
        ui_fejl.saet_session_haandtering(self._session_udloebet)
        # Med ikon ved uret lukkes programmet kun via "Afslut".
        QApplication.instance().setQuitOnLastWindowClosed(not self.notifikationer.tilgaengelig)

        self._opbyg_gui()

        self.timer = QTimer(self)
        self.timer.setInterval(self.OPDATERINGS_INTERVAL)
        self.timer.timeout.connect(self._minut_tik)
        self.timer.start()

    ### ----- opbygning ------------------------------------------------------

    def _opbyg_gui(self):
        central = QWidget()
        central.setObjectName("pageRoot")
        self.setCentralWidget(central)
        rod = QHBoxLayout(central)
        rod.setContentsMargins(0, 0, 0, 0)
        rod.setSpacing(0)

        self.sidebar = Sidebar(OMRAADER)
        self.sidebar.omraade_valgt.connect(self.vis_omraade)
        self.sidebar.log_ud.connect(self.log_ud)
        self.sidebar.opdatering_valgt.connect(self.vis_opdatering)
        self.stak = QStackedWidget()
        # Kontekstuel topmenu: det aktive områdes undersider.
        self._omraade = None
        self._sidste_side = {}          # område -> senest viste underside
        self.faner = QTabBar()
        self.faner.setExpanding(False)
        self.faner.setDrawBase(False)
        self.faner.setCursor(Qt.CursorShape.PointingHandCursor)
        self.faner.currentChanged.connect(self._fane_valgt)
        self.fane_ramme = QWidget()
        self.fane_ramme.setObjectName("omraadeFaner")
        fane_lag = QHBoxLayout(self.fane_ramme)
        fane_lag.setContentsMargins(32, 18, 32, 0)
        fane_lag.addWidget(self.faner)
        fane_lag.addStretch()
        arbejdsomraade = QVBoxLayout()
        arbejdsomraade.setContentsMargins(0, 0, 0, 0)
        arbejdsomraade.setSpacing(0)
        arbejdsomraade.addWidget(self.fane_ramme)
        arbejdsomraade.addWidget(self.stak, 1)
        rod.addWidget(self.sidebar)
        rod.addLayout(arbejdsomraade, 1)

        self.sider = {}
        self.telefoner = MdmSide(self.t.mdm)
        self._tilfoej("telefoner", self.telefoner)
        self.telefoner_arkiv = MdmArkivSide(self.t.mdm)
        self._tilfoej("telefoner_arkiv", self.telefoner_arkiv)
        self.indstillinger = IndstillingerSide(self.t)
        self.indstillinger.generelt.tema_valgt.connect(self.skift_tema)
        self.indstillinger.generelt.notifikationer_valgt.connect(self._saet_notifikationer)
        self._tilfoej(INDSTILLINGER, self.indstillinger)
        self.laast_side = LaastSide()
        self.stak.addWidget(self.laast_side)

    def _tilfoej(self, noegle, side):
        self.sider[noegle] = side
        self.stak.addWidget(side)

    ### ----- forbindelse og sessionstjek ------------------------------------

    def _saet_forbindelse(self, tilstand):
        if tilstand == ONLINE:
            self._sidst_ok = QTime.currentTime().toString("HH:mm")
        self.sidebar.saet_forbindelse(tilstand, getattr(self, "_sidst_ok", ""))

    def _minut_tik(self):
        if session.bruger() is None:
            return
        if self._skal_tjekke():
            self._tjek_i_baggrund()
        if self._opdatering_tjekket is None \
                or time.monotonic() - self._opdatering_tjekket >= self.VERSIONS_TJEK:
            self._tjek_opdatering()

    def _skal_tjekke(self) -> bool:
        """Er vinduet skjult (ved uret eller minimeret), tjekkes sessionen kun hvert
        BAGGRUNDS_TJEK sekund – og med det samme, når vinduet vises igen."""
        if self.isVisible() and not self.isMinimized():
            return True
        return self._tjekket is None or time.monotonic() - self._tjekket >= self.BAGGRUNDS_TJEK

    def _tjek_i_baggrund(self):
        """Sessionstjekket (én lille profilforespørgsel) uden at fryse vinduet. Kun ét ad gangen."""
        if self._tikker:
            return
        self._tikker = True
        self._tjekket = time.monotonic()
        koer_i_baggrund(self.t.auth.kontroller_session,
                        naar_faerdig=self._tjek_faerdig, ved_fejl=self._tjek_fejl)

    def _tjek_faerdig(self, _resultat=None):
        self._tikker = False
        if session.bruger() is not None:
            self._saet_forbindelse(ONLINE)

    def _tjek_fejl(self, fejl: Exception):
        self._tikker = False
        if isinstance(fejl, SessionUdloebetFejl):
            self._session_udloebet(fejl)
        elif isinstance(fejl, DataFejl):     # fx ingen forbindelse – kun indikatoren i menuen
            log.warning("Sessionstjekket mislykkedes: %s", fejl)
            self._saet_forbindelse(MISTET)
        else:
            log.error("Sessionstjekket fejlede", exc_info=fejl)

    ### ----- navigation -----------------------------------------------------

    def vis_omraade(self, omraade):
        """Menuknap: områdets senest viste underside (ellers den første)."""
        if omraade == INDSTILLINGER:
            return self.vis_side(INDSTILLINGER)
        sider = self._sider_i(omraade)
        self.vis_side(self._sidste_side.get(omraade, sider[0][0]))

    @staticmethod
    def _sider_i(omraade):
        return next((s for n, _, _, s in OMRAADER if n == omraade), [])

    def _vis_faner(self, omraade, noegle):
        """Topmenuen: områdets undersider som faner (skjult ved én side)."""
        sider = self._sider_i(omraade)
        self.faner.blockSignals(True)
        if omraade != self._omraade:
            while self.faner.count():
                self.faner.removeTab(0)
            for _, tekst in sider:
                self.faner.addTab(tekst.replace("&", "&&"))
            self._omraade = omraade
        index = next((i for i, (side, _) in enumerate(sider) if side == noegle), -1)
        if index >= 0:
            self.faner.setCurrentIndex(index)
        self.faner.blockSignals(False)
        self.fane_ramme.setVisible(len(sider) > 1)

    def _fane_valgt(self, index):
        sider = self._sider_i(self._omraade)
        if 0 <= index < len(sider):
            self.vis_side(sider[index][0])

    def vis_side(self, noegle):
        side = self.sider[noegle]
        omraade = OMRAADE_FOR_SIDE.get(noegle)
        self.sidebar.marker(omraade or INDSTILLINGER)
        self._vis_faner(omraade, noegle)
        if omraade:
            self._sidste_side[omraade] = noegle
        modul = adgang.modul_for_side(noegle)
        if not session.har_adgang(modul):
            self.laast_side.vis(modul)
            self.stak.setCurrentWidget(self.laast_side)
            return
        self.stak.setCurrentWidget(side)
        # Siderne hentes kun, når de åbnes (ikke hvert minut) – sparer Supabase-trafik.
        side.opdater()

    ### ----- log på, roller, tema -------------------------------------------

    def efter_log_paa(self):
        bruger = session.bruger() or {}
        praef = udfoer(self, self.t.indstillinger.praeference, bruger.get("brugernavn", ""))
        if praef is not FEJL:
            anvend_tema(QApplication.instance(), praef["tema"])
            self.notifikationer.slaaet_til = bool(praef["windows_notifikationer"])
        self.sidebar.opdater_ikoner()
        self.sidebar.saet_bruger(bruger)
        self.anvend_rolle()
        self._saet_forbindelse(FORBINDER)
        self.vis_side(STARTSIDE if session.har_adgang(adgang.TELEFONER) else INDSTILLINGER)
        self._saet_forbindelse(ONLINE)
        self._tjekket = time.monotonic()
        if self.t.opdatering is not None:
            koer_i_baggrund(self.t.opdatering.rapporter)
        self._tjek_opdatering()

    def anvend_rolle(self):
        # Et område er låst, hvis dets sider hører til et modul uden adgang
        # (fanerne fører så til LaastSide – flytningen giver ingen ny adgang).
        for noegle, tekst, _, sider in OMRAADER:
            laast = not session.har_adgang(adgang.modul_for_side(sider[0][0]))
            self.sidebar.knapper[noegle].setText(
                tekst.replace("&", "&&") + (LAAS if laast else ""))
        for side in (self.telefoner, self.telefoner_arkiv):
            side.anvend_rolle(session.har_adgang(adgang.TELEFONER))
        self.indstillinger.anvend_rolle(session.er_admin())

    def skift_tema(self, tema):
        anvend_tema(QApplication.instance(), tema)
        self.sidebar.opdater_ikoner()
        aktuel = self.stak.currentWidget()
        if aktuel in (self.telefoner, self.telefoner_arkiv):
            aktuel.anvend_filter()      # statusfarverne følger temaet – intet hentes igen

    def _saet_notifikationer(self, til):
        self.notifikationer.slaaet_til = til

    ### ----- central opdatering ---------------------------------------------

    def _find_og_hent(self, bruger):
        """Baggrundstråd: findes der en ny version? En frivillig opdatering hentes
        med det samme, så den er klar, når brugeren vælger at genstarte."""
        status = self.t.opdatering.find(bruger)
        fil = None
        if status.maal and not status.tvungen and self.t.opdatering.kan_installere:
            fil = self.t.opdatering.hent(status.maal)
        return status, fil

    def _tjek_opdatering(self):
        if self.t.opdatering is None or session.bruger() is None or self._opdatering_tjekker:
            return
        self._opdatering_tjekker = True
        self._opdatering_tjekket = time.monotonic()
        koer_i_baggrund(self._find_og_hent, dict(session.bruger()),
                        naar_faerdig=self._opdatering_fundet, ved_fejl=self._opdatering_fejl)

    def _opdatering_fundet(self, resultat):
        self._opdatering_tjekker = False
        if session.bruger() is None:
            return
        self._opdatering, self._opdatering_fil = resultat
        maal = self._opdatering.maal
        self.sidebar.saet_opdatering(maal.version if maal else None)
        if self._opdatering.tvungen:
            self.vis_opdatering()
        elif maal and self._opdatering_fil and self._opdatering_meldt != maal.version:
            self._opdatering_meldt = maal.version
            self.notifikationer.vis_besked(f"IN-BASE {maal.version} er klar",
                                           "Klik på knappen i menuen for at opdatere.")

    def _opdatering_fejl(self, fejl):
        self._opdatering_tjekker = False
        if isinstance(fejl, KompatibilitetsFejl):
            QMessageBox.critical(self, "Databasen skal opdateres", str(fejl))
            self.afslut()
        elif isinstance(fejl, SessionUdloebetFejl):
            self._session_udloebet(fejl)
        else:   # ingen forbindelse o.l. – der prøves igen ved næste tjek
            log.warning("Tjek for ny version mislykkedes: %s", fejl)

    def vis_opdatering(self):
        status = self._opdatering
        if status is None or self.t.opdatering is None:
            return
        dialog = OpdateringDialog(self, self.t.opdatering, status, self._opdatering_fil)
        if dialog.exec() and dialog.installer_sti:
            if self.instans is not None:
                self.instans.frigiv()      # installeren må ikke se IN-BASE som kørende
            if udfoer(self, self.t.opdatering.installer, dialog.installer_sti) is not FEJL:
                self.afslut()
            elif self.instans is not None:
                self.instans.start()       # installeren kom ikke i gang – kør videre
        elif status.tvungen:
            self.afslut()

    ### ----- log ud ---------------------------------------------------------

    def log_ud(self):
        """Lukker adgangen: ingen session, ingen baggrundstjek, ingen data på siderne."""
        log.info("Bruger %s logger ud", session.brugernavn())
        self._logger_ud = True
        self.timer.stop()
        self.t.auth.log_ud()
        session.log_ud()
        self._ryd_sider()
        self.hide()
        self._logger_ud = False
        self.log_paa()

    def _ryd_sider(self):
        self._opdatering, self._opdatering_fil, self._opdatering_tjekket = None, None, None
        self._tjekket = None
        self.sidebar.saet_opdatering(None)
        for side in (self.telefoner, self.telefoner_arkiv):
            side.ryd()

    def _session_udloebet(self, fejl):
        """Sessionen er udløbet, eller adgangen er lukket: log ud på en kontrolleret måde.

        Åbne dialoger lukkes, og selve log ud sker, når den aktuelle handling er
        afsluttet (så ingen dialog fortsætter i den gamle session).
        """
        if self._logger_ud or session.bruger() is None:
            return
        self._logger_ud = True
        self.timer.stop()
        log.warning("Logger %s ud: %s", session.brugernavn(), fejl)
        QMessageBox.warning(self, "Log på igen", str(fejl))
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                widget.reject()
        QTimer.singleShot(0, self.log_ud)

    def log_paa(self):
        """Viser log på-skærmen. Annulleres den, afsluttes programmet."""
        dialog = LoginDialog(self.t.auth)
        if not dialog.exec():
            self.afslut()
            return
        session.log_ind(dialog.bruger)
        self.efter_log_paa()
        self.timer.start()
        self.showNormal()
        self.raise_()
        self.activateWindow()

    ### ----- baggrund og lukning --------------------------------------------

    def closeEvent(self, event):
        """Luk-knappen skjuler vinduet; programmet kører videre ved uret."""
        if self._afslutter or not self.notifikationer.tilgaengelig:
            event.accept()
            return
        event.ignore()
        self.hide()
        if not self._baggrund_forklaret:
            self._baggrund_forklaret = True
            self.notifikationer.vis_besked(
                f"{APP_NAVN} kører i baggrunden",
                "Højreklik på ikonet ved uret og vælg Afslut for at lukke helt.",
            )

    def vis_fra_baggrund(self):
        if session.bruger() is None:
            return   # log på-skærmen er åben
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self._tjek_i_baggrund()   # skjult blev der kun tjekket hvert 5. minut

    def afslut(self):
        self._afslutter = True
        self.notifikationer.tray.hide()
        QApplication.quit()
