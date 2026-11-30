"""Dialoger til Telefoner (MDM): oplysninger om en telefon, klargøring med QR-kode, Find telefon,
Lås skærmlåsen op og visning af en kode (KodeDialog).

Regler ligger i MdmService – dialogerne viser og indsamler. Klargøringsdialogen
starter den midlertidige server (app/infrastructure/mdm/lokal_server.py), mens
den er åben, og stopper den igen, når den lukkes.
"""
import secrets
from pathlib import Path

from PySide6.QtCore import QObject, QRegularExpression, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QGuiApplication,
    QImage,
    QPainter,
    QPixmap,
    QRegularExpressionValidator,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAVN
from app.domain import mdm_enhed as md
from app.infrastructure.mdm.lokal_server import KlargoeringsServer, netvaerk
from app.infrastructure.mdm.qr import qr_matrix
from app.repositories.fejl import DataFejl, ValideringsFejl
from app.ui.baggrund import koer_i_baggrund
from app.ui.fejl import FEJL, udfoer
from app.ui.hjaelpere import lav_info, lav_knap, med_info, vis_dato

QR_STOERRELSE = 460
WIFI_TYPER = ("WPA", "WEP", "NONE")
FIND_INTERVAL_MS = 30_000          # Find telefon: hent den ene telefon igen, mens vinduet er åbent


def vis_tid(tekst: str) -> str:
    """"2026-11-04T14:32:10" -> "04-11-2026 14:32"."""
    return f"{vis_dato(tekst[:10])} {tekst[11:16]}".strip() if tekst else ""


def qr_pixmap(tekst: str, stoerrelse: int = QR_STOERRELSE, dpr: float = 1.0) -> QPixmap:
    """Tegner QR-koden sort på hvidt (skarpe kanter, uanset tema).

    dpr: skærmens skalering (fx 1.5 ved 150 %). Billedet tegnes i skærmens egne pixels,
    så hvert modul får et helt antal pixels – ellers strækkes og sløres koden på bærbare
    med skalering, og telefonens QR-læser kan ikke læse den."""
    matrix = qr_matrix(tekst)
    n = len(matrix)
    billede = QImage(n, n, QImage.Format.Format_RGB32)
    billede.fill(QColor("white"))
    maler = QPainter(billede)
    for y, raekke in enumerate(matrix):
        for x, sort in enumerate(raekke):
            if sort:
                maler.fillRect(x, y, 1, 1, QColor("black"))
    maler.end()
    pixels = int(stoerrelse * dpr)
    side = max(n, pixels - pixels % n)
    pixmap = QPixmap.fromImage(billede.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.FastTransformation))
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


class TelefonDialog(QDialog):
    """Ny telefon (enhed=None) eller ret oplysninger. Efter exec(): self.resultat."""

    def __init__(self, parent, service, enhed=None):
        super().__init__(parent)
        self.service = service
        self.enhed = enhed
        self.resultat = None
        self.setWindowTitle("Ny telefon" if enhed is None else f"Telefon – {enhed.navn}")
        self.setMinimumWidth(480)

        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        self.felter = {"navn": QLineEdit(), "telefonnummer": QLineEdit(), "note": QPlainTextEdit()}
        navn = self.felter["navn"]
        navn.setMaxLength(md.MAKS_NAVN)
        navn.setPlaceholderText("Fx ISM589 – som i ERP")
        navn.setValidator(QRegularExpressionValidator(QRegularExpression("[A-Za-z0-9-]*"), navn))
        navn.textEdited.connect(lambda t: navn.setText(t.upper()) if t != t.upper() else None)
        self.felter["telefonnummer"].setPlaceholderText("Fx +45 12 34 56 78")
        self.felter["note"].setFixedHeight(80)
        self.felter["note"].setTabChangesFocus(True)
        for noegle, etiket in (("navn", "Enhedsnavn (ERP) *"), ("telefonnummer", "Telefonnummer"),
                               ("note", "Note")):
            form.addRow(med_info(etiket, "Telefonens navn i ERP, fx ISM589. Vises på låseskærmen "
                                 "og bruges til Find telefon og oplåsning. Tildeling til en "
                                 "medarbejder sker i ERP, ikke her.")
                        if noegle == "navn" else etiket, self.felter[noegle])
            if enhed is not None:
                felt = self.felter[noegle]
                (felt.setPlainText if noegle == "note" else felt.setText)(getattr(enhed, noegle))

        self.fejl_label = QLabel("")
        self.fejl_label.setObjectName("feltFejl")
        self.fejl_label.setWordWrap(True)
        knapper = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        gem = knapper.button(QDialogButtonBox.StandardButton.Save)
        gem.setText("Opret og klargør" if enhed is None else "Gem")
        gem.setProperty("variant", "primary")
        knapper.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuller")
        knapper.accepted.connect(self.accept)
        knapper.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)
        layout.addLayout(form)
        layout.addWidget(self.fejl_label)
        layout.addWidget(knapper)
        navn.setFocus()

    def data(self) -> dict:
        return {k: (f.toPlainText() if isinstance(f, QPlainTextEdit) else f.text())
                for k, f in self.felter.items()}

    def accept(self):
        def kald():
            try:
                if self.enhed is None:
                    return self.service.opret(self.data())
                return self.service.opdater_info(self.enhed, self.data())
            except ValideringsFejl as fejl:
                self.fejl_label.setText(str(fejl))
                return FEJL
        resultat = udfoer(self, kald)
        if resultat is not FEJL:
            self.resultat = resultat
            super().accept()


class _Bro(QObject):
    """Flytter telefonens rapport fra serverens tråd til brugerfladens tråd."""
    rapport = Signal(dict)
    hentet = Signal(str)


