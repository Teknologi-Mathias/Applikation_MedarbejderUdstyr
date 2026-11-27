"""Ikon i proceslinjen og Windows-notifikationer.

Notifikationerne (fx "ny version er klar") vises kun, hvis brugeren har
Windows-notifikationer slået til under Indstillinger.

Lukkes vinduet, kører programmet videre i baggrunden (ikonet ved uret), indtil
man vælger "Afslut".
"""
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from app import APP_NAVN


class Notifikationer(QObject):
    vis_vindue = Signal()
    afslut = Signal()

    def __init__(self, ikon, parent=None):
        super().__init__(parent)
        self.slaaet_til = True

        self.tilgaengelig = QSystemTrayIcon.isSystemTrayAvailable()
        self.tray = QSystemTrayIcon(ikon, self)
        self.tray.setToolTip(APP_NAVN)

        menu = QMenu()
        menu.addAction(f"Åbn {APP_NAVN}", self.vis_vindue.emit)
        menu.addSeparator()
        menu.addAction("Afslut", self.afslut.emit)
        self.tray.setContextMenu(menu)
        self._menu = menu   # holdes i live

        self.tray.activated.connect(self._ikon_aktiveret)
        self.tray.messageClicked.connect(self.vis_vindue.emit)
        if self.tilgaengelig:
            self.tray.show()

    def _ikon_aktiveret(self, grund):
        if grund in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.vis_vindue.emit()

    def vis_besked(self, titel, tekst) -> bool:
        """Viser en Windows-notifikation, hvis det er slået til. Returnerer om den blev vist."""
        if not (self.slaaet_til and self.tilgaengelig and QSystemTrayIcon.supportsMessages()):
            return False
        # Logoet vises i notifikationen (i stedet for Windows' standardikon).
        self.tray.showMessage(titel, tekst, self.tray.icon(), 10_000)
        return True
