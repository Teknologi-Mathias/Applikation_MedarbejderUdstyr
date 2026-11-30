"""Integrationstest: Supabase-repositories + SQL-migreringer + RLS i en LOKAL database.

Køres kun, når den lokale testdatabase kører (docker compose eller
tools/lokal_testdatabase.py) og INBASE_LOKAL_PGRST_URL er sat – ellers springes
testene over. Rører aldrig Supabase-projektet; alle navne er fiktive.

Dækker: brugere og profiler (RLS: konto uden profil, anonym, almindelig bruger vs.
administrator, deaktiveret bruger, forsøg på at ændre egen rolle/status),
moduladgang til Telefoner, central opdatering og telefonernes anonyme tjek
(Find telefon, Lås op, automatisk opdatering af styrings-appen).
"""
import base64
import hashlib
import hmac
import json
import os
import time
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from app import KRAEVET_SKEMA
from app.domain import mdm_enhed as md
from app.domain import opdatering as op
from app.domain.opdatering import Udgivelse
from app.domain.tid import nu
from app.repositories.fejl import DataFejl, SessionUdloebetFejl, ValideringsFejl
from app.repositories.supabase.konto_repository import SupabaseKontoRepository
from app.repositories.supabase.mdm_repository import SupabaseMdmRepository
from app.repositories.supabase.opdatering_repository import SupabaseOpdateringRepository
from app.repositories.supabase.opsaetning_repository import SupabasePraeferenceRepository
from app.services.auth_service import SupabaseAuthService
from app.services.indstillinger_service import IndstillingerService

URL = os.environ.get("INBASE_LOKAL_PGRST_URL", "")
HEMMELIGHED = "lokal-test-hemmelighed-kun-til-docker-0123456789"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def jwt(rolle: str, sub: str | None = None) -> str:
    hoved = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    krop = {"role": rolle, "exp": int(time.time()) + 3600}
    if sub:
        krop["sub"] = sub
    krop = _b64(json.dumps(krop).encode())
    signatur = hmac.new(HEMMELIGHED.encode(), f"{hoved}.{krop}".encode(), hashlib.sha256).digest()
    return f"{hoved}.{krop}.{_b64(signatur)}"


def klient(token: str | None):
    from postgrest import SyncPostgrestClient
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return SyncPostgrestClient(URL, headers=headers)


class Bruger:
    """En testbruger med egen forbindelse og egne repositories (som en anden pc)."""

    def __init__(self, service_klient, rolle="Bruger", profil=True):
        navn = f"TEST_{uuid.uuid4().hex[:8].upper()}"
        self.brugernavn = navn if profil else None
        self.rolle = rolle
        self.id = service_klient.rpc("test_opret_konto", {
            "p_username": navn, "p_role": rolle, "p_profil": profil}).execute().data
        self.klient = klient(jwt("authenticated", self.id))
        self.indstillinger = IndstillingerService(SupabasePraeferenceRepository(self.klient))
        self.konto = SupabaseKontoRepository(self.klient)
        self.mdm = SupabaseMdmRepository(self.klient)