class KlargoeringDialog(QDialog):
    """Indstillinger → QR-kode → telefonen melder tilbage. Efter exec(): self.klargjort."""

    def __init__(self, parent, service, enhed):
        super().__init__(parent)
        self.service = service
        self.enhed = enhed
        self.klargoering = None
        self.server = None
        self.klargjort = False
        self._bro = _Bro()
        self._bro.rapport.connect(self._modtag_rapport)
        self._bro.hentet.connect(self._telefon_hentede)
        self.setWindowTitle(f"Klargør telefon – {enhed.navn}")

        husk = service.huskede_indstillinger()
        self.ssid = QLineEdit(husk["wifi_ssid"])
        self.ssid.setPlaceholderText("Samme net som denne pc")
        self.kode = QLineEdit(husk["wifi_kode"])
        self.kode.setEchoMode(QLineEdit.EchoMode.Password)
        vis_kode = QCheckBox("Vis")
        vis_kode.toggled.connect(lambda vis: self.kode.setEchoMode(
            QLineEdit.EchoMode.Normal if vis else QLineEdit.EchoMode.Password))
        kode_raekke = QHBoxLayout()
        kode_raekke.addWidget(self.kode, 1)
        kode_raekke.addWidget(vis_kode)
        self.sikkerhed = QComboBox()
        self.sikkerhed.addItems(WIFI_TYPER)
        self.sikkerhed.setCurrentText(husk["wifi_type"] or "WPA")
        # FL-UPDATE: APK-fil på pc'en ELLER link – hver sit felt, valgt med radioknapper.
        self.fl_som_fil = QRadioButton("APK-fil på pc'en")
        self.fl_som_link = QRadioButton("Link")
        (self.fl_som_link if husk["fl_kilde"] == "link" else self.fl_som_fil).setChecked(True)
        kilde_raekke = QHBoxLayout()
        kilde_raekke.addWidget(self.fl_som_fil)
        kilde_raekke.addWidget(self.fl_som_link)
        kilde_raekke.addStretch()
        self.fl_fil = QLineEdit(husk["fl_fil"])
        self.fl_fil.setPlaceholderText("C:\\…\\FL-UPDATE.apk")
        self.vaelg_apk = QPushButton("Vælg…")
        self.vaelg_apk.clicked.connect(lambda: self._vaelg(self.fl_fil, "Vælg FL-UPDATE.apk",
                                                           "Android-app (*.apk)"))
        self.fl_link = QLineEdit(husk["fl_link"])
        self.fl_link.setPlaceholderText("https://mx.fl-it.net/…/FL-UPDATE.apk")
        fl_raekke = QHBoxLayout()
        fl_raekke.addWidget(self.fl_fil, 1)
        fl_raekke.addWidget(self.vaelg_apk)
        fl_raekke.addWidget(self.fl_link, 1)
        self.fl_som_fil.toggled.connect(self._vis_fl_kilde)
        self._vis_fl_kilde()
        self.baggrund = QLineEdit(husk["baggrund"])
        self.baggrund.setPlaceholderText("Valgfrit – JPG/PNG på denne pc")
        vaelg = QPushButton("Vælg…")
        vaelg.clicked.connect(lambda: self._vaelg(self.baggrund, "Vælg baggrundsbillede",
                                                  "Billeder (*.jpg *.jpeg *.png)"))
        baggrund_raekke = QHBoxLayout()
        baggrund_raekke.addWidget(self.baggrund, 1)
        baggrund_raekke.addWidget(vaelg)
        self.mail = QCheckBox("Firma-mail (IMAP) i Gmail-appen")
        self.mail.setToolTip("Gmail-appen bliver synlig, og medarbejderen kan tilføje sin "
                             "firma-mail (IMAP). Google-konti kan stadig ikke tilføjes. Kan "
                             "også slås til senere: Handling → Slå firma-mail til.")
        self.ekstra_apps = QLineEdit(husk["ekstra_apps"])
        self.ekstra_apps.setPlaceholderText("Valgfrit – pakkenavne, kommasepareret")
        self.ekstra_apps.setToolTip("Apps, der skal kunne ses ud over Telefon, SMS, Kontakter, "
                                    "Kamera, Galleri, Ur, Lommeregner og Indstillinger "
                                    "(fx com.android.chrome).")
        # Ekstra APK'er: én række pr. fil (+ tilføjer, Fjern fjerner).
        self._ekstra_apk: list[QLineEdit] = []
        self.ekstra_apk_raekker = QVBoxLayout()
        self.ekstra_apk_raekker.setContentsMargins(0, 0, 0, 0)
        tilfoej_apk = QPushButton("+ Tilføj APK…")
        tilfoej_apk.clicked.connect(self._vaelg_ekstra_apk)
        ekstra_apk = QVBoxLayout()
        ekstra_apk.setContentsMargins(0, 0, 0, 0)
        ekstra_apk.addLayout(self.ekstra_apk_raekker)
        ekstra_apk.addWidget(tilfoej_apk, 0, Qt.AlignmentFlag.AlignLeft)
        for fil in husk["ekstra_apk"].splitlines():
            self._tilfoej_ekstra_apk(fil)
        self.kontakt = QLineEdit(husk["kontakt"])
        self.kontakt.setMaxLength(120)
        self.kontakt.setToolTip("Vises på telefonens låseskærm og når brugeren rammer en spærret "
                                "funktion.")

        self.netkort = QComboBox()
        for navn, ip in netvaerk():
            self.netkort.addItem(f"{navn} – {ip}", ip)
        self.netkort.setToolTip("Det netværk på pc'en, telefonen henter fra. Telefonen er på "
                                "Wi-Fi – vælg pc'ens Wi-Fi, også når pc'en har netværksstik.")

        form = QFormLayout()
        form.addRow("Pc'ens netværk", self.netkort)
        form.addRow(med_info("Wi-Fi (SSID)", "Netværket, telefonen kobler på under "
                             "klargøringen. Det skal være samme net som pc'en. Telefonen husker "
                             "det bagefter."), self.ssid)
        form.addRow("Wi-Fi-kode", kode_raekke)
        form.addRow("Sikkerhed", self.sikkerhed)
        form.addRow(med_info("FL-UPDATE *", "Frode Laursens installationsapp. Telefonen henter den "
                             "fra pc'en og installerer den. Bagefter henter FL-UPDATE selv "
                             "FL-TMS. Filen ændres ikke."), kilde_raekke)
        form.addRow("", fl_raekke)
        form.addRow("Baggrundsbillede", baggrund_raekke)
        form.addRow(med_info("Installér apps", "Andre APK-filer på pc'en, som telefonen henter og "
                             "installerer under klargøringen, ligesom FL-UPDATE. De kan ikke "
                             "afinstalleres bagefter. Filerne ændres ikke."), ekstra_apk)
        form.addRow(med_info("Ekstra apps", "Pakkenavne på apps, der ellers bliver skjult, adskilt "
                             "med komma, fx com.google.android.apps.photos. Kun apps, der "
                             "allerede findes på telefonen."), self.ekstra_apps)
        form.addRow(med_info("Kontakt (låseskærm)", "Vises på låseskærmen og når brugeren rammer "
                             "en spærret funktion. Skriv hvem der hjælper, og et nummer."),
                    self.kontakt)
        form.addRow("", med_info(self.mail, "Gmail-appen bliver synlig, så en IMAP-konto kan "
                                 "tilføjes. Google-konti er stadig spærret. Kan slås til og fra "
                                 "senere uden nulstilling (Handling → Slå firma-mail til)."))

        self.vis_knap = lav_knap("Vis QR-kode", "primary")
        self.vis_knap.clicked.connect(self._vis_qr)
        self.fejl_label = QLabel("")
        self.fejl_label.setObjectName("feltFejl")
        self.fejl_label.setWordWrap(True)

        self.qr = QLabel("QR-koden vises her.")
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setFixedSize(QR_STOERRELSE + 20, QR_STOERRELSE + 20)
        self.qr.setStyleSheet("background: white; color: #666;")
        self.stor_knap = lav_knap("Vis QR-koden i fuld skærm")
        self.stor_knap.setToolTip("Hjælper, når telefonen ikke kan læse koden – fx på en bærbar.")
        self.stor_knap.clicked.connect(self._vis_stor_qr)
        self.stor_knap.hide()
        self._qr_tekst = ""
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setFixedWidth(QR_STOERRELSE + 20)

        trin = QLabel(
            "<ol style='margin-left:-20px'>"
            "<li>Fabriksnulstil telefonen og tænd den.</li>"
            "<li>Tryk <b>6 gange</b> på velkomstskærmen – QR-læseren åbner.</li>"
            "<li>Scan QR-koden. Telefonen kobler på Wi-Fi og henter IN-BASE Klargøring "
            "fra denne pc.</li>"
            "<li>Vent. Telefonen låser sig, skjuler unødvendige apps, sætter baggrund og "
            "installerer FL-UPDATE. Status vises her, når den er færdig.</li>"
            "<li>Åbn FL-UPDATE og tillad den at <i>installere apps</i> – så henter den FL-TMS.</li>"
            "</ol>")
        trin.setWordWrap(True)
        trin.setTextFormat(Qt.TextFormat.RichText)
        note = QLabel("Pc og telefon skal være på samme Wi-Fi, og vinduet skal være åbent, til "
                      "telefonen er færdig. Har pc'en både netværksstik og Wi-Fi, så vælg Wi-Fi "
                      "under Pc'ens netværk. Spørger Windows Firewall, så tillad adgang – også på "
                      "offentlige netværk, hvis firmaets Wi-Fi står som offentligt. Gæste-Wi-Fi "
                      "tillader ofte ikke, at telefon og pc taler sammen.")
        note.setObjectName("hjaelpTekst")
        note.setWordWrap(True)

        venstre = QVBoxLayout()
        venstre.addWidget(self.qr)
        venstre.addWidget(self.stor_knap)
        venstre.addWidget(self.status)
        venstre.addStretch()
        hoejre = QVBoxLayout()
        hoejre.addLayout(form)
        hoejre.addWidget(self.vis_knap, 0, Qt.AlignmentFlag.AlignRight)
        hoejre.addWidget(self.fejl_label)
        hoejre.addWidget(trin)
        hoejre.addWidget(note)
        hoejre.addStretch()
        indhold = QHBoxLayout()
        indhold.setSpacing(24)
        indhold.addLayout(venstre)
        indhold.addLayout(hoejre, 1)

        knapper = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        knapper.button(QDialogButtonBox.StandardButton.Close).setText("Luk")
        knapper.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.addLayout(indhold)
        layout.addWidget(knapper)
        self.setMinimumWidth(900)

        mangler = service.klargoering_mangler()
        if mangler:
            self.fejl_label.setText(mangler)
            self.vis_knap.setEnabled(False)

    def _vis_fl_kilde(self):
        fil = self.fl_som_fil.isChecked()
        for widget in (self.fl_fil, self.vaelg_apk):
            widget.setVisible(fil)
        self.fl_link.setVisible(not fil)

    def _vaelg(self, felt: QLineEdit, titel: str, filter_: str):
        fil, _ = QFileDialog.getOpenFileName(self, titel, felt.text(), filter_)
        if fil:
            felt.setText(fil)

    def _vaelg_ekstra_apk(self):
        filer, _ = QFileDialog.getOpenFileNames(self, "Vælg apps til telefonen", "",
                                                "Android-app (*.apk)")
        valgte = {f.text() for f in self._ekstra_apk}
        for fil in filer:
            if fil not in valgte:
                self._tilfoej_ekstra_apk(fil)

    def _tilfoej_ekstra_apk(self, fil: str):
        if not fil.strip():
            return
        felt = QLineEdit(fil)
        felt.setReadOnly(True)
        fjern = QPushButton("Fjern")
        raekke = QWidget()
        lag = QHBoxLayout(raekke)
        lag.setContentsMargins(0, 0, 0, 0)
        lag.addWidget(felt, 1)
        lag.addWidget(fjern)

        def fjern_raekke():
            self._ekstra_apk.remove(felt)
            raekke.deleteLater()

        fjern.clicked.connect(fjern_raekke)
        self._ekstra_apk.append(felt)
        self.ekstra_apk_raekker.addWidget(raekke)

    def indstillinger(self) -> dict:
        return {"wifi_ssid": self.ssid.text(), "wifi_kode": self.kode.text(),
                "wifi_type": self.sikkerhed.currentText(),
                "fl_kilde": "fil" if self.fl_som_fil.isChecked() else "link",
                "fl_fil": self.fl_fil.text(), "fl_link": self.fl_link.text(),
                "baggrund": self.baggrund.text(), "ekstra_apps": self.ekstra_apps.text(),
                "ekstra_apk": "\n".join(f.text() for f in self._ekstra_apk),
                "kontakt": self.kontakt.text(), "mail": self.mail.isChecked()}

    def _vis_qr(self):
        self.fejl_label.setText("")
        try:
            self.klargoering = self.service.ny_klargoering(self.enhed, self.indstillinger())
        except ValideringsFejl as fejl:
            self.fejl_label.setText(str(fejl))
            return
        try:
            self._stop_server()
            k = self.klargoering
            self.server = KlargoeringsServer(k.apk, k.token, self._bro.rapport.emit,
                                             baggrund=Path(k.baggrund) if k.baggrund else None,
                                             fl_update=k.fl_update_fil, ekstra_apk=k.ekstra_apk,
                                             vaert=self.netkort.currentData(),
                                             paa_hentning=self._bro.hentet.emit)
            url = self.server.start()
            self._qr_tekst = k.qr_tekst(url)
            self.qr.setPixmap(qr_pixmap(self._qr_tekst, dpr=self.devicePixelRatioF()))
            self.stor_knap.show()
        except OSError as fejl:
            self.fejl_label.setText(f"Klargøringsserveren kunne ikke starte ({fejl}). Er port 8765 "
                                    f"optaget af et andet {APP_NAVN}-vindue?")
            return
        except DataFejl as fejl:
            self.fejl_label.setText(str(fejl))
            return
        if k.advarsler:
            self.fejl_label.setText("QR-koden virker, men:\n• " + "\n• ".join(k.advarsler))
        self.vis_knap.setText("Lav ny QR-kode")
        self.status.setText(f"Venter på telefonen … (pc: {url})\n\nNulstillingskode: "
                            f"{k.nulstillingskode}  (gemt i {APP_NAVN})")

    def _vis_stor_qr(self):
        """QR-koden over hele skærmen – klik eller Esc lukker. Serveren kører videre."""
        vindue = QDialog(self)
        vindue.setStyleSheet("background: white;")
        skaerm = self.screen().geometry()
        billede = QLabel()
        billede.setAlignment(Qt.AlignmentFlag.AlignCenter)
        billede.setPixmap(qr_pixmap(self._qr_tekst, min(skaerm.width(), skaerm.height()) - 40,
                                    self.devicePixelRatioF()))
        billede.mousePressEvent = lambda _e: vindue.accept()
        layout = QVBoxLayout(vindue)
        layout.addWidget(billede)
        vindue.showFullScreen()
        vindue.exec()

    def _telefon_hentede(self, sti: str):
        """Viser, at telefonen har nået pc'en – sker det aldrig, er det net/firewall."""
        tekst = {"/inbase-klargoering.apk": "Telefonen har hentet styrings-appen …",
                 "/baggrund": "Telefonen har hentet baggrundsbilledet …",
                 "/fl-update.apk": "Telefonen har hentet FL-UPDATE …"}.get(sti)
        if sti.startswith("/ekstra-"):
            tekst = f"Telefonen har hentet ekstra app {sti[8:].removesuffix('.apk')} …"
        if tekst and not self.klargjort:
            self.status.setText(self.status.text() + "\n✔ " + tekst)

    def _modtag_rapport(self, rapport: dict):
        resultat = udfoer(self, self.service.registrer_klargjort, self.klargoering, rapport)
        if resultat is FEJL:
            return
        self.klargjort = True
        fejl = rapport.get("fejl") or []
        tekst = (f"✔ {resultat.navn} er klargjort: {resultat.visningsmodel}, "
                 f"serienr. {resultat.serienummer or '–'}, IMEI {resultat.imei or '–'}.")
        if rapport.get("fl_update"):
            tekst += f"\nFL-UPDATE installeret ({rapport['fl_update']})."
        else:
            tekst += "\n\n⚠ FL-UPDATE blev IKKE installeret – se fejlen nedenfor og klargør igen."
        if self.klargoering.ekstra_apk:
            installeret = rapport.get("ekstra_apk")
            if installeret is None:
                tekst += ("\n\n⚠ Ekstra apps blev ikke installeret – styrings-appen er for gammel "
                          "(kræver IN-BASE Klargøring 8.1).")
            else:
                tekst += (f"\nEkstra apps installeret: {len(installeret)} af "
                          f"{len(self.klargoering.ekstra_apk)}"
                          + (f" ({', '.join(map(str, installeret))})." if installeret else "."))
        if fejl:
            tekst += "\n\nTelefonen meldte fejl:\n• " + "\n• ".join(str(f) for f in fejl)
        self.status.setText(tekst)

    def _stop_server(self):
        if self.server is not None:
            self.server.stop()
            self.server = None

    def done(self, resultat):
        self._stop_server()
        super().done(resultat)


