"""Farver, stylesheet og palette for hele programmet – det centrale temasystem.

To temaer: "lilla" (standard, mørkt blødt lilla bygget op om #341539) og
"lys". Alle farver ligger i TEMAER og bruges som @TOKENS i stylesheetet.
Statusfarver er semantiske toner (rød/gul/grøn/blå/intet/grå), så nye
statusser kun skal have en tone – ikke en farve pr. tema.

Nyt tema: tilføj en palette i TEMAER med de samme nøgler. Widgets må ikke
hardcode farver; brug FARVER, tonerne eller objectName + stylesheet.

FARVER og STATUS_STIL ændres på stedet ved temaskift, så tabellerne følger med
uden genstart.
"""
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from app.domain import mdm_enhed as md
from app.infrastructure.stier import ASSETS_MAPPE

TEMAER = {
    "lilla": {
        "farver": {
            "bg": "#1E0D22", "sidebar": "#160A19", "sidebar_hover": "#2A1430",
            "sidebar_tekst": "#D8C6DD", "sidebar_tekst_staerk": "#FFFFFF",
            "surface": "#341539", "surface_2": "#3D1B43", "hover": "#4A2652",
            "border": "#52305A", "border_strong": "#6B4373",
            "text": "#F4EAF6", "muted": "#BBA4C1", "dim": "#8C7592",
            "primary": "#9B4FB3", "primary_hover": "#AE62C6",
            "primary_soft": "#4F2659", "primary_tekst": "#E9D5F0",
            "danger_bg": "#4D1F2E", "danger_hover": "#5C2537",
            "danger_border": "#6E2A3E", "danger_tekst": "#FFB3BE",
            "groen": "#5FD4A4", "groen_bg": "#1D4237", "groen_tekst": "#9DEBC8",
            "soejle": "#7B5A8A", "skygge": "#6E000000", "accent": "#D08BE3",
        },
        "toner": {
            "roed": {"farve": "#F07A8A", "bg": "#4D1F2E", "tekst": "#FFB3BE"},
            "gul": {"farve": "#F2B85B", "bg": "#4A3420", "tekst": "#FFD89A"},
            "groen": {"farve": "#5FD4A4", "bg": "#1D4237", "tekst": "#9DEBC8"},
            "blaa": {"farve": "#9B8CF5", "bg": "#352D63", "tekst": "#C9C0FF"},
            "intet": {"farve": "#9C8AA3", "bg": "#46304D", "tekst": "#D4C4D9"},
            "graa": {"farve": "#7E6E86", "bg": "#3B2C42", "tekst": "#B9A9C0"},
        },
        "chevron": "chevron_lys.svg", "chevron_op": "chevron_op_lys.svg",
    },
    "lys": {
        "farver": {
            # IN-STORE: sort/grå med det røde fra logoet som accent.
            "bg": "#F6F6F7", "sidebar": "#141416", "sidebar_hover": "#2A2A2E",
            "sidebar_tekst": "#B4B4BB", "sidebar_tekst_staerk": "#FFFFFF",
            "surface": "#FFFFFF", "surface_2": "#FAFAFA", "hover": "#F1F1F3",
            "border": "#E4E4E7", "border_strong": "#D4D4D8",
            "text": "#18181B", "muted": "#6B6B73", "dim": "#A1A1AA",
            "primary": "#1F1F23", "primary_hover": "#3A3A40",
            "primary_soft": "#EDEDEF", "primary_tekst": "#18181B",
            "danger_bg": "#FEF2F2", "danger_hover": "#FEE2E2",
            "danger_border": "#FECACA", "danger_tekst": "#B91C1C",
            "groen": "#10B981", "groen_bg": "#D1FAE5", "groen_tekst": "#047857",
            "soejle": "#A1A1AA", "skygge": "#160F172A", "accent": "#C8262D",
        },
        "toner": {
            "roed": {"farve": "#EF4444", "bg": "#FEE2E2", "tekst": "#B91C1C"},
            "gul": {"farve": "#F59E0B", "bg": "#FEF3C7", "tekst": "#B45309"},
            "groen": {"farve": "#10B981", "bg": "#D1FAE5", "tekst": "#047857"},
            "blaa": {"farve": "#6366F1", "bg": "#E0E7FF", "tekst": "#4338CA"},
            "intet": {"farve": "#94A3B8", "bg": "#F1F5F9", "tekst": "#64748B"},
            "graa": {"farve": "#64748B", "bg": "#E2E8F0", "tekst": "#475569"},
        },
        "chevron": "chevron.svg", "chevron_op": "chevron_op.svg",
    },
}
STANDARD_TEMA = "lys"