@unittest.skipUnless(URL, "Lokal testdatabase kører ikke (se tools/lokal_testdatabase.py)")
class SupabaseLokalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = klient(jwt("service_role"))
        cls.admin = Bruger(cls.service, "Administrator")
        cls.anne = Bruger(cls.service)
        cls.bo = Bruger(cls.service)
        cls.uden_profil = Bruger(cls.service, profil=False)

    def ny_telefon(self, kode="01234567") -> md.MdmEnhed:
        navn = f"T{uuid.uuid4().hex[:8].upper()}"
        enhed = self.admin.mdm.opret(md.MdmEnhed(navn=navn, id=str(uuid.uuid4())))
        self.admin.mdm.opdater([{"id": enhed.id, "nulstillingskode": kode}])
        self.addCleanup(self.admin.mdm.slet, enhed.id)
        self.addCleanup(self.admin.mdm.opdater, [{"id": enhed.id, "arkiveret": nu()}])
        return enhed

    # ----- brugere, profiler og adgang --------------------------------------

    def test_konto_uden_profil_og_anonym_ser_ingen_telefoner(self):
        enhed = self.ny_telefon()
        self.assertIsNone(self.uden_profil.mdm.hent(enhed.id))
        with self.assertRaises(DataFejl):
            self.uden_profil.mdm.opret(md.MdmEnhed(navn="TUVEDK", id=str(uuid.uuid4())))
        with self.assertRaises(DataFejl):
            SupabaseMdmRepository(klient(None)).hent_alle()

    def test_telefoner_kraever_modulet(self):
        enhed = self.ny_telefon()
        self.assertIsNone(self.bo.mdm.hent(enhed.id), "uden modulet Telefoner")
        with self.assertRaises(DataFejl):
            self.bo.konto.saet_moduler(self.bo.id, ["telefoner"])   # kun administratorer
        self.admin.konto.saet_moduler(self.bo.id, ["telefoner"])
        try:
            self.assertEqual(self.bo.mdm.hent(enhed.id).navn, enhed.navn)
            self.bo.mdm.opdater([{"id": enhed.id, "note": "Testnote"}])
            self.assertEqual(self.admin.mdm.hent(enhed.id).note, "Testnote",
                             "modulet giver fuld adgang til telefonerne (migrering 010)")
        finally:
            self.admin.konto.saet_moduler(self.bo.id, [])

    def test_bruger_kan_ikke_aendre_egen_rolle_men_eget_tema(self):
        with self.assertRaises(Exception):
            self.anne.klient.table("user_profiles").update({"role": "Administrator"}) \
                .eq("id", self.anne.id).execute()
        self.anne.indstillinger.gem_praeference(self.anne.brugernavn, tema="lys")
        self.assertEqual(self.anne.indstillinger.praeference(self.anne.brugernavn)["tema"], "lys")
        profil = self.anne.konto.profil(self.anne.id)
        self.assertEqual(profil["rolle"], "Bruger")

    def test_bruger_ser_kun_egen_profil_men_navneliste(self):
        profiler = self.anne.konto.alle_profiler()
        self.assertEqual([p["brugernavn"] for p in profiler], [self.anne.brugernavn])
        katalog = [b["brugernavn"] for b in self.anne.konto.katalog()]
        self.assertIn(self.bo.brugernavn, katalog)
        self.assertNotIn("email", self.anne.konto.katalog()[0])
        self.assertGreaterEqual(len(self.admin.konto.alle_profiler()), 3)

    def test_profiler_har_normaliseret_brugernavn_og_ingen_email(self):
        profil = self.anne.konto.profil(self.anne.id)
        self.assertEqual(profil["brugernavn"], self.anne.brugernavn)
        self.assertTrue(profil["aktiv"])
        raekke = self.anne.klient.table("user_profiles").select("*").eq(
            "id", self.anne.id).execute().data[0]
        self.assertNotIn("email", raekke)

    def test_bruger_kan_ikke_aendre_egen_status_brugernavn_eller_rolle(self):
        for felter in ({"active": False}, {"username": "ANDET"}, {"role": "Administrator"},
                       {"must_change_password": False}):
            with self.subTest(felter), self.assertRaises(Exception):
                self.anne.klient.table("user_profiles").update(felter) \
                    .eq("id", self.anne.id).execute()

    def test_deaktiveret_bruger_mister_adgangen_med_det_samme(self):
        cecilie = Bruger(self.service)
        self.admin.konto.saet_moduler(cecilie.id, ["telefoner"])
        enhed = self.ny_telefon()
        self.assertIsNotNone(cecilie.mdm.hent(enhed.id))
        self.service.rpc("test_saet_aktiv", {"p_id": cecilie.id, "p_active": False}).execute()
        # Samme, stadig gyldige token: RLS lukker for alle data.
        self.assertIsNone(cecilie.mdm.hent(enhed.id))
        with self.assertRaises(DataFejl):
            cecilie.mdm.opdater([{"id": enhed.id, "note": "Efter deaktivering"}])
        # Egen profil kan stadig læses, så programmet opdager det og logger ud.
        auth = SupabaseAuthService(cecilie.konto)
        auth._aktuel = cecilie.konto.profil(cecilie.id)
        self.assertFalse(auth._aktuel["aktiv"])
        with self.assertRaises(SessionUdloebetFejl):
            auth.kontroller_session()
        self.assertNotIn(cecilie.brugernavn, [b["brugernavn"] for b in self.anne.konto.katalog()])

    # ----- central opdatering (migrering 019) -------------------------------

    def test_krav_kan_laeses_foer_log_paa(self):
        krav = SupabaseOpdateringRepository(klient(jwt("anon"))).krav()
        self.assertGreaterEqual(krav["schema_version"], KRAEVET_SKEMA)
        self.assertEqual(krav["min_client_version"], "0.0.0")

    def test_udgivelser_pilotkanal_og_kun_administratorer_udgiver(self):
        n = uuid.uuid4().int % 10**6
        stabil = Udgivelse(f"9.{n}.0", op.STABIL, f"stabil-{n}.exe", "a" * 64, 10)
        pilot = Udgivelse(f"9.{n}.1", op.PILOT, f"pilot-{n}.exe", "b" * 64, 10)
        admin = SupabaseOpdateringRepository(self.admin.klient)
        anne = SupabaseOpdateringRepository(self.anne.klient)
        admin.opret(stabil)
        admin.opret(pilot)
        try:
            synlige = {u.version for u in anne.udgivelser()}
            self.assertIn(stabil.version, synlige)
            self.assertNotIn(pilot.version, synlige, "pilot kun med pilotkanal")
            with self.assertRaises(DataFejl):
                anne.opret(Udgivelse(f"9.{n}.2", op.STABIL, "x.exe", "c" * 64, 10))
            with self.assertRaises(DataFejl):
                anne.opdater(stabil.version, trukket_tilbage=True)
            with self.assertRaises(DataFejl):
                self.anne.konto.saet_opdateringskanal(self.anne.id, op.PILOT)
            self.admin.konto.saet_opdateringskanal(self.anne.id, op.PILOT)
            self.assertIn(pilot.version, {u.version for u in anne.udgivelser()})
            admin.opdater(pilot.version, trukket_tilbage=True)
            self.assertTrue(next(u for u in anne.udgivelser()
                                 if u.version == pilot.version).trukket_tilbage)
        finally:
            self.admin.konto.saet_opdateringskanal(self.anne.id, op.STABIL)
            for u in (stabil, pilot):
                admin.slet(u.version)

    def test_klientversion_meldes_paa_egen_profil(self):
        repo = SupabaseOpdateringRepository(self.bo.klient)
        repo.rapporter("0.10.0")
        profil = self.bo.konto.profil(self.bo.id)
        self.assertEqual((profil["klient_version"], profil["kanal"]), ("0.10.0", op.STABIL))
        self.assertTrue(profil["klient_set"])
        with self.assertRaises(ValideringsFejl):
            repo.rapporter("ikke-en-version")

    # ----- telefonernes anonyme tjek (migrering 024-027) --------------------

    def test_senest_set_skrives_hoejst_hvert_tiende_minut(self):
        enhed = self.ny_telefon()
        anonym = klient(jwt("anon"))

        def saet_senest_set(minutter_siden):
            tid = (datetime.now(timezone.utc) - timedelta(minutes=minutter_siden)).isoformat()
            self.service.table("mdm_devices").update({"last_checkin_at": tid}) \
                .eq("id", enhed.id).execute()
            return self.admin.mdm.hent(enhed.id).senest_set

        def tjek():
            anonym.rpc("inbase_mdm_phone_checkin", {
                "p_name": enhed.navn, "p_key": md.sporingsnoegle("01234567")}).execute()
            return self.admin.mdm.hent(enhed.id).senest_set

        foer = saet_senest_set(5)
        self.assertEqual(tjek(), foer, "under 10 minutter: ingen skrivning")
        saet_senest_set(11)
        nu_set = datetime.fromisoformat(tjek())
        self.assertLess(abs((datetime.now() - nu_set).total_seconds()), 60, "over 10 minutter")

    def test_find_telefon_via_telefonens_anonyme_tjek(self):
        admin = SupabaseMdmRepository(self.admin.klient)
        navn = f"T{uuid.uuid4().hex[:8].upper()}"
        enhed = admin.opret(md.MdmEnhed(navn=navn, id=str(uuid.uuid4())))
        admin.opdater([{"id": enhed.id, "nulstillingskode": "01234567"}])
        anonym = klient(jwt("anon"))

        def tjek(noegle, position=None):
            return anonym.rpc("inbase_mdm_phone_checkin", {
                "p_name": navn.lower(), "p_key": noegle, "p_location": position}).execute().data

        noegle = md.sporingsnoegle("01234567")
        self.assertFalse(tjek(noegle)["find"])
        self.assertTrue(admin.hent(enhed.id).senest_set, "tjekket registreres som senest set")
        admin.opdater([{"id": enhed.id, "find_anmodet": nu()}])
        self.assertFalse(tjek(md.sporingsnoegle("99999999"))["find"], "forkert nøgle")
        self.assertTrue(tjek(noegle)["find"])
        tjek(noegle, {"lat": 55.86, "lng": 9.84, "noejagtighed": 12.4, "batteri": 41,
                      "ukendt": "x" * 500})
        efter = admin.hent(enhed.id)
        self.assertEqual(efter.find_anmodet, "", "anmodningen nulstilles, når telefonen svarer")
        self.assertEqual((efter.position["lat"], efter.position["noejagtighed"]), (55.86, 12))
        self.assertNotIn("ukendt", efter.position)
        self.assertTrue(efter.position["modtaget"])
        self.assertFalse(tjek(noegle)["find"])
        with self.assertRaises(DataFejl):          # anon kan ikke læse tabellen
            SupabaseMdmRepository(anonym).hent_alle()
        admin.opdater([{"id": enhed.id, "arkiveret": nu()}])
        admin.slet(enhed.id)

    def test_laas_op_via_telefonens_anonyme_tjek(self):
        admin = SupabaseMdmRepository(self.admin.klient)
        navn = f"T{uuid.uuid4().hex[:8].upper()}"
        enhed = admin.opret(md.MdmEnhed(navn=navn, id=str(uuid.uuid4())))
        admin.opdater([{"id": enhed.id, "nulstillingskode": "01234567"}])
        anonym = klient(jwt("anon"))
        noegle = md.sporingsnoegle("01234567")

        def tjek(**ekstra):
            svar = anonym.rpc("inbase_mdm_phone_checkin",
                              {"p_name": navn, "p_key": noegle, **ekstra}).execute().data
            return {k: svar[k] for k in ("find", "laas_op")}   # "app" afhænger af udgivelser

        self.assertEqual(tjek(p_location=None), {"find": False, "laas_op": False},
                         "kald som styrings-app 7.0 (uden p_report) virker stadig")
        tjek(p_report={"laas_op_klar": True})
        self.assertTrue(admin.hent(enhed.id).laas_op_klar)
        admin.opdater([{"id": enhed.id, "laas_op_anmodet": nu()}])
        self.assertEqual(tjek(p_key=md.sporingsnoegle("99999999")),
                         {"find": False, "laas_op": False}, "forkert nøgle")
        self.assertEqual(tjek(), {"find": False, "laas_op": True})
        self.assertEqual(tjek(p_report={"laas_op": {"ok": True}}), {"find": False, "laas_op": False})
        efter = admin.hent(enhed.id)
        self.assertEqual(efter.laas_op_anmodet, "", "anmodningen nulstilles, når telefonen svarer")
        self.assertTrue(efter.laas_op_svar["ok"])
        self.assertTrue(efter.laas_op_svar["modtaget"])
        admin.opdater([{"id": enhed.id, "arkiveret": nu()}])
        admin.slet(enhed.id)

    def test_styrings_app_udgives_og_hentes_med_telefonens_noegle(self):
        admin = SupabaseMdmRepository(self.admin.klient)
        navn = f"T{uuid.uuid4().hex[:8].upper()}"
        enhed = admin.opret(md.MdmEnhed(navn=navn, id=str(uuid.uuid4())))
        admin.opdater([{"id": enhed.id, "nulstillingskode": "01234567"}])
        anonym = klient(jwt("anon"))
        noegle = md.sporingsnoegle("01234567")
        apk = b"PK\x03\x04" + uuid.uuid4().bytes * 1000
        # Den lokale database deler én udgivelse (også med pilottesten).
        version = max(int(time.time()), admin.app_info().get("version_kode", 0)) + 1
        with self.assertRaises(DataFejl):       # kun med modulet Telefoner
            SupabaseMdmRepository(self.anne.klient).udgiv_app(version, "9.9", apk)
        with self.assertRaises(ValideringsFejl):       # ikke en APK
            admin.udgiv_app(version, "9.9", b"ikke en apk")
        info = admin.udgiv_app(version, "9.9", apk)
        self.assertEqual((info["version_kode"], info["sha256"]),
                         (version, hashlib.sha256(apk).hexdigest()))
        self.assertEqual(admin.app_info()["udgivet_af"], self.admin.brugernavn)
        with self.assertRaises(ValideringsFejl):       # samme version igen
            admin.udgiv_app(version, "9.9", apk)

        svar = anonym.rpc("inbase_mdm_phone_checkin", {
            "p_name": navn, "p_key": noegle, "p_report": {"version": "8.0"}}).execute().data
        self.assertEqual(svar["app"], {"version_code": version, "sha256": info["sha256"]})
        self.assertEqual(admin.hent(enhed.id).app_version, "8.0")
        hentet = anonym.rpc("inbase_mdm_phone_app", {"p_name": navn, "p_key": noegle}).execute().data
        self.assertNotIn("\n", hentet)
        self.assertEqual(base64.b64decode(hentet), apk)
        self.assertIsNone(anonym.rpc("inbase_mdm_phone_app", {
            "p_name": navn, "p_key": md.sporingsnoegle("99999999")}).execute().data, "forkert nøgle")
        admin.opdater([{"id": enhed.id, "arkiveret": nu()}])
        admin.slet(enhed.id)

    def test_pilot_tilbydes_kun_de_valgte_telefoner(self):
        enhed, anden = self.ny_telefon(), self.ny_telefon("87654321")
        anonym = klient(jwt("anon"))
        repo = self.admin.mdm
        alle = repo.app_info().get("version_kode", 0)  # den lokale database deler én udgivelse
        version = max(int(time.time()), alle) + 1
        apk = b"PK\x03\x04" + uuid.uuid4().bytes * 100

        def tjek(navn, kode):
            return anonym.rpc("inbase_mdm_phone_checkin", {
                "p_name": navn, "p_key": md.sporingsnoegle(kode)}).execute().data.get("app")

        def hent(navn, kode):
            return anonym.rpc("inbase_mdm_phone_app", {
                "p_name": navn, "p_key": md.sporingsnoegle(kode)}).execute().data

        with self.assertRaises(DataFejl):              # kun med modulet Telefoner
            self.anne.mdm.udgiv_pilot(version, "9.9", apk, [enhed.id])
        with self.assertRaises(ValideringsFejl):       # mindst én telefon
            repo.udgiv_pilot(version, "9.9", apk, [])
        if alle:
            with self.assertRaises(ValideringsFejl):   # skal være nyere end den til alle
                repo.udgiv_pilot(alle, "9.9", apk, [enhed.id])
        pilot = repo.udgiv_pilot(version, "9.9", apk, [enhed.id])
        self.assertEqual((pilot["version_kode"], pilot["enheder"]), (version, [enhed.id]))
        self.assertEqual(tjek(enhed.navn, "01234567"),
                         {"version_code": version, "sha256": hashlib.sha256(apk).hexdigest()})
        self.assertEqual(base64.b64decode(hent(enhed.navn, "01234567")), apk)
        andens = tjek(anden.navn, "87654321")
        self.assertNotEqual((andens or {}).get("version_code"), version, "kun den valgte")
        self.assertNotEqual(base64.b64decode(hent(anden.navn, "87654321") or ""), apk)

        repo.stop_pilot()
        self.assertEqual(repo.pilot_info(), {})
        self.assertNotEqual((tjek(enhed.navn, "01234567") or {}).get("version_code"), version)

        repo.udgiv_pilot(version, "9.9", apk, [enhed.id])
        repo.udgiv_app(version, "9.9", apk)              # samme version til alle: piloten stopper
        self.assertEqual(repo.pilot_info(), {})
        self.assertEqual(tjek(anden.navn, "87654321")["version_code"], version)

    # ----- installér en app på én telefon, fx FL-UPDATE (migrering 029) -----

    def test_app_installeres_paa_en_telefon_ad_gangen(self):
        enhed, anden = self.ny_telefon(), self.ny_telefon("87654321")
        anonym = klient(jwt("anon"))
        noegle = md.sporingsnoegle("01234567")
        pakke = f"dk.test.p{uuid.uuid4().hex[:8]}"
        apk = b"PK\x03\x04" + uuid.uuid4().bytes * 100
        with self.assertRaises(DataFejl):              # kun med modulet Telefoner
            self.anne.mdm.gem_pakke(pakke, 117, "1.2.1", apk)
        with self.assertRaises(ValideringsFejl):       # styrings-appen har sin egen vej
            self.admin.mdm.gem_pakke("dk.instore.inbase.klargoering", 1, "1", apk)
        with self.assertRaises(ValideringsFejl):       # appen skal ligge i Supabase først
            self.admin.mdm.anmod_pakke(enhed.id, pakke)
        self.admin.mdm.gem_pakke(pakke, 117, "1.2.1", apk)
        self.admin.mdm.anmod_pakke(enhed.id, pakke)
        self.assertEqual(self.admin.mdm.hent(enhed.id).pakke_anmodet, pakke)
        self.assertEqual(self.admin.mdm.hent(anden.id).pakke_anmodet, "", "kun den ene telefon")

        def tjek(navn, kode, rapport=None):
            return anonym.rpc("inbase_mdm_phone_checkin", {
                "p_name": navn, "p_key": md.sporingsnoegle(kode),
                "p_report": rapport}).execute().data

        def hent(navn, kode):
            return anonym.rpc("inbase_mdm_phone_package", {
                "p_name": navn, "p_key": md.sporingsnoegle(kode),
                "p_package": pakke}).execute().data

        self.assertEqual(tjek(enhed.navn, "01234567")["pakke"],
                         {"pakke": pakke, "version_code": 117, "version": "1.2.1",
                          "sha256": hashlib.sha256(apk).hexdigest()})
        self.assertNotIn("pakke", tjek(anden.navn, "87654321"))
        self.assertEqual(base64.b64decode(hent(enhed.navn, "01234567")), apk)
        self.assertIsNone(hent(anden.navn, "87654321"), "uden anmodning: ingen fil")
        self.assertIsNone(hent(enhed.navn, "99999999"), "forkert nøgle")

        tjek(enhed.navn, "01234567", {"pakke_svar": {"pakke": pakke, "ok": True, "version": "1.2.1"},
                                      "pakker": {pakke: 117, "x" * 200: 1, "tekst": "nej"}})
        efter = self.admin.mdm.hent(enhed.id)
        self.assertEqual(efter.pakke_anmodet, "", "anmodningen nulstilles, når telefonen svarer")
        self.assertEqual((efter.pakke_svar["ok"], efter.pakke_svar["version"]), (True, "1.2.1"))
        self.assertTrue(efter.pakke_svar["modtaget"])
        self.assertEqual(efter.pakker, {pakke: 117}, "kun tal og rimelige pakkenavne gemmes")
        self.assertNotIn("pakke", tjek(enhed.navn, "01234567"))

        self.admin.mdm.anmod_pakke(enhed.id, pakke)      # annullér igen
        self.admin.mdm.anmod_pakke(enhed.id, None)
        self.assertEqual(self.admin.mdm.hent(enhed.id).pakke_anmodet, "")


if __name__ == "__main__":
    unittest.main()