class OpdateringDialog(QDialog):
    """Opdater telefoner.

    Automatisk (styrings-app 8.0+): "Udgiv til alle telefoner" lægger appen i Supabase
    (migrering 026), og telefonerne henter og installerer den selv ved deres næste tjek – uden
    kode og uden pc i nærheden. "Udgiv til udvalgte telefoner…" (pilot, migrering 030) giver først
    kun de valgte telefoner den nye version, så den kan afprøves, før den går ud til alle.

    Manuelt (ældre telefoner, én gang): serverer styrings-appen fra denne pc, så klargjorte
    telefoner (v4+) kan hente den nye version fra administrator-menuen på samme Wi-Fi. Serveren
    kører, mens vinduet er åbent."""

    def __init__(self, parent, service, apk: Path, enheder=()):
        super().__init__(parent)
        self.setWindowTitle("Opdater telefoner")
        self.setMinimumWidth(600)
        self.service = service
        self.enheder = list(enheder)
        self._antal = 0
        self._bro = _Bro()
        self._bro.hentet.connect(self._telefon_hentede)

        auto_titel = QLabel("<b>Automatisk</b> – telefoner med styrings-app 8.0 eller nyere")
        self.auto_status = QLabel("")
        self.auto_status.setWordWrap(True)
        self.udgiv = lav_knap("Udgiv til alle telefoner", "primary")
        self.udgiv.clicked.connect(self._udgiv)
        udgiv_raekke = QHBoxLayout()
        udgiv_raekke.addWidget(self.udgiv)
        udgiv_raekke.addWidget(lav_info(
            "Appen lægges i Supabase. Hver telefon ser den ved sit næste tjek (oplåsning, lader "
            "eller senest inden for 15 minutter – en time for styrings-app 8.3 og ældre), "
            "henter den (ca. 2 MB, også over mobildata) og "
            "installerer den selv – uden kode. Android installerer kun en app, der er signeret "
            "med jeres nøgle. Kolonnen App på Telefoner viser, hvilke der er opdateret."))
        udgiv_raekke.addStretch()

        self._udgivet: dict = {}
        self._pilot: dict = {}
        self.pilot_status = QLabel("")
        self.pilot_status.setWordWrap(True)
        self.pilot_knap = lav_knap("Udgiv til udvalgte telefoner…")
        self.pilot_knap.clicked.connect(self._udgiv_pilot)
        self.stop_pilot_knap = lav_knap("Stop pilot")
        self.stop_pilot_knap.clicked.connect(self._stop_pilot)
        pilot_raekke = QHBoxLayout()
        pilot_raekke.addWidget(self.pilot_knap)
        pilot_raekke.addWidget(self.stop_pilot_knap)
        pilot_raekke.addWidget(lav_info(
            "Pilot: kun de valgte telefoner får den nye version – på samme måde som ved Udgiv til "
            "alle. De andre telefoner mærker intet. Når versionen virker, udgives den til alle, og "
            "piloten stopper af sig selv. Stop pilot fjerner den med det samme (telefoner, der "
            "allerede har installeret den, beholder den)."))
        pilot_raekke.addStretch()

        # Ingen telefon melder tilbage her – engangskoden bruges ikke, men skal være hemmelig.
        self.server = KlargoeringsServer(apk, secrets.token_urlsafe(12), lambda _r: None,
                                         paa_hentning=self._bro.hentet.emit)
        adresse = QLabel("")
        adresse.setStyleSheet("font-size: 22px; font-weight: bold;")
        adresse.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status = QLabel("Venter på telefoner …")
        self.status.setWordWrap(True)
        try:
            self.server.start()
            # Alle pc'ens adresser – telefonen bruger den på samme Wi-Fi (den øverste er Wi-Fi).
            net = netvaerk()
            adresse.setText("\n".join(f"{ip}:{self.server.port}" for _navn, ip in net))
            adresse.setToolTip("\n".join(f"{navn}: {ip}" for navn, ip in net))
        except OSError as fejl:
            self.server = None
            self.status.setText(f"Serveren kunne ikke starte ({fejl}). Er port 8765 optaget af "
                                f"et andet {APP_NAVN}-vindue?")
        manuel_titel = QLabel("<b>Manuelt</b> – ældre telefoner (én gang, derefter automatisk)")
        trin = QLabel(
            "<ol style='margin-left:-20px'>"
            "<li>Telefonen skal være på samme Wi-Fi som denne pc.</li>"
            "<li>Åbn <b>IN-BASE indstillinger</b> på telefonen (eller tast *#*#46227#*#*).</li>"
            "<li>Indtast telefonens <b>nulstillingskode</b> – eller <b>masterkoden</b>, der virker "
            "på alle telefoner – og pc'ens adresse herunder.</li>"
            "<li>Vælg <b>Opdater appen fra IN-BASE</b>. Telefonen henter og installerer den nye "
            "version og lægger reglerne på igen.</li>"
            "</ol>")
        trin.setWordWrap(True)
        trin.setTextFormat(Qt.TextFormat.RichText)
        note = QLabel("Virker kun på telefoner klargjort med IN-BASE Klargøring 4.0 eller nyere. "
                      "Ældre telefoner skal fabriksnulstilles og klargøres igen. Masterkoden står "
                      "i android/masterkode.txt hos den, der bygger styrings-appen.")
        note.setObjectName("hjaelpTekst")
        note.setWordWrap(True)
        knapper = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        knapper.button(QDialogButtonBox.StandardButton.Close).setText("Luk")
        knapper.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.addWidget(auto_titel)
        layout.addWidget(self.auto_status)
        layout.addLayout(udgiv_raekke)
        layout.addSpacing(6)
        layout.addWidget(self.pilot_status)
        layout.addLayout(pilot_raekke)
        layout.addSpacing(16)
        layout.addWidget(manuel_titel)
        layout.addWidget(trin)
        layout.addWidget(QLabel("Pc'ens adresse (brug den første – pc'ens Wi-Fi):"))
        layout.addWidget(adresse)
        layout.addWidget(self.status)
        layout.addWidget(note)
        layout.addWidget(knapper)
        try:
            self._vis_auto(self.service.app_udgivet())
        except (DataFejl, ValideringsFejl) as fejl:      # fx migrering 026 ikke kørt
            self.auto_status.setText(f"Automatisk opdatering er ikke tilgængelig: {fejl}")
            self.udgiv.setEnabled(False)
        try:
            self._pilot = self.service.pilot_info()
            self._vis_pilot()
        except (DataFejl, ValideringsFejl) as fejl:      # fx migrering 030 ikke kørt
            self.pilot_status.setText(f"Pilot er ikke tilgængelig: {fejl}")
            self.pilot_knap.setEnabled(False)
            self.stop_pilot_knap.hide()

    @staticmethod
    def _har(version: str, enheder) -> int:
        return sum(1 for e in enheder if e.app_version == version)

    def _vis_auto(self, udgivet: dict) -> None:
        self._udgivet = udgivet
        pc = self.service.app_paa_pc()
        linjer = [f"På denne pc: {pc['version']}." if pc else
                  "Versionen af styrings-appen på denne pc kendes ikke – byg den igen."]
        if udgivet:
            opdateret = self._har(udgivet["version"], self.enheder)
            linjer.append(f"Udgivet til telefonerne: {udgivet['version']} "
                          f"({vis_tid(udgivet['udgivet'])}, {udgivet['udgivet_af']}). "
                          f"{opdateret} af {len(self.enheder)} telefoner har den.")
        else:
            linjer.append("Ingen version er udgivet endnu.")
        self.auto_status.setText(" ".join(linjer))
        nyere = bool(pc) and pc["version_kode"] > udgivet.get("version_kode", 0)
        self.udgiv.setEnabled(nyere)
        self.udgiv.setText(f"Udgiv {pc['version']} til alle telefoner" if nyere
                           else "Den nyeste version er udgivet")

    def _udgiv(self) -> None:
        pc = self.service.app_paa_pc()
        if QMessageBox.question(
                self, "Udgiv til alle telefoner",
                f"Udgive styrings-app {pc.get('version', '')} til alle telefoner?\n\n"
                "Telefonerne installerer den selv ved deres næste tjek. Afprøv den først på en "
                "testtelefon (Udgiv til udvalgte telefoner).") != QMessageBox.StandardButton.Yes:
            return
        udgivet = udfoer(self, self.service.udgiv_app)
        if udgivet is not FEJL:
            self._vis_auto(udgivet)
            if self._pilot.get("version_kode", 0) <= udgivet.get("version_kode", 0):
                self._pilot = {}                         # databasen har fjernet piloten
            self._vis_pilot()

    def _vis_pilot(self) -> None:
        pc = self.service.app_paa_pc()
        pilot = self._pilot
        if pilot:
            valgte = [e for e in self.enheder if e.id in pilot["enheder"]]
            navne = ", ".join(e.navn for e in valgte) or "ingen kendte telefoner"
            self.pilot_status.setText(
                f"Pilot: {pilot['version']} til {navne} ({vis_tid(pilot['udgivet'])}, "
                f"{pilot['udgivet_af']}). {self._har(pilot['version'], valgte)} af {len(valgte)} "
                "har den.")
        else:
            self.pilot_status.setText("Ingen pilot. Afprøv en ny version på en eller flere "
                                      "telefoner, før den udgives til alle.")
        nyere = bool(pc) and pc["version_kode"] > self._udgivet.get("version_kode", 0)
        self.pilot_knap.setEnabled(nyere)
        self.pilot_knap.setText(f"Udgiv {pc['version']} til udvalgte telefoner…" if nyere
                                else "Udgiv til udvalgte telefoner…")
        self.stop_pilot_knap.setVisible(bool(pilot))

    def _udgiv_pilot(self) -> None:
        klargjorte = [e for e in self.enheder if e.status == md.KLARGJORT]
        if not klargjorte:
            QMessageBox.information(self, "Udgiv til udvalgte telefoner",
                                    "Der er ingen klargjorte telefoner.")
            return
        valg = VaelgTelefonerDialog(self, klargjorte, self._pilot.get("enheder", ()))
        if not valg.exec():
            return
        pc = self.service.app_paa_pc()
        navne = ", ".join(e.navn for e in klargjorte if e.id in valg.valgte)
        tekst = (f"Udgive styrings-app {pc.get('version', '')} til {navne}?\n\n"
                 "Telefonerne installerer den selv ved deres næste tjek. De andre telefoner "
                 "mærker intet.")
        if self._pilot:
            tekst += f"\n\nDen nuværende pilot ({self._pilot['version']}) erstattes."
        if QMessageBox.question(self, "Udgiv til udvalgte telefoner",
                                tekst) != QMessageBox.StandardButton.Yes:
            return
        pilot = udfoer(self, self.service.udgiv_pilot, valg.valgte)
        if pilot is not FEJL:
            self._pilot = pilot
            self._vis_pilot()

    def _stop_pilot(self) -> None:
        if QMessageBox.question(
                self, "Stop pilot",
                f"Stoppe piloten med {self._pilot.get('version', '')}?\n\nTelefoner, der ikke har "
                "hentet den endnu, får den ikke. Telefoner, der allerede har installeret den, "
                "beholder den.") != QMessageBox.StandardButton.Yes:
            return
        if udfoer(self, self.service.stop_pilot) is not FEJL:
            self._pilot = {}
            self._vis_pilot()

    def _telefon_hentede(self, sti: str):
        if sti == "/inbase-klargoering.apk":
            self._antal += 1
            self.status.setText(f"✔ {self._antal} telefon(er) har hentet den nye version.")

    def done(self, resultat):
        if self.server is not None:
            self.server.stop()
            self.server = None
        super().done(resultat)


