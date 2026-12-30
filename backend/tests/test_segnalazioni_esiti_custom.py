# Segnalazioni: Esiti Custom per commessa (admin CRUD, BO usage, rename/colour propagation, delete retention)
import os
import uuid
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
FASTWEB_ID = "4cb70f28-6278-4d0f-b2b7-65f2b783f3f1"
TLS_ID = "cc0648c1-0df1-4530-8281-f4c940934916"
ASSIGN = {"commessa_id": FASTWEB_ID, "servizio_id": TLS_ID}


def _login(u, p):
    r = requests.post(f"{API}/auth/login", json={"username": u, "password": p})
    if r.status_code != 200:
        pytest.skip(f"login failed {u}: {r.status_code}")
    j = r.json()
    return {"Authorization": f"Bearer {j['access_token']}"}, j.get("user", {}).get("id")


@pytest.fixture(scope="module")
def admin():
    return _login("admin", "admin123")[0]


@pytest.fixture(scope="module")
def segn():
    return _login("segnalatore_test", "test12345")[0]


@pytest.fixture(scope="module")
def bo():
    return _login("bo_segn_test", "test12345")


@pytest.fixture(scope="module")
def visual():
    return _login("visualizzatore_test", "test12345")[0]


@pytest.fixture(scope="module")
def other_commessa_id(admin):
    r = requests.get(f"{API}/commesse", headers=admin)
    if r.status_code != 200:
        pytest.skip("cannot list commesse")
    for c in r.json():
        if c["id"] != FASTWEB_ID and c.get("is_active", True):
            return c["id"]
    pytest.skip("no other commessa available")


created_esiti = []
created_segs = []


@pytest.fixture(scope="module", autouse=True)
def cleanup(admin):
    yield
    from pymongo import MongoClient
    from dotenv import dotenv_values
    env = dotenv_values("/app/backend/.env")
    cli = MongoClient(env["MONGO_URL"])[env["DB_NAME"]]
    if created_esiti:
        cli.segnalazioni_esiti.delete_many({"id": {"$in": created_esiti}})
    if created_segs:
        cli.segnalazioni.delete_many({"id": {"$in": created_segs}})


def _new_seg(segn_headers, name="EsitoCust"):
    r = requests.post(f"{API}/segnalazioni", headers=segn_headers, json={
        "nome": f"TEST_{name}", "cognome": "TEST_ESITO_CUST", "telefono": "3339998877"})
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    created_segs.append(sid)
    return sid


def _create_esito(admin, commessa_id, nome, colore="#1d4ed8", chiude=True):
    r = requests.post(f"{API}/segnalazioni/esiti-custom", headers=admin, json={
        "commessa_id": commessa_id, "nome": nome, "colore": colore, "chiude": chiude})
    assert r.status_code == 200, r.text
    d = r.json()
    created_esiti.append(d["id"])
    return d


class TestAdminCrud:
    def test_create_ok(self, admin):
        d = _create_esito(admin, FASTWEB_ID, f"TEST_Da richiamare {uuid.uuid4().hex[:4]}")
        assert d["commessa_id"] == FASTWEB_ID
        assert d["chiude"] is True
        assert d["colore"] == "#1d4ed8"
        # GET verify via options
        r = requests.get(f"{API}/segnalazioni/options", headers=admin)
        assert r.status_code == 200
        ids = {e["id"] for e in r.json()["esiti_custom"]}
        assert d["id"] in ids

    def test_duplicate_case_insensitive(self, admin):
        nm = f"TEST_dup_{uuid.uuid4().hex[:4]}"
        _create_esito(admin, FASTWEB_ID, nm)
        r = requests.post(f"{API}/segnalazioni/esiti-custom", headers=admin, json={
            "commessa_id": FASTWEB_ID, "nome": nm.upper(), "colore": "#15803d", "chiude": True})
        assert r.status_code == 400
        assert "esiste" in r.json()["detail"].lower()

    def test_standard_name_rejected(self, admin):
        for name in ["OK", "ko", "nr", "In lavorazione", "Da lavorare"]:
            r = requests.post(f"{API}/segnalazioni/esiti-custom", headers=admin, json={
                "commessa_id": FASTWEB_ID, "nome": name, "colore": "#1d4ed8", "chiude": True})
            assert r.status_code == 400, name

    def test_commessa_not_found(self, admin):
        r = requests.post(f"{API}/segnalazioni/esiti-custom", headers=admin, json={
            "commessa_id": "no-such-commessa", "nome": "TEST_nouse", "colore": "#1d4ed8", "chiude": True})
        assert r.status_code == 404

    def test_update_ok(self, admin):
        d = _create_esito(admin, FASTWEB_ID, f"TEST_upd_{uuid.uuid4().hex[:4]}")
        new_name = f"TEST_upd_ren_{uuid.uuid4().hex[:4]}"
        r = requests.put(f"{API}/segnalazioni/esiti-custom/{d['id']}", headers=admin, json={
            "nome": new_name, "colore": "#b91c1c", "chiude": False})
        assert r.status_code == 200
        assert r.json()["nome"] == new_name
        assert r.json()["colore"] == "#b91c1c"
        assert r.json()["chiude"] is False

    def test_update_invalid_colour(self, admin):
        d = _create_esito(admin, FASTWEB_ID, f"TEST_badcol_{uuid.uuid4().hex[:4]}")
        r = requests.put(f"{API}/segnalazioni/esiti-custom/{d['id']}", headers=admin, json={
            "nome": "TEST_ok", "colore": "notacolour", "chiude": True})
        assert r.status_code == 422

    def test_update_404(self, admin):
        r = requests.put(f"{API}/segnalazioni/esiti-custom/no-such", headers=admin, json={
            "nome": "TEST_ne", "colore": "#1d4ed8", "chiude": True})
        assert r.status_code == 404

    def test_delete_ok(self, admin):
        d = _create_esito(admin, FASTWEB_ID, f"TEST_del_{uuid.uuid4().hex[:4]}")
        r = requests.delete(f"{API}/segnalazioni/esiti-custom/{d['id']}", headers=admin)
        assert r.status_code == 200
        r2 = requests.delete(f"{API}/segnalazioni/esiti-custom/{d['id']}", headers=admin)
        assert r2.status_code == 404


