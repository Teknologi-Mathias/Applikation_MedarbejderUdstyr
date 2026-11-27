"""Indstillinger: personlige valg og (for administratorer) brugere og opdateringer.

Alle ændringer går gennem services:
- Tema og Windows-notifikationer: IndstillingerService (pr. bruger, på profilen).
- Adgangskode: SupabaseAuthService (verificerer den nuværende kode).
- Brugere og opdateringer: kun administratorer (fanerne skjules for andre).
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAVN, session
from app.services.indstillinger_service import TEMAER
from app.ui.bruger_side import BrugerSide
from app.ui.fejl import FEJL, udfoer
from app.ui.hjaelpere import lav_knap, lav_kort, lav_sidehoved, scroll_side
from app.ui.opdatering_side import OpdateringPanel


def _kort(titel, forklaring=""):
    kort = lav_kort(skygge=False)
    layout = QVBoxLayout(kort)
    layout.setContentsMargins(20, 16, 20, 16)
    layout.setSpacing(10)
    titel_label = QLabel(titel)
    titel_label.setObjectName("cardTitle")
    layout.addWidget(titel_label)
    if forklaring:
        tekst = QLabel(forklaring)
        tekst.setObjectName("cardSub")
        tekst.setWordWrap(True)
        layout.addWidget(tekst)
    return kort, layout


class GenereltPanel(QWidget):
    tema_valgt = Signal(str)
    notifikationer_valgt = Signal(bool)

    def __init__(self, tjenester):
        super().__init__()
        self.t = tjenester
        layout = scroll_side(self)
        layout.setContentsMargins(0, 12, 8, 12)

        # --- udseende og notifikationer ---
        kort, lag = _kort("Udseende og notifikationer",
                          "Gemmes på din bruger og følger dig mellem pc'er.")
        form = QFormLayout()
        self.tema_input = QComboBox()
        for noegle, navn in TEMAER.items():
            self.tema_input.addItem(navn, noegle)
        self.tema_input.currentIndexChanged.connect(self._tema_valgt)
        self.notifikationer_input = QCheckBox("Vis Windows-notifikationer (fx ny version)")
        self.notifikationer_input.toggled.connect(self._notifikationer_valgt)
        form.addRow("Tema", self.tema_input)
        form.addRow("", self.notifikationer_input)
        lag.addLayout(form)
        layout.addWidget(kort)

        # --- adgangskode ---
        kort, lag = _kort(
            "Skift adgangskode",
            f"Adgangskoden håndteres af Supabase Auth og skal være mindst "
            f"{tjenester.auth.MIN_KODE} tegn.",
        )
        form = QFormLayout()
        self.nuvaerende = QLineEdit()
        self.ny_kode = QLineEdit()
        self.gentag = QLineEdit()
        for felt in (self.nuvaerende, self.ny_kode, self.gentag):
            felt.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Nuværende kode", self.nuvaerende)
        form.addRow("Ny kode", self.ny_kode)
        form.addRow("Gentag ny kode", self.gentag)
        lag.addLayout(form)
        self.kode_status = QLabel("")
        self.kode_status.setWordWrap(True)
        knap = lav_knap("Skift adgangskode", "primary")
        knap.clicked.connect(self._skift_kode)
        raekke = QHBoxLayout()
        raekke.addWidget(self.kode_status, 1)
        raekke.addWidget(knap)
        lag.addLayout(raekke)
        layout.addWidget(kort)

        # --- forbindelse ---
        kort, lag = _kort(
            "Forbindelse",
            f"{APP_NAVN} arbejder direkte i den fælles database (Supabase). Alle ændringer gemmes "
            "med det samme og ses på andre pc'er. Uden forbindelse kan der ikke arbejdes.",
        )
        self.lagring_status = QLabel(f"ONLINE – {tjenester.kilde}")
        self.lagring_status.setObjectName("lagringOnline")
        self.lagring_status.setWordWrap(True)
        lag.addWidget(self.lagring_status)
        layout.addWidget(kort)
        layout.addStretch()

    ### ----- visning --------------------------------------------------------

    def opdater(self):
        praef = self.t.indstillinger.praeference(session.brugernavn() or "")
        for felt in (self.tema_input, self.notifikationer_input):
            felt.blockSignals(True)
        self.tema_input.setCurrentIndex(max(self.tema_input.findData(praef["tema"]), 0))
        self.notifikationer_input.setChecked(bool(praef["windows_notifikationer"]))
        for felt in (self.tema_input, self.notifikationer_input):
            felt.blockSignals(False)

    ### ----- handlinger -----------------------------------------------------

    def _tema_valgt(self):
        tema = self.tema_input.currentData()
        if udfoer(self, self.t.indstillinger.gem_praeference, session.brugernavn(),
                  tema=tema) is not FEJL:
            self.tema_valgt.emit(tema)

    def _notifikationer_valgt(self, til):
        if udfoer(self, self.t.indstillinger.gem_praeference, session.brugernavn(),
                  windows_notifikationer=til) is not FEJL:
            self.notifikationer_valgt.emit(til)

    def _skift_kode(self):
        resultat = udfoer(self, self.t.auth.skift_egen_kode, session.brugernavn(),
                          self.nuvaerende.text(), self.ny_kode.text(), self.gentag.text())
        for felt in (self.nuvaerende, self.ny_kode, self.gentag):
            felt.clear()
        if resultat is not FEJL:
            self.kode_status.setObjectName("info")
            self.kode_status.setText("Adgangskoden er skiftet.")
        else:
            self.kode_status.setObjectName("feltFejl")
            self.kode_status.setText("Adgangskoden er IKKE skiftet.")
        self.kode_status.style().unpolish(self.kode_status)
        self.kode_status.style().polish(self.kode_status)


class IndstillingerSide(QWidget):
    def __init__(self, tjenester):
        super().__init__()
        self.t = tjenester
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 24)
        layout.setSpacing(10)
        hoved, _ = lav_sidehoved("Indstillinger", "Personlige valg og administration.")
        layout.addLayout(hoved)

        self.generelt = GenereltPanel(tjenester)
        self.brugere = BrugerSide(tjenester.auth)
        self.opdateringer = OpdateringPanel(tjenester)

        self.faner = QTabWidget()
        self.faner.tabBar().setCursor(Qt.CursorShape.PointingHandCursor)
        self._paneler = [
            (self.generelt, "Generelt", "Tema, notifikationer og adgangskode", False),
            (self.brugere, "Brugere", "Brugerkartotek, roller og moduladgang", True),
            (self.opdateringer, "Opdateringer", f"Udgiv nye versioner af {APP_NAVN} til alle pc'er",
             True),
        ]
        for panel, navn, tip, _ in self._paneler:
            index = self.faner.addTab(panel, navn)
            self.faner.setTabToolTip(index, tip)
        self.faner.currentChanged.connect(lambda _i: self.opdater())
        layout.addWidget(self.faner, 1)

    def anvend_rolle(self, admin: bool):
        for index, (_, _, _, kun_admin) in enumerate(self._paneler):
            self.faner.setTabVisible(index, admin or not kun_admin)
        if not admin and self._paneler[self.faner.currentIndex()][3]:
            self.faner.setCurrentIndex(0)

    def opdater(self):
        panel = self.faner.currentWidget()
        if hasattr(panel, "opdater"):
            panel.opdater()
