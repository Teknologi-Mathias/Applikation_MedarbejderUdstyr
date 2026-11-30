"""Generisk side med søgning, filtre, knapper og en tabel over poster (fx telefoner).

Modulet bestemmer kolonnerne (Kolonne), filtrene (Filtervalg) og evt. ekstra
søgetekst (soegning); siden står for visning, søgning, sortering og for at
bevare markeringen. Rækkerne bærer postens id.
"""
from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from app.ui.hjaelpere import lav_kort, lav_sidehoved
from app.ui.widgets import ID_ROLE, SORT_ROLE, STIL_ROLE, PilleDelegate, SortItem


@dataclass
class Kolonne:
    titel: str
    bredde: int                                   # 0 = strækkes
    tekst: Callable                               # post -> str
    sortering: Optional[Callable] = None          # post -> sorteringsnøgle
    stil: Optional[Callable] = None               # post -> {"bg","tekst"} (vises som pille)
    tooltip: Optional[Callable] = None            # post -> str
    klik: str = ""                                # handling ved klik (celle_klik-signalet)


@dataclass
class Filtervalg:
    navn: str                                     # fx "Status"
    vaerdier: Callable                            # () -> [str]
    vaerdi: Callable                              # post -> str


class ListeSide(QWidget):
    # (sag_id, Kolonne.klik, QPoint): klik på en celle i en kolonne med en klik-handling.
    # Punktet er cellens nederste venstre hjørne (globalt), så drop down-menuen
    # åbner lige under cellen.
    celle_klik = Signal(str, str, object)
    valg_aendret = Signal()                       # en anden (eller ingen) række er valgt

    def __init__(self, titel, undertitel, kolonner, knapper=(), handlinger=(),
                 filtre=(), sorter_efter=2, parent=None, soegning: Optional[Callable] = None,
                 enhed: tuple = ("post", "poster")):
        """soegning: post -> ekstra tekst, der søges i (ud over cellerne).

        titel "": ingen sideoverskrift (fanen i topbjælken navngiver siden); undertitlen vises
        så som en lille hjælpetekst. ekstra_filter (post -> bool) sættes af siden selv, fx når
        en markering i tællelinjen er valgt. enhed: (ental, flertal) til tællelinjen.

        Opbygning: værktøjslinje (søgning, filtre … knapper), tællelinje ("7 telefoner" og evt.
        sidens egne markeringer … Handling) og tabellen."""
        super().__init__(parent)
        self.kolonner = list(kolonner)
        self.filtre = list(filtre)
        self.soegning = soegning
        self.ekstra_filter: Optional[Callable] = None
        self.enhed = enhed
        self._poster = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 24)
        layout.setSpacing(14)

        if titel:
            hoved, _ = lav_sidehoved(titel, undertitel)
            layout.addLayout(hoved)
        elif undertitel:
            hjaelp = QLabel(undertitel)
            hjaelp.setObjectName("hjaelpTekst")
            hjaelp.setWordWrap(True)
            layout.addWidget(hjaelp)

        vaerktoej = QHBoxLayout()
        vaerktoej.setSpacing(10)
        self.soegefelt = QLineEdit()
        self.soegefelt.setPlaceholderText("Søg på navn, lønnr., status, opgave, ansvarlig…")
        self.soegefelt.setClearButtonEnabled(True)
        self.soegefelt.setMinimumWidth(220)
        self.soegefelt.setMaximumWidth(340)
        self.soegefelt.textChanged.connect(self.anvend_filter)
        vaerktoej.addWidget(self.soegefelt, 1)
        self.filter_felter = []
        for filtervalg in self.filtre:
            felt = QComboBox()
            felt.setMinimumWidth(160)
            felt.currentIndexChanged.connect(self.anvend_filter)
            self.filter_felter.append(felt)
            vaerktoej.addWidget(felt)
        vaerktoej.addStretch()
        self._vaerktoej = vaerktoej
        for knap in knapper:
            self.tilfoej_knap(knap)
        layout.addLayout(vaerktoej)

        # Tællelinjen lige over tabellen: antal (og sidens markeringer) … Handling til højre.
        self.taellelinje = QHBoxLayout()
        self.taellelinje.setSpacing(6)
        self.antal_label = QLabel("")
        self.antal_label.setObjectName("antalTekst")
        self.taellelinje.addWidget(self.antal_label)
        self._markeringer_index = 1          # sidens markeringer indsættes efter antallet
        self.taellelinje.addStretch()
        for widget in handlinger:
            self.tilfoej_handling(widget)
        layout.addLayout(self.taellelinje)

        # Bekræftelse efter fx oprettelse (forsvinder af sig selv).
        self.besked = QLabel("")
        self.besked.setObjectName("info")
        self.besked.setWordWrap(True)
        self.besked.setVisible(False)
        self._besked_timer = QTimer(self)
        self._besked_timer.setSingleShot(True)
        self._besked_timer.timeout.connect(lambda: self.besked.setVisible(False))
        layout.addWidget(self.besked)

        # Tabellen og evt. et sidepanel til højre (tilfoej_sidepanel), fx detaljer om den valgte.
        self._indhold = QHBoxLayout()
        self._indhold.setSpacing(16)
        kort = lav_kort(skygge=False)
        kort_layout = QVBoxLayout(kort)
        kort_layout.setContentsMargins(1, 1, 1, 1)
        self.tabel = self._opret_tabel(sorter_efter)
        kort_layout.addWidget(self.tabel)
        self._indhold.addWidget(kort, 1)
        layout.addLayout(self._indhold, 1)

    def tilfoej_knap(self, knap):
        """Knap i værktøjslinjen ved søgefeltet."""
        self._vaerktoej.addWidget(knap)

    def tilfoej_handling(self, widget):
        """Widget (fx Handling-menuen) til højre i tællelinjen over tabellen."""
        self.taellelinje.addWidget(widget)

    def tilfoej_sidepanel(self, widget):
        """Panel til højre for tabellen (fx detaljer om den valgte post)."""
        self._indhold.addWidget(widget)

    def tilfoej_markering(self, widget):
        """Widget til venstre i tællelinjen, efter antallet (fx "1 ikke set i 24 t")."""
        self.taellelinje.insertWidget(self._markeringer_index, widget)
        self._markeringer_index += 1

    def _opret_tabel(self, sorter_efter):
        tabel = QTableWidget()
        tabel.setColumnCount(len(self.kolonner))
        tabel.setHorizontalHeaderLabels([k.titel for k in self.kolonner])
        tabel.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tabel.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        tabel.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tabel.setShowGrid(False)
        tabel.setAlternatingRowColors(True)
        tabel.setWordWrap(False)
        tabel.setTextElideMode(Qt.TextElideMode.ElideRight)
        tabel.verticalHeader().setVisible(False)
        tabel.verticalHeader().setDefaultSectionSize(46)

        header = tabel.horizontalHeader()
        header.setStretchLastSection(True)
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        pille = PilleDelegate(tabel)
        for index, kolonne in enumerate(self.kolonner):
            if kolonne.bredde:
                tabel.setColumnWidth(index, kolonne.bredde)
            if kolonne.stil:
                tabel.setItemDelegateForColumn(index, pille)

        tabel.setSortingEnabled(True)
        header.setSortIndicator(min(sorter_efter, len(self.kolonner) - 1),
                                Qt.SortOrder.AscendingOrder)
        tabel.cellClicked.connect(self._klik)
        tabel.itemSelectionChanged.connect(self.valg_aendret.emit)
        return tabel

    def _klik(self, raekke, kolonne):
        item = self.tabel.item(raekke, kolonne)
        handling = self.kolonner[kolonne].klik
        if item is not None and handling:
            hjoerne = self.tabel.visualItemRect(item).bottomLeft()
            self.celle_klik.emit(item.data(ID_ROLE), handling,
                                 self.tabel.viewport().mapToGlobal(hjoerne))

    ### ----- visning --------------------------------------------------------

    def _opdater_filtervalg(self):
        for filtervalg, felt in zip(self.filtre, self.filter_felter):
            valgt = felt.currentText()
            felt.blockSignals(True)
            felt.clear()
            felt.addItem(f"Alle – {filtervalg.navn.lower()}")
            felt.addItems(filtervalg.vaerdier())
            index = felt.findText(valgt)
            felt.setCurrentIndex(max(index, 0))
            felt.blockSignals(False)

    def vis(self, poster):
        """Fylder tabellen; bevarer markering og scrollposition."""
        self._poster = list(poster)
        self._opdater_filtervalg()
        tabel = self.tabel
        valgt = self.valgt_id()
        scroll_position = tabel.verticalScrollBar().value()

        tabel.setUpdatesEnabled(False)
        tabel.setSortingEnabled(False)
        try:
            tabel.setRowCount(len(self._poster))
            for row, post in enumerate(self._poster):
                for index, kolonne in enumerate(self.kolonner):
                    tabel.setItem(row, index, self._celle(post, kolonne))
        finally:
            tabel.setSortingEnabled(True)
            tabel.setUpdatesEnabled(True)

        if valgt is not None:
            for row in range(tabel.rowCount()):
                item = tabel.item(row, 0)
                if item is not None and item.data(ID_ROLE) == valgt:
                    tabel.selectRow(row)
                    break
        self.anvend_filter()
        tabel.verticalScrollBar().setValue(scroll_position)

    def ryd(self):
        """Tømmer tabellen uden at hente noget (fx ved log ud)."""
        self._poster = []
        self.tabel.setRowCount(0)
        self._vis_antal()

    @staticmethod
    def _celle(post, kolonne: Kolonne):
        tekst = str(kolonne.tekst(post) or "")
        # ▾: feltet ændres med en drop down-menu (kun hvor kolonnen har en klik-handling).
        item = SortItem(f"{tekst}  ▾" if kolonne.klik else tekst)
        item.setData(SORT_ROLE, kolonne.sortering(post) if kolonne.sortering else tekst.lower())
        item.setData(ID_ROLE, post.id)
        if kolonne.stil:
            item.setData(STIL_ROLE, kolonne.stil(post))
        tooltip = kolonne.tooltip(post) if kolonne.tooltip else ""
        if kolonne.klik:
            tooltip = f"{tooltip}\n\nKlik for at ændre".strip()
        if tooltip:
            item.setToolTip(tooltip)
        return item

    def anvend_filter(self):
        soegetekst = self.soegefelt.text().strip().lower()
        valgte = [
            (filtervalg, felt.currentText() if felt.currentIndex() > 0 else None)
            for filtervalg, felt in zip(self.filtre, self.filter_felter)
        ]
        poster = {post.id: post for post in self._poster}
        for row in range(self.tabel.rowCount()):
            post = poster.get(self.tabel.item(row, 0).data(ID_ROLE))
            skjul = any(vaerdi and filtervalg.vaerdi(post) != vaerdi for filtervalg, vaerdi in valgte)
            if not skjul and self.ekstra_filter is not None and post is not None:
                skjul = not self.ekstra_filter(post)
            if not skjul and soegetekst:
                tekster = " ".join(
                    f"{self.tabel.item(row, k).text()} {self.tabel.item(row, k).toolTip()}"
                    for k in range(self.tabel.columnCount())
                ).lower()
                if self.soegning and post is not None:
                    tekster += " " + str(self.soegning(post) or "").lower()
                skjul = soegetekst not in tekster
            self.tabel.setRowHidden(row, skjul)
        self._vis_antal()

    def _vis_antal(self) -> None:
        alle = self.tabel.rowCount()
        synlige = sum(not self.tabel.isRowHidden(r) for r in range(alle))
        ental, flertal = self.enhed
        navn = ental if alle == 1 else flertal
        self.antal_label.setText(f"{alle} {navn}" if synlige == alle
                                 else f"Viser {synlige} af {alle} {navn}")

    def vis_besked(self, tekst: str, sekunder: int = 20) -> None:
        self.besked.setText(tekst)
        self.besked.setVisible(True)
        self._besked_timer.start(sekunder * 1000)

    def vaelg(self, sag_id: str) -> bool:
        """Markerer sagen (og ruller til den). Filtre og søgning ryddes, hvis de skjuler den."""
        for row in range(self.tabel.rowCount()):
            item = self.tabel.item(row, 0)
            if item is not None and item.data(ID_ROLE) == sag_id:
                if self.tabel.isRowHidden(row):
                    self.soegefelt.clear()
                    for felt in self.filter_felter:
                        felt.setCurrentIndex(0)
                self.tabel.selectRow(row)
                self.tabel.scrollToItem(item)
                return True
        return False

    def valgt_id(self):
        rows = self.tabel.selectionModel().selectedRows()
        if not rows:
            return None
        item = self.tabel.item(rows[0].row(), 0)
        return item.data(ID_ROLE) if item is not None else None
