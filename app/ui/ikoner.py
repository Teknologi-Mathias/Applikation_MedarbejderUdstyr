"""Enkle streg-ikoner til topbjælken – ét fælles sæt, farvet efter temaet.

Ikonerne understøtter teksten; de erstatter den aldrig. Alle er tegnet på et
24×24-gitter med samme stregtykkelse, så de ser ens ud. Farven sættes, når
ikonet laves (FARVER fra temaet), så ikoner skal laves igen ved temaskift.

Nyt ikon: tilføj SVG-elementer under et navn i _FORMER.
"""
from PySide6.QtGui import QGuiApplication, QIcon, QPixmap

_FORMER = {
    "telefon": '<rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/>',
    "arkiv": '<rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v10a1 1 0 0 0 1 1h12a1 '
             '1 0 0 0 1-1V9M10 13h4"/>',
    "indstillinger": '<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="7"/>'
                     '<g stroke-width="3"><path d="M19 12h3M2 12h3M12 19v3M12 2v3"/>'
                     '<path d="M16.9 16.9l2.2 2.2M4.9 4.9l2.2 2.2M16.9 7.1l2.2-2.2M4.9 19.1l2.2-2.2"/>'
                     '</g>',
    "log_ud": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5M21 '
              '12H9"/>',
}
NAVNE = tuple(_FORMER)


def svg(navn: str, farve: str, px: int = 48) -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
            f'width="{px}" height="{px}" '
            f'fill="none" stroke="{farve}" stroke-width="2" stroke-linecap="round" '
            f'stroke-linejoin="round">{_FORMER[navn]}</svg>')


def pixmap(navn: str, farve: str, stoerrelse: int = 18) -> QPixmap:
    """Skarpt også på skærme med skalering (tegnes i skærmens opløsning)."""
    skala = QGuiApplication.instance().devicePixelRatio() if QGuiApplication.instance() else 1
    pix = QPixmap()
    pix.loadFromData(svg(navn, farve, round(stoerrelse * skala)).encode("utf-8"), "SVG")
    pix.setDevicePixelRatio(skala)
    return pix


def ikon(navn: str, farve: str, valgt_farve: str | None = None, stoerrelse: int = 18) -> QIcon:
    """QIcon med egen farve til valgt tilstand (fx hvid på den markerede menuknap)."""
    resultat = QIcon()
    resultat.addPixmap(pixmap(navn, farve, stoerrelse), QIcon.Mode.Normal, QIcon.State.Off)
    resultat.addPixmap(pixmap(navn, valgt_farve or farve, stoerrelse),
                       QIcon.Mode.Normal, QIcon.State.On)
    return resultat
