"""Små fælles byggeklodser til brugerfladen (datoer, knapper, kort).

Farver kommer altid fra temaet (objectName + stylesheet eller FARVER), så
temaskift virker overalt.
"""
from html import escape

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QColor, QCursor, QIcon
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from app.infrastructure.stier import ASSETS_MAPPE
from app.ui.theme import FARVER

### ----- datoer --------------------------------------------------------------

def laes_dato(tekst):
    return QDate.fromString(str(tekst), "yyyy-MM-dd")


def vis_dato(tekst):
    """"2026-11-30" -> "30-11-2026" (ugyldige datoer vises som de er)."""
    dato = laes_dato(str(tekst)[:10])
    return dato.toString("dd-MM-yyyy") if dato.isValid() else str(tekst)


### ----- widgets -------------------------------------------------------------

def lav_knap(tekst, variant=None, tooltip=None):
    knap = QPushButton(tekst)
    if variant:
        knap.setProperty("variant", variant)
    knap.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        knap.setToolTip(tooltip)
    return knap


def lav_info(tekst: str) -> QToolButton:
    """ⓘ ved et felt eller en knap: forklaringen vises ved hover og ved klik (så den også kan
    læses uden at holde musen stille). Teksten ombrydes."""
    knap = QToolButton()
    knap.setObjectName("infoIkon")
    knap.setText("ⓘ")
    knap.setCursor(Qt.CursorShape.WhatsThisCursor)
    knap.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    html = f"<p style='white-space:normal'>{escape(tekst)}</p>"   # rich text ombrydes
    knap.setToolTip(html)
    knap.clicked.connect(lambda: QToolTip.showText(QCursor.pos(), html, knap))
    return knap


def med_info(widget_eller_tekst, tekst: str) -> QWidget:
    """Etiket eller widget (fx et afkrydsningsfelt) med ⓘ til højre – til QFormLayout.addRow."""
    raekke = QWidget()
    lag = QHBoxLayout(raekke)
    lag.setContentsMargins(0, 0, 0, 0)
    lag.setSpacing(4)
    lag.addWidget(QLabel(widget_eller_tekst) if isinstance(widget_eller_tekst, str)
                  else widget_eller_tekst)
    lag.addWidget(lav_info(tekst))
    lag.addStretch()
    return raekke


def lav_kort(skygge=True):
    kort = QFrame()
    kort.setObjectName("card")
    if skygge:
        effekt = QGraphicsDropShadowEffect(kort)
        effekt.setBlurRadius(24)
        effekt.setOffset(0, 4)
        effekt.setColor(QColor(FARVER["skygge"]))
        kort.setGraphicsEffect(effekt)
    return kort


def lav_sidehoved(titel, undertitel):
    boks = QVBoxLayout()
    boks.setSpacing(2)
    titel_label = QLabel(titel)
    titel_label.setObjectName("pageTitle")
    under_label = QLabel(undertitel)
    under_label.setObjectName("pageSub")
    under_label.setWordWrap(True)
    boks.addWidget(titel_label)
    boks.addWidget(under_label)
    return boks, under_label


def scroll_side(side: QWidget) -> QVBoxLayout:
    """Gør siden scrollbar og returnerer layoutet til indholdet."""
    ydre = QVBoxLayout(side)
    ydre.setContentsMargins(0, 0, 0, 0)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    ydre.addWidget(scroll)
    indre = QWidget()
    indre.setObjectName("scrollInner")
    scroll.setWidget(indre)
    layout = QVBoxLayout(indre)
    layout.setContentsMargins(32, 28, 32, 28)
    layout.setSpacing(18)
    return layout


def lav_app_ikon() -> QIcon:
    """Programikonet (vinduer, proceslinje, ikon ved uret, notifikationer, log på).

    IN-BASE.ico indeholder færdige størrelser fra 16 til 256 px (lavet med
    tools/lav_ikon.py ud fra IN-STORE-MDM-ikon.svg; filnavnet bevares for installerens skyld).
    """
    ico = ASSETS_MAPPE / "IN-BASE.ico"
    return QIcon(str(ico if ico.exists() else ASSETS_MAPPE / "IN-STORE-MDM-ikon.svg"))


def lav_logo(stoerrelse: int) -> QLabel:
    """Logoet som et billede i den givne størrelse (px)."""
    label = QLabel()
    label.setPixmap(lav_app_ikon().pixmap(stoerrelse, stoerrelse))
    label.setFixedSize(stoerrelse, stoerrelse)
    return label