class TestForbidden:
    def test_bo_forbidden(self, bo):
        r = requests.post(f"{API}/segnalazioni/esiti-custom", headers=bo[0], json={
            "commessa_id": FASTWEB_ID, "nome": "TEST_x", "colore": "#1d4ed8", "chiude": True})
        assert r.status_code == 403

    def test_segn_forbidden(self, segn):
        r = requests.post(f"{API}/segnalazioni/esiti-custom", headers=segn, json={
            "commessa_id": FASTWEB_ID, "nome": "TEST_x", "colore": "#1d4ed8", "chiude": True})
        assert r.status_code == 403

    def test_visual_forbidden(self, visual):
        r = requests.post(f"{API}/segnalazioni/esiti-custom", headers=visual, json={
            "commessa_id": FASTWEB_ID, "nome": "TEST_x", "colore": "#1d4ed8", "chiude": True})
        assert r.status_code == 403

    def test_bo_put_delete_forbidden(self, admin, bo):
        d = _create_esito(admin, FASTWEB_ID, f"TEST_boforb_{uuid.uuid4().hex[:4]}")
        r = requests.put(f"{API}/segnalazioni/esiti-custom/{d['id']}", headers=bo[0], json={
            "nome": "TEST_x", "colore": "#1d4ed8", "chiude": True})
        assert r.status_code == 403
        r = requests.delete(f"{API}/segnalazioni/esiti-custom/{d['id']}", headers=bo[0])
        assert r.status_code == 403


