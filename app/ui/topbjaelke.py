"""Topbjælken: logo og navn, sidernes faner (Telefoner · Arkiv …), knappen for en ny
version, forbindelsen, den indloggede bruger, Indstillinger (tandhjul) og Log ud.

Nye moduler bliver nye faner (SIDER i hovedvinduet) – bjælken kender ikke siderne selv.
"""
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
)

from app import APP_BESKRIVELSE, APP_NAVN, VERSION
from app.ui import ikoner
from app.ui.hjaelpere import lav_knap, lav_logo
from app.ui.theme import FARVER

# Forbindelsens tilstand (vises til højre i bjælken).
ONLINE = "online"
FORBINDER = "forbinder"
MISTET = "mistet"

INDSTILLINGER = "indstillinger"


class Topbjaelke(QFrame):
    side_valgt = Signal(str)        # sidens nøgle eller INDSTILLINGER
    log_ud = Signal()
    opdatering_valgt = Signal()

    def __init__(self, sider):
        """sider: [(nøgle, tekst, ikon), ...] – fanerne i den viste rækkefølge."""
        super().__init__()
        self.setObjectName("topbjaelke")
        self.setFixedHeight(64)
        raekke = QHBoxLayout(self)
        raekke.setContentsMargins(20, 0, 16, 0)
        raekke.setSpacing(8)

        logo = lav_logo(34)
        titel = QLabel(APP_NAVN)
        titel.setObjectName("appTitle")
        for widget in (logo, titel):
            widget.setToolTip(f"{APP_BESKRIVELSE}\n{VERSION}")
        raekke.addWidget(logo)
        raekke.addSpacing(4)
        raekke.addWidget(titel)
        raekke.addSpacing(24)

        self.gruppe = QButtonGroup(self)
        self.gruppe.setExclusive(True)
        self.knapper = {}               # sidenøgle -> knap (og INDSTILLINGER -> tandhjul)
        self._ikoner = {}               # knap -> ikonnavn
        for noegle, tekst, ikon in sider:
            knap = QPushButton(tekst.replace("&", "&&"))   # "&" er ellers genvejstast i Qt
            knap.setProperty("topnav", True)
            knap.setFixedHeight(64)               # understregningen ligger i bjælkens bund
            knap.setCheckable(True)
            knap.setIconSize(QSize(17, 17))
            knap.setCursor(Qt.CursorShape.PointingHandCursor)
            knap.clicked.connect(lambda _=False, n=noegle: self.side_valgt.emit(n))
            self.gruppe.addButton(knap)
            self.knapper[noegle] = knap
            if ikon:
                self._ikoner[knap] = ikon
            raekke.addWidget(knap)
        raekke.addStretch()

        # Central opdatering: vises, når en ny version er klar (hovedvinduet).
        self.opdatering_knap = lav_knap("", "primary")
        self.opdatering_knap.setVisible(False)
        self.opdatering_knap.clicked.connect(self.opdatering_valgt.emit)
        raekke.addWidget(self.opdatering_knap, 0, Qt.AlignmentFlag.AlignVCenter)
        raekke.addSpacing(6)
        self.lagring_label = QLabel("")
        raekke.addWidget(self.lagring_label, 0, Qt.AlignmentFlag.AlignVCenter)
        raekke.addSpacing(14)

        bruger = QVBoxLayout()
        bruger.setSpacing(0)
        bruger.addStretch()
        self.bruger_label = QLabel("")
        self.bruger_label.setObjectName("topBruger")
        self.rolle_label = QLabel("")
        self.rolle_label.setObjectName("topRolle")
        bruger.addWidget(self.bruger_label)
        bruger.addWidget(self.rolle_label)
        bruger.addStretch()
        raekke.addLayout(bruger)
        raekke.addSpacing(4)

        self.indstillinger_knap = QToolButton()
        self.indstillinger_knap.setObjectName("topIkon")
        self.indstillinger_knap.setCheckable(True)
        self.indstillinger_knap.setToolTip("Indstillinger")
        self.indstillinger_knap.setAccessibleName("Indstillinger")
        self.indstillinger_knap.setCursor(Qt.CursorShape.PointingHandCursor)
        self.indstillinger_knap.clicked.connect(lambda: self.side_valgt.emit(INDSTILLINGER))
        self.gruppe.addButton(self.indstillinger_knap)
        self._ikoner[self.indstillinger_knap] = "indstillinger"
        self.knapper[INDSTILLINGER] = self.indstillinger_knap
        self.log_ud_knap = QToolButton()
        self.log_ud_knap.setObjectName("topIkon")
        self.log_ud_knap.setToolTip("Log ud")
        self.log_ud_knap.setAccessibleName("Log ud")
        self.log_ud_knap.setCursor(Qt.CursorShape.PointingHandCursor)
        self.log_ud_knap.clicked.connect(self.log_ud.emit)
        self._ikoner[self.log_ud_knap] = "log_ud"
        for knap in (self.indstillinger_knap, self.log_ud_knap):
            knap.setIconSize(QSize(20, 20))
            raekke.addWidget(knap)
        self.opdater_ikoner()

    def opdater_ikoner(self):
        """Ikonerne farves efter temaet – kaldes igen ved temaskift."""
        for knap, navn in self._ikoner.items():
            knap.setIcon(ikoner.ikon(navn, FARVER["sidebar_tekst"], "#FFFFFF"))

    def marker(self, noegle):
        """Markér fanen (eller tandhjulet) for den aktive side."""
        knap = self.knapper.get(noegle)
        if knap:
            knap.setChecked(True)

    def saet_bruger(self, bruger: dict):
        """Brugernavnet er identiteten i programmet; visningsnavnet står i tooltip."""
        self.bruger_label.setText(bruger.get("brugernavn", ""))
        self.rolle_label.setText(bruger.get("rolle", ""))
        for label in (self.bruger_label, self.rolle_label):
            label.setToolTip(f"Logget ind som {bruger.get('navn', '')}")

    def saet_opdatering(self, version: str | None) -> None:
        """Knappen "Ny version" – skjult, når der ingen opdatering er."""
        self.opdatering_knap.setVisible(bool(version))
        if version:
            self.opdatering_knap.setText(f"⬆  Version {version} er klar")
            self.opdatering_knap.setToolTip("Klik for at se, hvad der er nyt, og opdatere")

    def saet_forbindelse(self, tilstand: str, sidst_opdateret: str = "") -> None:
        """Online / Forbinder / Forbindelse mistet + seneste vellykkede tjek."""
        sidst = f" · {sidst_opdateret}" if sidst_opdateret else ""
        tekst, navn, tip = {
            ONLINE: (f"● Online{sidst}", "lagringOnline",
                     "Forbundet til den fælles database. Forbindelsen tjekkes hvert minut."),
            FORBINDER: ("● Forbinder…", "lagringForbinder", "Opretter forbindelse til databasen."),
            MISTET: (f"● Forbindelse mistet{sidst}", "lagringOffline",
                     "Ingen forbindelse til databasen – ændringer kan ikke gemmes. "
                     "Der prøves igen hvert minut. Tidspunktet er seneste vellykkede tjek."),
        }[tilstand]
        self.lagring_label.setObjectName(navn)
        self.lagring_label.setText(tekst)
        self.lagring_label.setToolTip(tip)
        self.lagring_label.style().unpolish(self.lagring_label)
        self.lagring_label.style().polish(self.lagring_label)