class VaelgTelefonerDialog(QDialog):
    """Vælg telefoner til en pilot. Efter exec(): self.valgte (telefonernes id'er)."""

    def __init__(self, parent, enheder, valgte=()):
        super().__init__(parent)
        self.setWindowTitle("Vælg telefoner til piloten")
        self.setMinimumWidth(360)
        self.valgte: list[str] = []
        self._felter = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.addWidget(QLabel("Hvilke telefoner skal have den nye version først?"))
        for e in sorted(enheder, key=lambda e: e.navn):
            felt = QCheckBox(f"{e.navn}   (app {e.app_version or 'ukendt'})")
            felt.setChecked(e.id in valgte)
            felt.toggled.connect(self._opdater)
            self._felter.append((felt, e.id))
            layout.addWidget(felt)
        self.knapper = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                        | QDialogButtonBox.StandardButton.Cancel)
        self.knapper.button(QDialogButtonBox.StandardButton.Ok).setText("Udgiv til de valgte…")
        self.knapper.button(QDialogButtonBox.StandardButton.Cancel).setText("Annullér")
        self.knapper.accepted.connect(self.accept)
        self.knapper.rejected.connect(self.reject)
        layout.addSpacing(8)
        layout.addWidget(self.knapper)
        self._opdater()

    def _opdater(self) -> None:
        self.valgte = [enhed_id for felt, enhed_id in self._felter if felt.isChecked()]
        self.knapper.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(self.valgte))