# Status -> tone. Nye statusser tilføjes her.
_STATUS_TONE = {
    # Telefoner (MDM)
    md.AFVENTER: "gul",
    md.KLARGJORT: "groen",
    md.UDGAAET: "graa",
}

# Aktive værdier (ændres på stedet ved temaskift).
FARVER: dict = {}
TONER: dict = {}
STATUS_STIL: dict = {}
INTET_STIL: dict = {}
aktivt_tema = STANDARD_TEMA


def _saet_palette(navn: str) -> None:
    global aktivt_tema
    tema = TEMAER.get(navn, TEMAER[STANDARD_TEMA])
    aktivt_tema = navn if navn in TEMAER else STANDARD_TEMA
    FARVER.clear()
    FARVER.update(tema["farver"])
    FARVER["chevron"] = (ASSETS_MAPPE / tema["chevron"]).as_posix()
    FARVER["chevron_op"] = (ASSETS_MAPPE / tema["chevron_op"]).as_posix()
    TONER.clear()
    TONER.update(tema["toner"])
    STATUS_STIL.clear()
    STATUS_STIL.update({noegle: TONER[tone] for noegle, tone in _STATUS_TONE.items()})
    INTET_STIL.clear()
    INTET_STIL.update(TONER["intet"])


_saet_palette(STANDARD_TEMA)


def status_stil(status: str) -> dict:
    return STATUS_STIL.get(status, INTET_STIL)


