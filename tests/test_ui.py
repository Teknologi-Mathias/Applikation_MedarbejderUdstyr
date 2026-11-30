"""Røgtest af brugerfladen (offscreen): vinduet bygges, alle sider vises, tema skiftes,
roller skjuler administration, og en udløbet session logger ud kontrolleret."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QThreadPool  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from unittest import mock  # noqa: E402

from app import session  # noqa: E402
from app.repositories.fejl import SessionUdloebetFejl  # noqa: E402
from app.ui.hovedvindue import ALLE_SIDER, MainWindow  # noqa: E402
from app.ui.theme import FARVER, anvend_tema  # noqa: E402
from tests.hjaelp import TjenesteTest  # noqa: E402

_app = QApplication.instance() or QApplication([])


class UiTest(TjenesteTest):
    def setUp(self):
        super().setUp()
        self._gemt = (QMessageBox.question, QMessageBox.warning, QMessageBox.information,
                      QMessageBox.critical)
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
        QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
        QMessageBox.information = staticmethod(lambda *a, **k: None)
        QMessageBox.critical = staticmethod(lambda *a, **k: self.fail(f"Fejlboks: {a[2]}"))
        self.t.mdm.opret({"navn": "ISM589"})
        self.vindue = MainWindow(self.t)
        self.vindue.efter_log_paa()

    def tearDown(self):
        (QMessageBox.question, QMessageBox.warning, QMessageBox.information,
         QMessageBox.critical) = self._gemt
        self.vindue.timer.stop()
        self.vindue.notifikationer.tray.hide()
        self.vindue.deleteLater()
        # Slet vinduet nu – ellers styler hvert temaskift alle tidligere testvinduer.
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        _app.processEvents()
        anvend_tema(_app, "lilla")
        super().tearDown()

    def test_alle_sider_kan_vises_og_telefoner_er_startsiden(self):
        self.assertIs(self.vindue.stak.currentWidget(), self.vindue.telefoner)
        self.assertEqual(self.vindue.telefoner.tabel.rowCount(), 1)
        for noegle in ALLE_SIDER:
            self.vindue.vis_side(noegle)
            _app.processEvents()
        top = self.vindue.topbjaelke
        top.knapper["telefoner_arkiv"].click()                 # faner i topbjælken
        self.assertIs(self.vindue.stak.currentWidget(), self.vindue.telefoner_arkiv)
        top.indstillinger_knap.click()                         # tandhjulet
        self.assertIs(self.vindue.stak.currentWidget(), self.vindue.indstillinger)
        self.assertTrue(top.indstillinger_knap.isChecked())

    def test_antal_og_markering_filtrerer_listen(self):
        side = self.vindue.telefoner
        self.vindue.vis_side("telefoner")
        ikke_set = side.markeringer["ikke_set"]
        self.assertTrue(ikke_set.isHidden(), "vises kun, når noget kræver opmærksomhed")
        self.t.mdm.opret({"navn": "ISM590"})
        enhed = self.t.mdm.hent_alle()[0]
        self.t.mdm.repo.opdater([{"id": enhed.id, "status": "Klargjort"}])   # aldrig set
        self.vindue.vis_side("telefoner")
        self.assertEqual(side.antal_label.text(), "2 telefoner")
        self.assertFalse(ikke_set.isHidden())
        ikke_set.click()
        self.assertEqual(side.antal_label.text(), "Viser 1 af 2 telefoner")
        ikke_set.click()                                       # klik igen: alle
        self.assertEqual(side.antal_label.text(), "2 telefoner")

    def test_panel_viser_den_valgte_telefon(self):
        side = self.vindue.telefoner
        panel = side.panel
        self.assertIsNone(panel.enhed)
        self.assertFalse(panel.tom.isHidden(), "uden valg: hjælpeteksten")
        side.tabel.selectRow(0)
        self.assertEqual(panel.enhed.navn, "ISM589")
        self.assertEqual(panel.titel.text(), "ISM589")
        synlige = {h.tekst for knap, h in panel._handlinger if not knap.isHidden()}
        self.assertIn("Klargør (QR-kode)…", synlige, "afventer: klargør er hovedhandlingen")
        self.assertNotIn("Find telefon…", synlige, "kun klargjorte kan kaldes")
        side.ryd()
        self.assertIsNone(panel.enhed)

    def test_temaskift(self):
        lilla = FARVER["bg"]
        self.vindue.skift_tema("lys")
        self.assertNotEqual(FARVER["bg"], lilla)
        self.vindue.skift_tema("lilla")
        self.assertEqual(FARVER["bg"], lilla)

    def test_bruger_rolle_skjuler_admin_funktioner(self):
        self.ny_bruger("LISE")
        self.log_ind("LISE", "kode-12345")
        self.vindue.anvend_rolle()
        ind = self.vindue.indstillinger
        synlige = {navn for i, (_, navn, _, _) in enumerate(ind._paneler)
                   if ind.faner.isTabVisible(i)}
        self.assertEqual(synlige, {"Generelt"}, "Brugere og Opdateringer er kun for admin")

    def test_udloebet_session_logger_ud_kontrolleret(self):
        class AnnulleretLogin:
            def __init__(self, *_a, **_k):
                self.bruger = None

            def exec(self):
                return False

        with mock.patch.object(self.t.auth, "kontroller_session",
                               side_effect=SessionUdloebetFejl("Din session er udløbet.")), \
                mock.patch("app.ui.hovedvindue.LoginDialog", AnnulleretLogin), \
                mock.patch.object(self.vindue, "afslut") as afslut:
            self.vindue._tjekket = None          # skjult vindue: tjekkes, når der er gået 5 min
            self.vindue._minut_tik()             # sessionstjekket kører i baggrunden
            QThreadPool.globalInstance().waitForDone()
            _app.processEvents()                 # resultatet leveres på UI-tråden
            _app.processEvents()                 # log ud sker, når handlingen er færdig
        self.assertIsNone(session.bruger())
        self.assertFalse(self.vindue.timer.isActive())
        self.assertEqual(self.vindue.telefoner.tabel.rowCount(), 0, "data er fjernet")
        afslut.assert_called_once()

    def test_baggrundsopgave_leverer_resultat_og_fejl_paa_ui_traaden(self):
        from app.ui.baggrund import koer_i_baggrund
        resultater, fejl = [], []
        koer_i_baggrund(lambda x: x * 2, 21, naar_faerdig=resultater.append)
        koer_i_baggrund(lambda: 1 / 0, ved_fejl=fejl.append)
        QThreadPool.globalInstance().waitForDone()
        _app.processEvents()
        self.assertEqual(resultater, [42])
        self.assertIsInstance(fejl[0], ZeroDivisionError)


if __name__ == "__main__":
    unittest.main()