class _AnmodningDialog(QDialog):
    """Fælles for Find telefon og Lås skærmlåsen op: venter på telefonens svar.

    Telefonen kan ikke kaldes udefra – den svarer ved sit næste tjek (forkert mønster, oplåsning,
    lader/pc, nettet tilbage eller hvert 15. minut – hver time før 8.4). Mens vinduet er åbent,
    hentes kun den ene telefon hvert 30. sekund. Lukkes vinduet, står anmodningen fortsat.

    Underklasser sætter FELT (anmodningen på MdmEnhed) og ANMOD/ANNULLER (MdmService-metoder),
    tilføjer egne knapper i self.raekke og viser resultatet i _vis()."""
    FELT = ANMOD = ANNULLER = ""

    def __init__(self, parent, service, enhed, titel: str, note: str):
        super().__init__(parent)
        self.service = service
        self.enhed = enhed
        self.setWindowTitle(f"{titel} – {enhed.navn}")
        self.setMinimumWidth(520)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.igen = lav_knap("Prøv igen")
        self.igen.clicked.connect(self._anmod_igen)
        self.annuller = lav_knap("Annullér anmodning")
        self.annuller.clicked.connect(self._annuller)
        note_label = QLabel(note)
        note_label.setObjectName("hjaelpTekst")
        note_label.setWordWrap(True)
        knapper = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        knapper.button(QDialogButtonBox.StandardButton.Close).setText("Luk")
        knapper.rejected.connect(self.reject)
        self.raekke = QHBoxLayout()
        self.raekke.addWidget(self.igen)
        self.raekke.addWidget(self.annuller)
        self.raekke.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.addWidget(self.status)
        layout.addLayout(self.raekke)
        layout.addWidget(note_label)
        layout.addWidget(knapper)
        self._timer = QTimer(self)
        self._timer.setInterval(FIND_INTERVAL_MS)
        self._timer.timeout.connect(self._hent)
        self._timer.start()

    @property
    def anmodet(self) -> str:
        return getattr(self.enhed, self.FELT)

    def _vis(self) -> None:
        self.annuller.setVisible(bool(self.anmodet))
        self.igen.setVisible(not self.anmodet)

    def _vis_linjer(self, linjer: list[str]) -> None:
        if self.enhed.senest_set:
            linjer.append(f"Senest set: {vis_tid(self.enhed.senest_set)}.")
        self.status.setText("<br><br>".join(linjer) or "Ingen anmodning.")

    def _hent(self) -> None:
        if not self.anmodet:
            return
        koer_i_baggrund(self.service.hent, self.enhed, naar_faerdig=self._hentet,
                        ved_fejl=lambda fejl: None)     # prøver igen om 30 sekunder

    def _hentet(self, enhed) -> None:
        if enhed is not None and self.isVisible():
            self.enhed = enhed
            self._vis()

    def _anmod_igen(self) -> None:
        enhed = udfoer(self, getattr(self.service, self.ANMOD), self.enhed)
        if enhed is not FEJL:
            self.enhed = enhed
            self._vis()

    def _annuller(self) -> None:
        if udfoer(self, getattr(self.service, self.ANNULLER), self.enhed) is not FEJL:
            self.enhed = md.MdmEnhed.fra_dict({**self.enhed.til_dict(), self.FELT: ""})
            self._vis()

    def done(self, resultat):
        self._timer.stop()
        super().done(resultat)