class TestEsitoUsage:
    def test_requires_commessa_assignment(self, admin, segn, bo, other_commessa_id):
        """Before assegnazione, BO can only set standard esiti. Custom esito of another commessa = 400."""
        # Create custom esito that CLOSES, on Fastweb
        custom_fw = _create_esito(admin, FASTWEB_ID, f"TEST_use_fw_{uuid.uuid4().hex[:4]}", colore="#15803d", chiude=True)
        # Create a custom esito on OTHER commessa
        custom_other = _create_esito(admin, other_commessa_id, f"TEST_use_oth_{uuid.uuid4().hex[:4]}", colore="#a16207", chiude=True)

        sid = _new_seg(segn, "Assign")
        # Take in carico
        r = requests.post(f"{API}/segnalazioni/{sid}/presa-in-carico", headers=bo[0])
        assert r.status_code == 200
        # Before assegnazione: custom esito not valid (segn has no commessa_id)
        r = requests.put(f"{API}/segnalazioni/{sid}/esito", headers=bo[0], json={"esito": custom_fw["nome"]})
        assert r.status_code == 400
        # Assegna Fastweb
        r = requests.put(f"{API}/segnalazioni/{sid}/assegnazione", headers=bo[0], json=ASSIGN)
        assert r.status_code == 200
        # Other commessa esito still invalid
        r = requests.put(f"{API}/segnalazioni/{sid}/esito", headers=bo[0], json={"esito": custom_other["nome"]})
        assert r.status_code == 400
        # Fastweb custom esito now ok, and it closes -> releases presa in carico
        r = requests.put(f"{API}/segnalazioni/{sid}/esito", headers=bo[0], json={"esito": custom_fw["nome"]})
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["esito"] == custom_fw["nome"]
        assert d["esito_colore"] == "#15803d"
        assert d["esito_chiude"] is True
        assert d["in_carico_id"] is None
        assert d["in_carico_username"] is None

    def test_chiude_false_keeps_lock(self, admin, segn, bo):
        custom = _create_esito(admin, FASTWEB_ID, f"TEST_keep_{uuid.uuid4().hex[:4]}", chiude=False)
        sid = _new_seg(segn, "Keep")
        assert requests.post(f"{API}/segnalazioni/{sid}/presa-in-carico", headers=bo[0]).status_code == 200
        assert requests.put(f"{API}/segnalazioni/{sid}/assegnazione", headers=bo[0], json=ASSIGN).status_code == 200
        r = requests.put(f"{API}/segnalazioni/{sid}/esito", headers=bo[0], json={"esito": custom["nome"]})
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["esito_chiude"] is False
        assert d["in_carico_username"] == "bo_segn_test"

    def test_rename_propagates_to_segnalazioni(self, admin, segn, bo):
        custom = _create_esito(admin, FASTWEB_ID, f"TEST_prop_{uuid.uuid4().hex[:4]}", colore="#15803d", chiude=True)
        sid = _new_seg(segn, "Prop")
        assert requests.post(f"{API}/segnalazioni/{sid}/presa-in-carico", headers=bo[0]).status_code == 200
        assert requests.put(f"{API}/segnalazioni/{sid}/assegnazione", headers=bo[0], json=ASSIGN).status_code == 200
        r = requests.put(f"{API}/segnalazioni/{sid}/esito", headers=bo[0], json={"esito": custom["nome"]})
        assert r.status_code == 200
        # Rename + change color
        new_name = f"TEST_prop_renamed_{uuid.uuid4().hex[:4]}"
        r = requests.put(f"{API}/segnalazioni/esiti-custom/{custom['id']}", headers=admin, json={
            "nome": new_name, "colore": "#be185d", "chiude": True})
        assert r.status_code == 200
        # The segnalazione should reflect the new name/color
        d = requests.get(f"{API}/segnalazioni/{sid}", headers=admin).json()
        assert d["esito"] == new_name
        assert d["esito_colore"] == "#be185d"

    def test_delete_keeps_esito_on_segnalazione_and_in_filter(self, admin, segn, bo):
        custom = _create_esito(admin, FASTWEB_ID, f"TEST_delkeep_{uuid.uuid4().hex[:4]}", colore="#c2410c", chiude=True)
        sid = _new_seg(segn, "DelKeep")
        assert requests.post(f"{API}/segnalazioni/{sid}/presa-in-carico", headers=bo[0]).status_code == 200
        assert requests.put(f"{API}/segnalazioni/{sid}/assegnazione", headers=bo[0], json=ASSIGN).status_code == 200
        assert requests.put(f"{API}/segnalazioni/{sid}/esito", headers=bo[0], json={"esito": custom["nome"]}).status_code == 200
        nome = custom["nome"]
        colore = "#c2410c"
        # Delete the esito
        r = requests.delete(f"{API}/segnalazioni/esiti-custom/{custom['id']}", headers=admin)
        assert r.status_code == 200
        # Segnalazione retains esito and colour
        d = requests.get(f"{API}/segnalazioni/{sid}", headers=admin).json()
        assert d["esito"] == nome
        assert d["esito_colore"] == colore
        # And the deleted esito is still in the filter list (because it's used)
        opts = requests.get(f"{API}/segnalazioni/options", headers=admin).json()
        assert nome in opts["esiti_filtro"]
        # Filter by it returns our segnalazione
        r = requests.get(f"{API}/segnalazioni", headers=admin, params={"esito": nome})
        assert r.status_code == 200
        assert any(x["id"] == sid for x in r.json())

    def test_stats_includes_custom(self, admin, segn, bo):
        custom = _create_esito(admin, FASTWEB_ID, f"TEST_stat_{uuid.uuid4().hex[:4]}", colore="#0f766e", chiude=True)
        sid = _new_seg(segn, "Stat")
        assert requests.post(f"{API}/segnalazioni/{sid}/presa-in-carico", headers=bo[0]).status_code == 200
        assert requests.put(f"{API}/segnalazioni/{sid}/assegnazione", headers=bo[0], json=ASSIGN).status_code == 200
        assert requests.put(f"{API}/segnalazioni/{sid}/esito", headers=bo[0], json={"esito": custom["nome"]}).status_code == 200
        r = requests.get(f"{API}/segnalazioni/stats/summary", headers=admin)
        assert r.status_code == 200
        stats = r.json()
        # Our custom esito should show up (at least once)
        names = {e["nome"]: e for e in stats["esiti_custom"]}
        assert custom["nome"] in names
        assert names[custom["nome"]]["colore"] == "#0f766e"
        assert names[custom["nome"]]["count"] >= 1

    def test_standard_esiti_still_work(self, segn, bo):
        sid = _new_seg(segn, "Std")
        assert requests.post(f"{API}/segnalazioni/{sid}/presa-in-carico", headers=bo[0]).status_code == 200
        assert requests.put(f"{API}/segnalazioni/{sid}/assegnazione", headers=bo[0], json=ASSIGN).status_code == 200
        # OK needs sotto esito
        r = requests.put(f"{API}/segnalazioni/{sid}/esito", headers=bo[0], json={"esito": "OK"})
        assert r.status_code == 400
        r = requests.put(f"{API}/segnalazioni/{sid}/esito", headers=bo[0], json={"esito": "OK", "sotto_esiti": ["OK Fisso"]})
        assert r.status_code == 200
        assert r.json()["esito"] == "OK"
        assert r.json()["esito_chiude"] is True
        assert r.json()["in_carico_id"] is None
