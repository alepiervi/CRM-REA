# Client documents on Aruba Drive: upload with tricky names, list, view/download (3 endpoints),
# RFC5987 Content-Disposition, config fallback via aruba_commessa_id, RBAC, Segnalazioni doc regression.
import os
import uuid
from datetime import datetime, timezone

import pytest
import requests
from pymongo import MongoClient
from dotenv import dotenv_values

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
CLIENT_ID = "547ba636-3d47-49b3-8803-8547053099a2"          # Fastweb client (Aruba enabled)
NOARUBA_CLIENT_ID = "56981108-f991-4114-8aed-447f3c10ea08"  # client of commessa without Aruba config
FASTWEB_ID = "4cb70f28-6278-4d0f-b2b7-65f2b783f3f1"
TLS_ID = "cc0648c1-0df1-4530-8281-f4c940934916"

_env = dotenv_values("/app/backend/.env")
mdb = MongoClient(_env["MONGO_URL"])[_env["DB_NAME"]]

FILES = [
    ("TEST_Contratto (firmato) è #2 l’ok.txt", b"TEST_bytes_one_\xc3\xa8"),
    ("TEST_doc spazi à ù.pdf", b"%PDF-1.4 TEST tiny"),
]
STATE = {"docs": [], "inserted": [], "segn": []}


def _login(u, p):
    r = requests.post(f"{API}/auth/login", json={"username": u, "password": p})
    if r.status_code != 200:
        pytest.skip(f"login failed {u}: {r.status_code}")
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def admin():
    return _login("admin", "admin123")


@pytest.fixture(scope="module")
def bo():
    return _login("bo_segn_test", "test12345")


@pytest.fixture(scope="module")
def segn():
    return _login("segnalatore_test", "test12345")


@pytest.fixture(scope="module")
def visual():
    return _login("visualizzatore_test", "test12345")


@pytest.fixture(scope="module", autouse=True)
def cleanup(admin):
    yield
    for d in STATE["docs"]:
        requests.delete(f"{API}/documents/{d['id']}", headers=admin)
    for i in STATE["inserted"]:
        mdb.documents.delete_one({"id": i})
    for s in STATE["segn"]:
        mdb.segnalazioni.delete_one({"id": s})


@pytest.fixture(scope="module")
def uploaded(admin):
    for name, content in FILES:
        r = requests.post(f"{API}/documents/upload", headers=admin,
                          data={"entity_type": "clienti", "entity_id": CLIENT_ID, "uploaded_by": "admin"},
                          files={"file": (name, content, "application/octet-stream")}, timeout=150)
        assert r.status_code == 200, f"{name}: {r.status_code} {r.text}"
        j = r.json()
        assert j["success"] is True
        STATE["docs"].append({"id": j["document_id"], "name": name, "content": content})
    return STATE["docs"]


class TestUploadAndDownload:
    def test_upload_and_list(self, uploaded, admin):
        r = requests.get(f"{API}/documents/client/{CLIENT_ID}", headers=admin)
        assert r.status_code == 200
        ids = {d["id"]: d for d in r.json()["documents"]}
        for d in uploaded:
            assert d["id"] in ids
            rec = ids[d["id"]]
            assert rec["original_filename"] == d["name"]
            assert rec["storage_type"] == "nextcloud"
            assert rec["aruba_commessa_id"] == FASTWEB_ID
            assert rec["cloud_path"].startswith("/FASTWEB/")

    @pytest.mark.parametrize("tpl,kind", [("/documents/download/{}", "attachment"),
                                          ("/documents/{}/download", "attachment"),
                                          ("/documents/{}/view", "inline")])
    def test_download_endpoints(self, uploaded, admin, tpl, kind):
        for d in uploaded:
            r = requests.get(API + tpl.format(d["id"]), headers=admin, timeout=150)
            assert r.status_code == 200, f"{tpl} {d['name']}: {r.status_code} {r.text[:200]}"
            assert r.content == d["content"]
            cd = r.headers.get("content-disposition", "")
            assert cd.startswith(kind) and "filename*=UTF-8''" in cd, cd