class FindTelefonDialog(_AnmodningDialog):
    """Find telefon: venter på telefonens svar og viser positionen."""
    FELT, ANMOD, ANNULLER = "find_anmodet", "find_telefon", "annuller_find"

    def __init__(self, parent, service, enhed):
        super().__init__(
            parent, service, enhed, "Find telefon",
            "Telefonen svarer, når skærmen tændes, når den kommer på nettet igen, eller senest "
            "inden for ca. 15 minutter (en time med styrings-app 8.3 og ældre). Ligger den "
            "slukket eller uden dækning, svarer den, så snart "
            "den er tilbage. Kræver IN-BASE Klargøring 7.0.")
        self.igen.setText("Find igen")
        self.kort = lav_knap("Åbn i kort", "primary")
        self.kort.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self._link())))
        self.kopier = lav_knap("Kopiér link")
        self.kopier.clicked.connect(lambda: QGuiApplication.clipboard().setText(self._link()))
        self.raekke.insertWidget(0, self.kort)
        self.raekke.insertWidget(1, self.kopier)
        self._vis()

    def _link(self) -> str:
        return md.kortlink(self.enhed.position)

    def _vis(self) -> None:
        super()._vis()
        e, pos = self.enhed, self.enhed.position
        linjer = []
        if e.find_anmodet:
            linjer.append(f"<b>Venter på {e.navn}</b> – anmodet {vis_tid(e.find_anmodet)}.")
        if pos.get("fejl"):
            linjer.append(f"Telefonen svarede {vis_tid(pos.get('modtaget', ''))}, men fandt "
                          f"ingen position: {pos['fejl']}")
        elif self._link():
            hvornaar = "Seneste kendte position" if e.find_anmodet else "Position"
            detaljer = ", ".join(d for d in (
                f"±{pos['noejagtighed']} m" if pos.get("noejagtighed") is not None else "",
                f"batteri {pos['batteri']} %" if pos.get("batteri") is not None else "") if d)
            linjer.append(f"<b>{hvornaar}</b> {vis_tid(pos.get('modtaget', ''))}: "
                          f"{pos['lat']:.5f}, {pos['lng']:.5f}"
                          + (f" ({detaljer})" if detaljer else ""))
        self._vis_linjer(linjer)
        self.kort.setEnabled(bool(self._link()))
        self.kopier.setEnabled(bool(self._link()))


