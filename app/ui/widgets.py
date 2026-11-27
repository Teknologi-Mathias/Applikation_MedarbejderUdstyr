"""Hjælpeklasser til tabellerne (sortering og statusprikker)."""
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidgetItem,
)

from app.ui.theme import FARVER

ID_ROLE = Qt.ItemDataRole.UserRole              # sagens id på hver celle i rækken
SORT_ROLE = Qt.ItemDataRole.UserRole + 1        # nøgle til korrekt sortering
STIL_ROLE = Qt.ItemDataRole.UserRole + 2        # {"bg", "tekst"} til PilleDelegate


class SortItem(QTableWidgetItem):

    def __lt__(self, other):
        a = self.data(SORT_ROLE)
        b = other.data(SORT_ROLE)
        if a is not None and b is not None:
            try:
                return a < b
            except TypeError:
                pass
        return super().__lt__(other)


class PilleDelegate(QStyledItemDelegate):
    """Tegner en farvet prik foran cellens tekst (Status og markeringer som "ikke set").

    Farven hentes fra cellens STIL_ROLE ({"farve", "tekst", …} – en tone fra temaet); uden
    stil tegnes cellen som alle andre. Navnet er bevaret fra de tidligere "piller".
    """

    PRIK = 8

    def paint(self, painter, option, index):
        stil = index.data(STIL_ROLE)
        if not stil:                            # ingen markering: almindelig celle
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        tekst = opt.text
        opt.text = ""
        widget = opt.widget
        stil_objekt = widget.style() if widget else QApplication.style()
        # Baggrund og markering, men uden tekst.
        stil_objekt.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipRect(opt.rect)
        x = opt.rect.left() + 12
        midte = opt.rect.center().y() + 0.5
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(stil.get("farve", stil["tekst"])))
        painter.drawEllipse(QRectF(x, midte - self.PRIK / 2, self.PRIK, self.PRIK))
        # Advarsler (rød tone) står også i farve; ellers almindelig tekstfarve.
        painter.setPen(QColor(stil["tekst"] if stil.get("fremhaev") else FARVER["text"]))
        tekst_rect = QRectF(x + self.PRIK + 8, opt.rect.top(),
                            opt.rect.right() - x - self.PRIK - 8, opt.rect.height())
        painter.drawText(tekst_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         painter.fontMetrics().elidedText(tekst, Qt.TextElideMode.ElideRight,
                                                          int(tekst_rect.width())))
        painter.restore()

    def sizeHint(self, option, index):
        hint = super().sizeHint(option, index)
        return QSize(hint.width() + self.PRIK + 8, hint.height())