_QSS = """
QWidget { color: @TEXT; font-size: 13px; }
QMainWindow, QDialog, QMessageBox, QInputDialog { background: @BG; }
QWidget#scrollInner, QWidget#pageRoot { background: @BG; }
QScrollArea { background: transparent; border: none; }
QLabel { background: transparent; }

QToolTip {
    background: @SIDEBAR; color: @SIDEBAR_TEKST_STAERK; border: 1px solid @BORDER_STRONG;
    padding: 6px 8px; border-radius: 6px;
}

/* ---------- Topbjælke ---------- */
#topbjaelke { background: @SIDEBAR; border-bottom: 1px solid @SIDEBAR_HOVER; }
#appTitle { color: white; font-size: 18px; font-weight: 800; letter-spacing: 0.5px; }
#appSlogan { color: @MUTED; font-size: 12px; }
#sidebarFod { color: @DIM; font-size: 11px; }
/* Forbindelsen i bjælken: kun en farvet prik og diskret tekst (ingen pille). */
#topbjaelke QLabel#lagringOnline, #topbjaelke QLabel#lagringForbinder {
    background: transparent; color: @SIDEBAR_TEKST; font-weight: 600; padding: 0;
}
#topbjaelke QLabel#lagringOnline { color: @GROEN; }
#topbjaelke QLabel#lagringOffline { padding: 4px 8px; }
#topBruger { color: @SIDEBAR_TEKST_STAERK; font-size: 12px; font-weight: 700; }
#topRolle { color: @SIDEBAR_TEKST; font-size: 11px; }
QPushButton[topnav="true"] {
    padding: 0 14px; border: none; border-radius: 0; color: @SIDEBAR_TEKST;
    background: transparent; font-weight: 600; font-size: 14px;
    border-top: 3px solid transparent; border-bottom: 3px solid transparent;
}
QPushButton[topnav="true"]:hover { color: @ACCENT; }
QPushButton[topnav="true"]:checked { color: white; border-bottom: 3px solid @ACCENT; }
QToolButton#topIkon {
    background: transparent; border: none; border-radius: 6px; padding: 7px;
}
QToolButton#topIkon:hover { background: @SIDEBAR_HOVER; }
QToolButton#topIkon:checked { background: @SIDEBAR_HOVER; border-bottom: 2px solid @ACCENT; }

/* ---------- Tællelinjen over en tabel (antal + det, der kræver handling) ---------- */
#antalTekst { color: @MUTED; font-size: 12px; font-weight: 600; }
/* Markering som en lille tonet "chip" (ingen prik); valgt = fyldt med rød ramme. */
QPushButton[opmaerksom="true"] {
    background: @DANGER_BG; border: 1px solid transparent; border-radius: 11px;
    padding: 2px 10px; color: @DANGER_TEKST; font-size: 12px; font-weight: 600;
}
QPushButton[opmaerksom="true"]:hover { background: @DANGER_HOVER; }
QPushButton[opmaerksom="true"]:checked { background: @DANGER_HOVER; border: 1px solid @DANGER_TEKST; }

/* ---------- Sidehoveder og kort ---------- */
#pageTitle { font-size: 22px; font-weight: 700; color: @TEXT; }
#pageSub { color: @MUTED; font-size: 13px; }
#card { background: @SURFACE; border: 1px solid @BORDER; border-radius: 8px; }
#cardTitle { font-size: 15px; font-weight: 700; }
#cardSub { color: @MUTED; font-size: 12px; }
#statTitle { color: @MUTED; font-size: 12px; font-weight: 600; }
#statValue { font-size: 32px; font-weight: 700; }
#statSub { color: @MUTED; font-size: 12px; }
#feltFejl { color: @DANGER_TEKST; font-size: 12px; }
#sektionTitel { font-size: 14px; font-weight: 700; padding-top: 6px; }
#hjaelpTekst { color: @MUTED; font-size: 12px; }
QToolButton#infoIkon {
    background: transparent; border: none; color: @MUTED; font-size: 14px; padding: 0 2px;
}
QToolButton#infoIkon:hover { color: @PRIMARY; }
#sagTitel { font-size: 20px; font-weight: 700; }
#opgaveRaekke { background: @SURFACE; border: 1px solid @BORDER; border-radius: 10px; }
#opgaveRaekke[fokus="true"] { border: 2px solid @PRIMARY_HOVER; background: @PRIMARY_SOFT; }
#opgaveNavn { font-weight: 600; }
#opgaveMeta { color: @MUTED; font-size: 12px; }
#opgaveForsinket { color: @DANGER_TEKST; font-size: 12px; font-weight: 600; }
QProgressBar#fremdrift { background: @BORDER; border: none; border-radius: 3px; }
QProgressBar#fremdrift::chunk { background: @GROEN; border-radius: 3px; }
#advarsel {
    background: @DANGER_BG; color: @DANGER_TEKST; border: 1px solid @DANGER_BORDER;
    border-radius: 6px; padding: 8px 10px; font-size: 12px;
}
#info {
    background: @PRIMARY_SOFT; color: @PRIMARY_TEKST; border-radius: 6px;
    padding: 8px 10px; font-size: 12px;
}
#forhaandsvisning { background: @SURFACE; border: 1px solid @BORDER; border-radius: 6px; }
#streg { background: @BORDER; max-height: 1px; border: none; }
#loginKort { background: @SURFACE; border: 1px solid @BORDER; border-radius: 10px; }
#beta {
    background: @DANGER_BG; color: @DANGER_TEKST; border: 1px solid @DANGER_BORDER;
    border-radius: 6px; padding: 10px 12px; font-size: 12px; font-weight: 600;
}

/* ---------- Detaljepanelet (Telefoner/Arkiv) ---------- */
QWidget#panelIndre { background: @SURFACE; }
#panelTom { color: @MUTED; font-size: 13px; padding: 60px 12px; }
#panelTitel { font-size: 22px; font-weight: 800; letter-spacing: 0.5px; }
#panelStatus { color: @MUTED; font-size: 13px; font-weight: 600; }
#panelSektion {
    color: @DIM; font-size: 11px; font-weight: 800; letter-spacing: 1px;
    padding-top: 14px; padding-bottom: 2px; border-bottom: 1px solid @BORDER;
}
#panelEtiket { color: @MUTED; font-size: 12px; }
#panelVaerdi { font-size: 12px; font-weight: 600; }
QPushButton[variant="panel"] { text-align: left; padding: 7px 12px; }
QPushButton[variant="lille"] { padding: 4px 12px; font-size: 12px; }

/* ---------- Kodevisning (KodeDialog) ---------- */
#kodeEtiket { color: @MUTED; font-size: 12px; font-weight: 700; }
QFrame#kodeFelt { background: @SURFACE_2; border: 1px solid @BORDER_STRONG; border-radius: 8px; }
#kodeVaerdi {
    font-family: "Cascadia Mono", "Consolas", monospace; font-size: 34px; font-weight: 700;
    letter-spacing: 3px; color: @TEXT;
}
#kodeTrinNr {
    background: @PRIMARY_SOFT; color: @PRIMARY_TEKST; border-radius: 11px;
    font-size: 11px; font-weight: 800;
}

/* ---------- Faner: tydelige knapper med ramme og hover ---------- */
QTabWidget::pane { border: none; background: transparent; }
QTabWidget::tab-bar { left: 0; }
QTabBar::tab {
    background: transparent; color: @MUTED; padding: 8px 2px; margin: 0 22px 8px 0;
    border: none; border-bottom: 2px solid transparent; font-weight: 600; font-size: 14px;
}
QTabBar::tab:hover { color: @TEXT; }
QTabBar::tab:selected { color: @TEXT; border-bottom: 2px solid @ACCENT; }

/* ---------- Knapper ---------- */
QPushButton {
    background: @SURFACE_2; border: 1px solid @BORDER; border-radius: 6px;
    padding: 8px 16px; font-weight: 600; color: @TEXT;
}
QPushButton:hover { background: @HOVER; border-color: @BORDER_STRONG; }
QPushButton:pressed { background: @PRIMARY_SOFT; }
QPushButton:disabled { color: @DIM; background: @SURFACE; border-color: @BORDER; }
QPushButton[variant="primary"] {
    background: @PRIMARY; color: white; border: 1px solid @PRIMARY;
}
QPushButton[variant="primary"]:hover {
    background: @PRIMARY_HOVER; border-color: @PRIMARY_HOVER;
}
QPushButton[variant="primary"]:disabled {
    background: @PRIMARY_SOFT; color: @DIM; border-color: @PRIMARY_SOFT;
}
QPushButton[variant="danger"] {
    background: @DANGER_BG; color: @DANGER_TEKST; border: 1px solid @DANGER_BORDER;
}
QPushButton[variant="danger"]:hover { background: @DANGER_HOVER; }
QToolButton[variant="menu"] {
    background: @SURFACE_2; border: 1px solid @BORDER; border-radius: 6px;
    padding: 8px 28px 8px 16px; font-weight: 600; color: @TEXT;
}
QToolButton[variant="menu"]:hover { background: @HOVER; border-color: @BORDER_STRONG; }
QToolButton[variant="menu"]::menu-indicator {
    image: url(@CHEVRON); width: 10px; height: 7px;
    subcontrol-position: right center; right: 10px;
}
QMenu {
    background: @SURFACE; border: 1px solid @BORDER_STRONG; border-radius: 8px; padding: 4px;
}
QMenu::item { padding: 8px 22px 8px 14px; border-radius: 6px; }
QMenu::item:selected { background: @PRIMARY_SOFT; color: @PRIMARY_TEKST; }
QMenu::item:disabled { color: @DIM; }
QMenu::separator { height: 1px; background: @BORDER; margin: 4px 8px; }

/* ---------- Felter ---------- */
QLineEdit, QDateEdit, QDateTimeEdit, QComboBox, QPlainTextEdit, QTextEdit, QSpinBox {
    background: @SURFACE_2; border: 1px solid @BORDER; border-radius: 6px;
    padding: 8px 10px; selection-background-color: @PRIMARY;
    selection-color: white; color: @TEXT;
}
QPlainTextEdit, QTextEdit { padding: 6px 8px; }
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled, QDateTimeEdit:disabled,
QSpinBox:disabled {
    background: @SURFACE; color: @DIM;
}
QLineEdit:read-only, QPlainTextEdit:read-only, QTextEdit:read-only { background: @SURFACE; }
QLineEdit:focus, QDateEdit:focus, QDateTimeEdit:focus, QComboBox:focus, QPlainTextEdit:focus,
QTextEdit:focus, QSpinBox:focus {
    border: 1px solid @PRIMARY_HOVER;
}
QComboBox::drop-down, QDateEdit::drop-down, QDateTimeEdit::drop-down {
    border: none; background: transparent; width: 28px;
}
QComboBox::down-arrow, QDateEdit::down-arrow, QDateTimeEdit::down-arrow {
    image: url(@CHEVRON); width: 12px; height: 8px;
}
QSpinBox { padding-right: 22px; }
QSpinBox::up-button, QSpinBox::down-button {
    background: transparent; border: none; width: 18px;
}
QSpinBox::up-arrow { image: url(@CHEVRON_OP); width: 10px; height: 7px; }
QSpinBox::down-arrow { image: url(@CHEVRON); width: 10px; height: 7px; }
QComboBox QAbstractItemView {
    background: @SURFACE; border: 1px solid @BORDER_STRONG; outline: 0;
    selection-background-color: @PRIMARY_SOFT; selection-color: @PRIMARY_TEKST; color: @TEXT;
}
QCheckBox { spacing: 8px; background: transparent; }
QCheckBox:disabled { color: @DIM; }
QCheckBox::indicator {
    width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid @BORDER_STRONG; background: @SURFACE_2;
}
QCheckBox::indicator:hover { border-color: @PRIMARY_HOVER; }
QCheckBox::indicator:checked { background: @PRIMARY; border-color: @PRIMARY_HOVER; }
QCheckBox::indicator:disabled { background: @SURFACE; border-color: @BORDER; }
QCalendarWidget QWidget { background: @SURFACE; color: @TEXT; }
QCalendarWidget QAbstractItemView:enabled {
    background: @SURFACE; color: @TEXT;
    selection-background-color: @PRIMARY; selection-color: white;
}
QCalendarWidget QToolButton { background: transparent; color: @TEXT; border: none; }

/* ---------- Tabeller og lister ---------- */
QTableWidget {
    background: @SURFACE; border: none; gridline-color: transparent;
    alternate-background-color: @SURFACE;
    selection-background-color: @PRIMARY_SOFT; selection-color: @PRIMARY_TEKST;
    outline: 0;
}
QTableWidget::item { padding: 4px 10px; border: none; border-bottom: 1px solid @BORDER; }
/* Indstillinger → Opdateringer: feltet, man trækker installeren ind i. */
QFrame#slipfelt {
    background: @SURFACE_2; border: 2px dashed @BORDER_STRONG; border-radius: 12px;
}
QFrame#slipfelt[aktiv="true"] { border: 2px dashed @PRIMARY; background: @PRIMARY_SOFT; }
/* Felter inde i tabeller (drop down-celler og redigering af en celle): kompakte,
   så de ikke skæres af rækkehøjden. */
QTableWidget QComboBox, QTableWidget QLineEdit {
    padding: 3px 8px; border-radius: 6px; margin: 2px 3px;
}
QHeaderView::section {
    background: @SURFACE_2; color: @MUTED; border: none;
    border-bottom: 1px solid @BORDER; padding: 10px; font-weight: 700;
    font-size: 12px;
}
QTableCornerButton::section { background: @SURFACE_2; border: none; }
QListWidget { background: transparent; border: none; outline: 0; }
QListWidget::item { border-bottom: 1px solid @BORDER; }
QListWidget::item:hover, QListWidget::item:selected { background: transparent; }
QListWidget[klikbar="true"]::item:hover { background: @HOVER; border-radius: 8px; }

/* ---------- Scrollbars ---------- */
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical {
    background: @BORDER_STRONG; border-radius: 4px; min-height: 30px;
}
QScrollBar::handle:vertical:hover { background: @DIM; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal {
    background: @BORDER_STRONG; border-radius: 4px; min-width: 30px;
}
QScrollBar::handle:horizontal:hover { background: @DIM; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* ---------- Diverse ---------- */
#antalBadge {
    background: @PRIMARY_SOFT; color: @PRIMARY_TEKST; border-radius: 10px;
    font-weight: 700; font-size: 12px; padding: 3px 8px;
}
#lagringOnline {
    background: @GROEN_BG; color: @GROEN_TEKST; border-radius: 8px;
    padding: 4px 8px; font-size: 11px; font-weight: 700;
}
#lagringOffline {
    background: @DANGER_BG; color: @DANGER_TEKST; border-radius: 8px;
    padding: 4px 8px; font-size: 11px; font-weight: 700;
}
#lagringForbinder {
    background: @PRIMARY_SOFT; color: @PRIMARY_TEKST; border-radius: 8px;
    padding: 4px 8px; font-size: 11px; font-weight: 700;
}
#tomTekst { color: @MUTED; padding: 44px 0; }
#loginTitel { color: @TEXT; font-size: 26px; font-weight: 700; letter-spacing: 0.5px; }
#raekkeTitel { font-weight: 600; }
#raekkeUnder { color: @MUTED; font-size: 12px; }
#laastOpgave { color: @DIM; font-size: 12px; font-style: italic; }
#milepaelTitel { color: @MUTED; font-size: 12px; font-weight: 800; letter-spacing: 1px; padding-top: 6px; }
"""