class LaasOpDialog(_AnmodningDialog):
    """Lås skærmlåsen op (glemt mønster): telefonen sætter skærmlåskoden som midlertidig PIN."""
    FELT, ANMOD, ANNULLER = "laas_op_anmodet", "laas_op", "annuller_laas_op"

    def __init__(self, parent, service, enhed, pin: str):
        super().__init__(
            parent, service, enhed, "Lås skærmlåsen op",
            "Telefonen skal have mobildata eller et kendt Wi-Fi. Kræver IN-BASE Klargøring 8.0, "
            "og at telefonen er låst op én gang efter opdateringen (så melder den klar).")
        self.pin = pin
        self._vis()

    def _vis(self) -> None:
        super()._vis()
        e, svar = self.enhed, self.enhed.laas_op_svar
        linjer = []
        if not e.laas_op_klar:
            linjer.append(f"⚠ {e.navn} har ikke meldt klar til oplåsning. Den er måske ikke "
                          "opdateret til version 8.0 eller ikke låst op siden opdateringen – så "
                          "virker det ikke.")
        if e.laas_op_anmodet:
            linjer.append(
                f"<b>Venter på {e.navn}</b> – anmodet {vis_tid(e.laas_op_anmodet)}.<br>"
                "Bed brugeren om at <b>tegne et forkert mønster</b> eller <b>sætte telefonen i "
                "laderen eller en pc</b>. Så tjekker den med det samme – ellers inden for ca. 15 minutter.")
        elif svar.get("ok"):
            linjer.append(
                f"<b>✔ {e.navn} er låst op</b> {vis_tid(svar.get('modtaget', ''))}.<br>"
                f"Skærmlåsen er nu PIN-koden <b>{self.pin}</b>.<br><br>"
                "Sæt standardmønsteret igen:<br>"
                f"1. Lås op med PIN-koden {self.pin}.<br>"
                "2. Åbn <b>IN-BASE indstillinger</b> og indtast samme kode.<br>"
                "3. Vælg <b>Skift skærmlås (godkendt)</b> og tegn standardmønsteret.")
        elif svar.get("fejl"):
            linjer.append(f"Telefonen svarede {vis_tid(svar.get('modtaget', ''))}, men kunne "
                          f"ikke låses op: {svar['fejl']}")
        self._vis_linjer(linjer)


