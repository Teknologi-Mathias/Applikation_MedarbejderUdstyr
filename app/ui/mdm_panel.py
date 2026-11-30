"""Detaljepanelet til højre for tabellen på Telefoner og Arkiv: den valgte telefon.

Øverst navn og status, derefter det, der kræver opmærksomhed (fx "ikke set i 24 t"),
oplysningerne, koderne bag "Vis"-knapper og handlingerne som knapper. Siden bestemmer
indholdet (Oplysning, Handling) – panelet viser det og kalder handlingens funktion med den
valgte telefon. Panelet henter intet selv.
"""
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.ui.hjaelpere import lav_knap
from app.ui.theme import status_stil

BREDDE = 320


@dataclass
class Oplysning:
    etiket: str
    vaerdi: Callable                              # enhed -> str ("" = rækken skjules)
    tooltip: Callable | None = None            # enhed -> str


@dataclass
class Handling:
    tekst: str
    funktion: Callable                            # funktion(enhed)
    variant: str | None = None                 # "primary" / "danger"
    synlig: Callable | None = None             # enhed -> bool (None = altid)


class TelefonPanel(QFrame):
    """oplysninger: [Oplysning]; koder: [(etiket, funktion(enhed))];
    grupper: [(overskrift, [Handling])];
    opmaerksomhed: enhed -> [(tekst, "advarsel" eller "info")] (linjerne under status)."""

    def __init__(self, oplysninger, koder=(), grupper=(), opmaerksomhed=None, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setFixedWidth(BREDDE)
        self.enhed = None
        self._oplysninger = list(oplysninger)
        self._opmaerksomhed = opmaerksomhed
        self._handlinger = []                     # (knap, Handling)

        ydre = QVBoxLayout(self)
        ydre.setContentsMargins(1, 1, 1, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        ydre.addWidget(scroll)
        indre = QWidget()
        indre.setObjectName("panelIndre")
        scroll.setWidget(indre)
        layout = QVBoxLayout(indre)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(8)

        self.tom = QLabel("Vælg en telefon i listen for at se oplysninger, koder og handlinger.")
        self.tom.setObjectName("panelTom")
        self.tom.setWordWrap(True)
        self.tom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.tom)

        self.indhold = QWidget()
        indhold = QVBoxLayout(self.indhold)
        indhold.setContentsMargins(0, 0, 0, 0)
        indhold.setSpacing(8)
        layout.addWidget(self.indhold)
        layout.addStretch()

        self.titel = QLabel("")
        self.titel.setObjectName("panelTitel")
        self.titel.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        status = QHBoxLayout()
        status.setSpacing(6)
        self.prik = QLabel("●")
        self.status = QLabel("")
        self.status.setObjectName("panelStatus")
        status.addWidget(self.prik)
        status.addWidget(self.status)
        status.addStretch()
        indhold.addWidget(self.titel)
        indhold.addLayout(status)

        # Det, der kræver opmærksomhed (rødt), og ventende anmodninger (neutralt).
        indhold.addSpacing(4)
        self.linjer = {}
        for art in ("advarsel", "info"):
            label = QLabel("")
            label.setObjectName(art)
            label.setWordWrap(True)
            indhold.addWidget(label)
            self.linjer[art] = label

        indhold.addWidget(self._sektion("Oplysninger"))
        gitter = QGridLayout()
        gitter.setHorizontalSpacing(12)
        gitter.setVerticalSpacing(6)
        gitter.setColumnStretch(1, 1)
        self._raekker = []                        # (etiket, værdi, Oplysning)
        for nr, oplysning in enumerate(self._oplysninger):
            etiket = QLabel(oplysning.etiket)
            etiket.setObjectName("panelEtiket")
            vaerdi = QLabel("")
            vaerdi.setObjectName("panelVaerdi")
            vaerdi.setWordWrap(True)
            vaerdi.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            gitter.addWidget(etiket, nr, 0, Qt.AlignmentFlag.AlignTop)
            gitter.addWidget(vaerdi, nr, 1)
            self._raekker.append((etiket, vaerdi, oplysning))
        indhold.addLayout(gitter)

        if koder:
            indhold.addWidget(self._sektion("Koder"))
            for etiket, funktion in koder:
                raekke = QHBoxLayout()
                navn = QLabel(etiket)
                vis = lav_knap("Vis")
                vis.setProperty("variant", "lille")
                vis.clicked.connect(lambda _=False, f=funktion: self._udfoer(f))
                raekke.addWidget(navn, 1)
                raekke.addWidget(vis)
                indhold.addLayout(raekke)

        for overskrift, handlinger in grupper:
            indhold.addWidget(self._sektion(overskrift))
            for handling in handlinger:
                knap = lav_knap(handling.tekst, handling.variant or "panel")
                knap.clicked.connect(lambda _=False, f=handling.funktion: self._udfoer(f))
                indhold.addWidget(knap)
                self._handlinger.append((knap, handling))
        self.vis(None)

    @staticmethod
    def _sektion(tekst: str) -> QLabel:
        label = QLabel(tekst.upper())
        label.setObjectName("panelSektion")
        return label

    def _udfoer(self, funktion) -> None:
        if self.enhed is not None:
            funktion(self.enhed)

    def vis(self, enhed) -> None:
        """Viser enheden (None: tom tilstand). Kaldes igen ved hvert tik og temaskift."""
        self.enhed = enhed
        self.tom.setVisible(enhed is None)
        self.indhold.setVisible(enhed is not None)
        if enhed is None:
            return
        self.titel.setText(enhed.navn)
        self.status.setText(enhed.status)
        # Prikken får statussens farve fra temaet (følger temaskift, fordi vis() kaldes igen).
        self.prik.setStyleSheet(f"color: {status_stil(enhed.status)['farve']}; font-size: 14px;")
        linjer = self._opmaerksomhed(enhed) if self._opmaerksomhed else []
        for art, label in self.linjer.items():
            tekster = [tekst for tekst, a in linjer if a == art]
            label.setText("\n".join(f"●  {tekst}" for tekst in tekster))
            label.setVisible(bool(tekster))
        for etiket, vaerdi, oplysning in self._raekker:
            tekst = str(oplysning.vaerdi(enhed) or "")
            vaerdi.setText(tekst)
            vaerdi.setToolTip(oplysning.tooltip(enhed) if oplysning.tooltip else "")
            etiket.setVisible(bool(tekst))
            vaerdi.setVisible(bool(tekst))
        for knap, handling in self._handlinger:
            knap.setVisible(handling.synlig is None or bool(handling.synlig(enhed)))
