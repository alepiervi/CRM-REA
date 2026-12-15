# Aruba Drive outage resilience: GridFS fallback on upload, view/download from GridFS,
# POST /api/documents/sync-pending (admin), 404 vs 503 on Aruba download, RBAC on list/delete.
import os
import time
import uuid
from datetime import datetime, timezone

import pytest
import requests
from pymongo import MongoClient
from dotenv import dotenv_values

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
FASTWEB_ID = "4cb70f28-6278-4d0f-b2b7-65f2b783f3f1"
FASTWEB_CLIENT = "547ba636-3d47-49b3-8803-8547053099a2"
NOARUBA_CLIENT_ID = "56981108-f991-4114-8aed-447f3c10ea08"

_env = dotenv_values("/app/backend/.env")
mdb = MongoClient(_env["MONGO_URL"])[_env["DB_NAME"]]

TAG = uuid.uuid4().hex[:6]
COMM_ID = f"TEST_comm_outage_{TAG}"
COMM_BAD_ID = f"TEST_comm_bad_{TAG}"
CLI_ID = f"TEST_cli_outage_{TAG}"
BAD_CFG = {"enabled": True, "url": "https://10.255.255.1", "username": "x", "password": "y",
           "root_folder_path": "TEST_OUTAGE"}
CONTENT = b"TEST_outage_bytes_" + TAG.encode()
FNAME = f"TEST_outage l’è #{TAG}.txt"
S = {"doc": None, "inserted": []}


def _login(u, p):
    r = requests.post(f"{API}/auth/login", json={"username": u, "password": p})
    if r.status_code != 200:
        pytest.skip(f"login failed {u}")
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def admin():
    return _login("admin", "admin123")


@pytest.fixture(scope="module")
def bo():
    return _login("bo_segn_test", "test12345")


@pytest.fixture(scope="module", autouse=True)
def setup_data():
    mdb.commesse.insert_one({"id": COMM_ID, "nome": f"TEST_Outage_{TAG}", "aruba_drive_config": dict(BAD_CFG)})
    mdb.commesse.insert_one({"id": COMM_BAD_ID, "nome": f"TEST_Bad_{TAG}", "aruba_drive_config": dict(BAD_CFG)})
    mdb.clienti.insert_one({"id": CLI_ID, "nome": "TEST_Out", "cognome": f"Age{TAG}", "telefono": "3330001111",
                            "commessa_id": COMM_ID, "created_at": datetime.now(timezone.utc)})
    yield
    for i in ([S["doc"]] if S["doc"] else []) + S["inserted"]:
        d = mdb.documents.find_one({"id": i})
        if d and d.get("gridfs_id"):
            mdb.documents_fallback.files.delete_one({"_id": d["gridfs_id"]})
            mdb.documents_fallback.chunks.delete_many({"files_id": d["gridfs_id"]})
        mdb.documents.delete_one({"id": i})
    mdb.commesse.delete_many({"id": {"$in": [COMM_ID, COMM_BAD_ID]}})
    mdb.clienti.delete_one({"id": CLI_ID})
    if not S["doc"]:
        for d in mdb.documents.find({"entity_id": CLI_ID}):
            if d.get("gridfs_id"):
                mdb.documents_fallback.files.delete_one({"_id": d["gridfs_id"]})
                mdb.documents_fallback.chunks.delete_many({"files_id": d["gridfs_id"]})
            mdb.documents.delete_one({"_id": d["_id"]})
    mdb.clienti_logs.delete_many({"cliente_id": CLI_ID})