class PakkeDialog(_AnmodningDialog):
    """Installér FL-UPDATE på én telefon: venter på telefonens svar (migrering 029)."""
    FELT, ANMOD, ANNULLER = "pakke_anmodet", "installer_fl_update", "annuller_pakke"

    def __init__(self, parent, service, enhed):
        super().__init__(
            parent, service, enhed, "Installér FL-UPDATE",
            "Telefonen installerer ved sit næste tjek (når den låses op, sættes i laderen eller "
            "senest inden for ca. 15 minutter) – kun hvis FL-UPDATE mangler eller er ældre end "
            "filen i assets/mdm. En nyere version røres ikke. Kræver styrings-app 8.5.")
        self._vis()

    def _vis(self) -> None:
        super()._vis()
        e, svar = self.enhed, self.enhed.pakke_svar
        linjer = []
        if e.app_version and md.foraeldet_app(e, "8.5"):
            linjer.append(f"⚠ {e.navn} har styrings-app {e.app_version}. Installationen kræver "
                          "8.5 – opdatér den først (Opdater telefoner…).")
        if e.pakke_anmodet:
            linjer.append(f"<b>Venter på {e.navn}</b> – anmodet {vis_tid(e.pakke_anmodet_tid)}.")
        elif svar:
            tid = vis_tid(svar.get("modtaget", ""))
            version = f" (version {svar['version']})" if svar.get("version") else ""
            if svar.get("ok") and svar.get("fejl"):       # allerede installeret
                linjer.append(f"✔ {e.navn} svarede {tid}: {svar['fejl']}{version}")
            elif svar.get("ok"):
                linjer.append(f"<b>✔ FL-UPDATE er installeret</b> på {e.navn} {tid}{version}.")
            else:
                linjer.append(f"Telefonen svarede {tid}, men kunne ikke installere: "
                              f"{svar.get('fejl', 'ukendt fejl')}")
        self._vis_linjer(linjer)



def _grupper(kode: str) -> str:
    """"12345678" -> "1234 5678", "123456" -> "123 456" (lettere at læse højt og taste)."""
    if not kode.isdigit() or len(kode) < 6:
        return kode
    halv = len(kode) // 2
    return f"{kode[:halv]} {kode[halv:]}"


class KodeDialog(QDialog):
    """Viser én kode stort og tydeligt: Kopiér-knap, trinene som nummereret liste og en note.

    bekraeft: tekst på en primær knap (fx "Gem i IN-STORE MDM") – exec() returnerer så True,
    når den vælges. Uden bekraeft er der kun Luk."""

    def __init__(self, parent, titel: str, overskrift: str, kode: str, trin=(), note: str = "",
                 bekraeft: str = ""):
        super().__init__(parent)
        self.kode = kode
        self.setWindowTitle(titel)
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 20)
        layout.setSpacing(12)

        etiket = QLabel(overskrift)
        etiket.setObjectName("kodeEtiket")
        layout.addWidget(etiket)
        felt = QFrame()
        felt.setObjectName("kodeFelt")
        raekke = QHBoxLayout(felt)
        raekke.setContentsMargins(18, 12, 12, 12)
        self.kode_label = QLabel(_grupper(kode))
        self.kode_label.setObjectName("kodeVaerdi")
        self.kode_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.kopier = lav_knap("Kopiér")
        self.kopier.clicked.connect(self._kopier)
        raekke.addWidget(self.kode_label, 1)
        raekke.addWidget(self.kopier, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(felt)

        for nr, tekst in enumerate(trin, 1):
            linje = QHBoxLayout()
            linje.setSpacing(10)
            tal = QLabel(str(nr))
            tal.setObjectName("kodeTrinNr")
            tal.setFixedSize(22, 22)
            tal.setAlignment(Qt.AlignmentFlag.AlignCenter)
            trin_label = QLabel(tekst)
            trin_label.setWordWrap(True)
            trin_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            linje.addWidget(tal, 0, Qt.AlignmentFlag.AlignTop)
            linje.addWidget(trin_label, 1)
            layout.addLayout(linje)
        if note:
            note_label = QLabel(note)
            note_label.setObjectName("hjaelpTekst")
            note_label.setWordWrap(True)
            layout.addSpacing(4)
            layout.addWidget(note_label)

        knapper = QDialogButtonBox()
        if bekraeft:
            ok = knapper.addButton(bekraeft, QDialogButtonBox.ButtonRole.AcceptRole)
            ok.setProperty("variant", "primary")
            knapper.addButton("Annuller", QDialogButtonBox.ButtonRole.RejectRole)
        else:
            knapper.addButton("Luk", QDialogButtonBox.ButtonRole.RejectRole)
        knapper.accepted.connect(self.accept)
        knapper.rejected.connect(self.reject)
        layout.addSpacing(4)
        layout.addWidget(knapper)

    def _kopier(self) -> None:
        QGuiApplication.clipboard().setText(self.kode)
        self.kopier.setText("Kopieret ✓")
        QTimer.singleShot(2000, lambda: self.kopier.setText("Kopiér"))