def byg_stylesheet():
    tokens = {f"@{navn.upper()}": vaerdi for navn, vaerdi in FARVER.items()}
    # Længste nøgler først, så fx @PRIMARY_HOVER ikke rammes af @PRIMARY.
    stylesheet = _QSS
    for token in sorted(tokens, key=len, reverse=True):
        stylesheet = stylesheet.replace(token, tokens[token])
    return stylesheet


def anvend_tema(app: QApplication, navn: str = STANDARD_TEMA) -> None:
    """Fusion-stilen + valgt palette, så udseendet er ens uanset systemtema."""
    _saet_palette(navn)
    app.setStyle("Fusion")

    font = QFont()
    font.setFamilies(["Segoe UI", "Inter", "Helvetica Neue", "Arial"])
    font.setPixelSize(13)
    app.setFont(font)

    palette = QPalette()
    roller = {
        QPalette.ColorRole.Window: "bg", QPalette.ColorRole.WindowText: "text",
        QPalette.ColorRole.Base: "surface_2", QPalette.ColorRole.AlternateBase: "surface",
        QPalette.ColorRole.Text: "text", QPalette.ColorRole.Button: "surface_2",
        QPalette.ColorRole.ButtonText: "text", QPalette.ColorRole.Highlight: "primary",
        QPalette.ColorRole.PlaceholderText: "dim", QPalette.ColorRole.ToolTipBase: "sidebar",
        QPalette.ColorRole.ToolTipText: "sidebar_tekst_staerk",
        QPalette.ColorRole.Link: "primary_hover",
    }
    for rolle, noegle in roller.items():
        palette.setColor(rolle, QColor(FARVER[noegle]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("white"))
    for rolle in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText,
                  QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, rolle, QColor(FARVER["dim"]))
    app.setPalette(palette)
    app.setStyleSheet(byg_stylesheet())