class TestFallbackConfig:
    def _insert(self, uploaded, aruba_commessa_id):
        src = mdb.documents.find_one({"id": uploaded[0]["id"]}, {"_id": 0})
        nid = str(uuid.uuid4())
        mdb.documents.insert_one({**src, "id": nid, "entity_id": NOARUBA_CLIENT_ID, "created_by": "TEST_nobody",
                                  "aruba_commessa_id": aruba_commessa_id, "filename": "TEST_sim.txt",
                                  "created_at": datetime.now(timezone.utc)})
        STATE["inserted"].append(nid)
        return nid

    def test_download_via_saved_aruba_commessa_id(self, uploaded, admin):
        nid = self._insert(uploaded, FASTWEB_ID)
        r = requests.get(f"{API}/documents/{nid}/download", headers=admin, timeout=150)
        assert r.status_code == 200, r.text
        assert r.content == uploaded[0]["content"]

    def test_download_cloud_path_only_no_config(self, uploaded, admin):
        nid = self._insert(uploaded, None)
        r = requests.get(f"{API}/documents/{nid}/download", headers=admin, timeout=150)
        # no commessa config + no global config -> credentials unknown
        print("cloud_path-only, no config:", r.status_code, r.text[:200])
        assert r.status_code in (200, 503)

    def test_bo_other_commessa_403(self, uploaded, bo):
        nid = self._insert(uploaded, FASTWEB_ID)
        r = requests.get(f"{API}/documents/{nid}/view", headers=bo)
        assert r.status_code == 403


class TestRBAC:
    def test_bo_fastweb_can_view_download(self, uploaded, bo):
        d = uploaded[0]
        for tpl in ("/documents/{}/view", "/documents/{}/download", "/documents/download/{}"):
            r = requests.get(API + tpl.format(d["id"]), headers=bo, timeout=150)
            assert r.status_code == 200, f"{tpl}: {r.status_code} {r.text}"
            assert r.content == d["content"]

    def test_segnalatore_blocked(self, uploaded, segn):
        r = requests.get(f"{API}/documents/{uploaded[0]['id']}/download", headers=segn)
        assert r.status_code == 403

    def test_visualizzatore_blocked(self, uploaded, visual):
        r = requests.get(f"{API}/documents/{uploaded[0]['id']}/view", headers=visual)
        assert r.status_code == 403

    def test_not_found_404(self, admin):
        r = requests.get(f"{API}/documents/{uuid.uuid4()}/view", headers=admin)
        assert r.status_code == 404

    def test_unauthenticated(self, uploaded):
        r = requests.get(f"{API}/documents/{uploaded[0]['id']}/view")
        assert r.status_code in (401, 403)


class TestSegnalazioniRegression:
    def test_segn_doc_upload_download(self, segn, bo, admin):
        r = requests.post(f"{API}/segnalazioni", headers=segn, json={
            "nome": "TEST_Doc", "cognome": "TEST_Reg", "telefono": "3330000001", "note": "pytest"})
        assert r.status_code == 200, r.text
        sid = r.json()["id"]
        STATE["segn"].append(sid)
        a = requests.put(f"{API}/segnalazioni/{sid}/assegnazione", headers=admin,
                         json={"commessa_id": FASTWEB_ID, "servizio_id": TLS_ID})
        assert a.status_code == 200, a.text
        u = requests.post(f"{API}/segnalazioni/{sid}/documents", headers=segn,
                          files={"file": ("TEST prova è.txt", b"TEST_segn", "text/plain")}, timeout=150)
        assert u.status_code == 200, u.text
        doc = u.json()
        d = requests.get(f"{API}/segnalazioni/{sid}/documents/{doc['id']}/download", headers=bo, timeout=150)
        assert d.status_code == 200, d.text
        assert d.content == b"TEST_segn"

    def test_segn_doc_non_latin1_name(self, segn, bo):
        sid = STATE["segn"][0]
        u = requests.post(f"{API}/segnalazioni/{sid}/documents", headers=segn,
                          files={"file": ("TEST l’ok.txt", b"TEST_q", "text/plain")}, timeout=150)
        assert u.status_code == 200, u.text
        d = requests.get(f"{API}/segnalazioni/{sid}/documents/{u.json()['id']}/download", headers=bo, timeout=150)
        assert d.status_code == 200, f"non-latin1 filename download: {d.status_code} {d.text[:200]}"
