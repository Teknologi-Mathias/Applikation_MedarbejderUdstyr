"""Moduladgang: regler (domæne), brugeradministration og låsen i hovedvinduet."""
import os
import unittest
from pathlib import Path

from app import session
from app.domain import adgang
from tests.hjaelp import TjenesteTest

MIGRERING_020 = (Path(__file__).resolve().parents[1]
                 / "app/infrastructure/database/migrations/020_kalender.sql")   # gældende modulliste


class ReglerTest(unittest.TestCase):
    def test_standard_admin_og_valgte(self):
        bruger = {"rolle": "Bruger", "moduler": None}
        self.assertEqual(adgang.moduler_for(bruger), (), "Telefoner skal gives udtrykkeligt")
        self.assertFalse(adgang.har_adgang(bruger, adgang.TELEFONER))
        self.assertTrue(adgang.har_adgang(bruger, None), "indstillinger er altid åbne")
        self.assertEqual(adgang.moduler_for({"rolle": "Administrator", "moduler": []}),
                         tuple(adgang.MODULER))
        valgt = {"rolle": "Bruger", "moduler": ["telefoner", "kalender"]}
        self.assertEqual(adgang.moduler_for(valgt), (adgang.TELEFONER,), "ukendte ignoreres")
        self.assertIsNone(adgang.modul_for_side("indstillinger"))
        self.assertEqual(adgang.modul_for_side("telefoner_arkiv"), adgang.TELEFONER)

    def test_modulnavne_stemmer_med_databasen(self):
        sql = MIGRERING_020.read_text(encoding="utf-8")
        for modul in adgang.MODULER:
            self.assertIn(f"'{modul}'", sql)


class BrugerTest(TjenesteTest):
    def test_administrator_saetter_moduler_og_de_foelger_login(self):
        self.ny_bruger(moduler=["telefoner", "ukendt"])
        bruger = self.log_ind("HAFRA", "kode-12345")
        self.assertEqual(bruger["moduler"], ["telefoner"], "kendte moduler")
        self.assertTrue(session.har_adgang(adgang.TELEFONER))


class HovedvindueTest(TjenesteTest):
    def test_laast_modul_vises_med_haengelaas_og_laast_side(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        from app.ui.hovedvindue import LAAS, MainWindow
        self.ny_bruger(moduler=[])
        self.log_ind("HAFRA", "kode-12345")
        vindue = MainWindow(self.t)
        try:
            vindue.efter_log_paa()
            self.assertTrue(vindue.topbjaelke.knapper["telefoner"].text().endswith(LAAS))
            self.assertIs(vindue.stak.currentWidget(), vindue.indstillinger,
                          "uden Telefoner åbnes Indstillinger")
            vindue.vis_side("telefoner_arkiv")
            self.assertIs(vindue.stak.currentWidget(), vindue.laast_side)
        finally:
            vindue.timer.stop()
            vindue.notifikationer.tray.hide()
            vindue.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