class TestOutage:
    def test_upload_falls_back_to_gridfs(self, admin):
        t = time.time()
        r = requests.post(f"{API}/documents/upload", headers=admin,
                          data={"entity_type": "clienti", "entity_id": CLI_ID, "uploaded_by": "admin"},
                          files={"file": (FNAME, CONTENT, "text/plain")}, timeout=200)
        print(f"upload outage: {r.status_code} in {time.time()-t:.1f}s {r.text[:300]}")
        if r.status_code != 200:
            # ingress may cut the request at 60s while backend keeps going: find the saved record to continue
            for _ in range(30):
                d = mdb.documents.find_one({"entity_id": CLI_ID})
                if d:
                    S["doc"] = d["id"]
                    print(f"record saved by backend anyway after {time.time()-t:.1f}s (user saw {r.status_code})")
                    break
                time.sleep(2)
        assert r.status_code == 200, f"{r.status_code} after {time.time()-t:.1f}s"
        j = r.json()
        assert j["success"] is True and j["aruba_sync_pending"] is True
        assert "automaticamente" in j["message"]
        S["doc"] = j["document_id"]

    def test_list_shows_pending(self, admin):
        assert S["doc"]
        r = requests.get(f"{API}/documents/client/{CLI_ID}", headers=admin)
        assert r.status_code == 200
        d = {x["id"]: x for x in r.json()["documents"]}[S["doc"]]
        assert d["aruba_sync_pending"] is True and d["storage_type"] == "gridfs"
        assert d["original_filename"] == FNAME and d["file_size"] == len(CONTENT)
        assert d["aruba_folder"] == "TEST_OUTAGE"

    @pytest.mark.parametrize("tpl,kind", [("/documents/{}/view", "inline"), ("/documents/{}/download", "attachment"),
                                          ("/documents/download/{}", "attachment")])
    def test_gridfs_view_download(self, admin, tpl, kind):
        r = requests.get(API + tpl.format(S["doc"]), headers=admin, timeout=60)
        assert r.status_code == 200, r.text[:200]
        assert r.content == CONTENT
        assert r.headers["content-disposition"].startswith(kind)

    def test_sync_pending_non_admin_403(self, bo):
        r = requests.post(f"{API}/documents/sync-pending", headers=bo)
        assert r.status_code == 403

    def test_sync_pending_after_recovery(self, admin):
        real = mdb.commesse.find_one({"id": FASTWEB_ID})["aruba_drive_config"]
        mdb.commesse.update_one({"id": COMM_ID}, {"$set": {"aruba_drive_config": {**real, "root_folder_path": "FASTWEB"}}})
        t = time.time()
        r = requests.post(f"{API}/documents/sync-pending", headers=admin, timeout=280)
        print(f"sync: {r.status_code} in {time.time()-t:.1f}s {r.text}")
        assert r.status_code == 200
        assert r.json()["synced"] >= 1
        d = mdb.documents.find_one({"id": S["doc"]})
        print("after sync:", d.get("storage_type"), d.get("cloud_path"), d.get("aruba_sync_pending"), d.get("gridfs_id"))
        assert d["storage_type"] == "nextcloud" and d["aruba_sync_pending"] is False
        assert d["cloud_path"].startswith("/TEST_OUTAGE/") or d["cloud_path"].startswith("/FASTWEB/")
        assert "gridfs_id" not in d

    def test_download_after_sync(self, admin):
        r = requests.get(f"{API}/documents/{S['doc']}/download", headers=admin, timeout=150)
        assert r.status_code == 200, r.text[:200]
        assert r.content == CONTENT


class TestNotFoundVsUnreachable:
    def _insert(self, commessa_id, cloud_path, entity=FASTWEB_CLIENT):
        nid = f"TEST_doc_{uuid.uuid4().hex[:8]}"
        mdb.documents.insert_one({"id": nid, "entity_type": "clienti", "entity_id": entity, "filename": "TEST_x.txt",
                                  "original_filename": "TEST_x.txt", "storage_type": "nextcloud", "cloud_path": cloud_path,
                                  "aruba_commessa_id": commessa_id, "file_size": 3, "file_type": "text/plain",
                                  "created_by": "TEST_nobody", "created_at": datetime.now(timezone.utc)})
        S["inserted"].append(nid)
        return nid

    def test_missing_file_404(self, admin):
        nid = self._insert(FASTWEB_ID, f"/FASTWEB/TEST_does_not_exist_{TAG}.txt")
        r = requests.get(f"{API}/documents/{nid}/download", headers=admin, timeout=150)
        assert r.status_code == 404, f"{r.status_code} {r.text[:200]}"

    def test_unreachable_503(self, admin):
        nid = self._insert(COMM_BAD_ID, f"/TEST_OUTAGE/TEST_x_{TAG}.txt")
        t = time.time()
        r = requests.get(f"{API}/documents/{nid}/download", headers=admin, timeout=200)
        print(f"unreachable: {r.status_code} in {time.time()-t:.1f}s {r.text[:200]}")
        assert r.status_code == 503, f"{r.status_code} {r.text[:200]}"


class TestRBACListDelete:
    def test_bo_list_other_commessa_403(self, bo):
        r = requests.get(f"{API}/documents/client/{NOARUBA_CLIENT_ID}", headers=bo)
        assert r.status_code == 403, r.status_code

    def test_bo_list_fastweb_200(self, bo):
        r = requests.get(f"{API}/documents/client/{FASTWEB_CLIENT}", headers=bo)
        assert r.status_code == 200 and r.json()["success"] is True

    def test_admin_list_other_200(self, admin):
        r = requests.get(f"{API}/documents/client/{NOARUBA_CLIENT_ID}", headers=admin)
        assert r.status_code == 200

    def test_bo_delete_other_commessa_403_admin_ok(self, bo, admin):
        nid = TestNotFoundVsUnreachable()._insert(FASTWEB_ID, "/FASTWEB/TEST_rbac.txt", entity=NOARUBA_CLIENT_ID)
        r = requests.delete(f"{API}/documents/{nid}", headers=bo)
        assert r.status_code == 403, r.status_code
        assert mdb.documents.find_one({"id": nid}) is not None
        r = requests.delete(f"{API}/documents/{nid}", headers=admin)
        assert r.status_code == 200
        assert mdb.documents.find_one({"id": nid}) is None
