# Iteration 39: /view is Aruba-only (X-Aruba-Path header, CORS expose), gridfs pending -> sync on view,
# gridfs non-pending -> 409, Aruba unreachable -> 409, /download unchanged, sync_pending_documents via _sync_one.
import os
import uuid
from datetime import datetime, timezone
from urllib.parse import unquote

import gridfs
import pytest
import requests
from pymongo import MongoClient
from dotenv import dotenv_values

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
CLIENT_ID = "547ba636-3d47-49b3-8803-8547053099a2"
_env = dotenv_values("/app/backend/.env")
mdb = MongoClient(_env["MONGO_URL"])[_env["DB_NAME"]]
fsb = gridfs.GridFSBucket(mdb, bucket_name="documents_fallback")

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6300010000000500010d0a2db40000000049454e44ae426082")
TXT = b"TEST_ hello aruba it39"
ST = {"docs": [], "gridfs": [], "commesse": []}


@pytest.fixture(scope="module")
def admin():
    r = requests.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"})
    if r.status_code != 200:
        pytest.skip("admin login failed")
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module", autouse=True)
def cleanup(admin):
    yield
    for i in ST["docs"]:
        mdb.documents.delete_one({"id": i})
    for g in ST["gridfs"]:
        try:
            fsb.delete(g)
        except Exception:
            pass
    for c in ST["commesse"]:
        mdb.commesse.delete_one({"id": c})


def _insert_gridfs_doc(name, content, mime, pending, commessa_id=None):
    gid = fsb.upload_from_stream(name, content)
    ST["gridfs"].append(gid)
    did = str(uuid.uuid4())
    doc = {"id": did, "entity_type": "clienti", "entity_id": CLIENT_ID, "filename": name, "file_type": mime,
           "file_size": len(content), "storage_type": "gridfs", "gridfs_id": gid, "aruba_sync_pending": pending,
           "created_by": "admin", "created_at": datetime.now(timezone.utc)}
    if commessa_id:
        doc["aruba_commessa_id"] = commessa_id
    mdb.documents.insert_one(doc)
    ST["docs"].append(did)
    return did


def _upload(admin, name, content, mime):
    r = requests.post(f"{API}/documents/upload", headers=admin,
                      data={"entity_type": "clienti", "entity_id": CLIENT_ID, "uploaded_by": "admin"},
                      files={"file": (name, content, mime)}, timeout=150)
    assert r.status_code == 200, r.text[:300]
    did = r.json()["document_id"]
    ST["docs"].append(did)
    return did


def test_view_aruba_doc_headers_and_cors(admin):
    did = _upload(admin, "TEST_it39_view.png", PNG, "image/png")
    d = mdb.documents.find_one({"id": did}, {"_id": 0, "storage_type": 1, "cloud_path": 1})
    print("stored", d)
    assert d["storage_type"] == "nextcloud"
    r = requests.get(f"{API}/documents/{did}/view", headers={**admin, "Origin": BASE_URL}, timeout=60)
    assert r.status_code == 200, r.text[:200]
    assert r.content == PNG
    assert r.headers["content-disposition"].startswith("inline")
    path = unquote(r.headers["x-aruba-path"])
    print("aruba path", path)
    assert path.startswith("/FASTWEB/") and path.endswith(".png")
    assert "x-aruba-path" in r.headers.get("access-control-expose-headers", "").lower()
    # download still attachment
    r2 = requests.get(f"{API}/documents/{did}/download", headers=admin, timeout=60)
    assert r2.status_code == 200 and r2.content == PNG
    assert r2.headers["content-disposition"].startswith("attachment")


def test_view_gridfs_not_pending_409(admin):
    did = _insert_gridfs_doc("TEST_it39_nopending.txt", TXT, "text/plain", pending=False)
    r = requests.get(f"{API}/documents/{did}/view", headers=admin, timeout=60)
    assert r.status_code == 409, r.text[:200]
    assert "non è ancora presente su Aruba Drive" in r.json()["detail"]


def test_download_gridfs_fallback_works(admin):
    did = _insert_gridfs_doc("TEST_it39_dl.txt", TXT, "text/plain", pending=False)
    r = requests.get(f"{API}/documents/{did}/download", headers=admin, timeout=60)
    assert r.status_code == 200, f"{r.status_code} {r.text[:200]}"
    assert r.content == TXT
    assert r.headers["content-disposition"].startswith("attachment")


def test_view_gridfs_pending_aruba_unreachable_409(admin):
    cid = f"TEST_it39_{uuid.uuid4().hex[:8]}"
    mdb.commesse.insert_one({"id": cid, "nome": "TEST_badaruba", "aruba_drive_config": {
        "enabled": True, "url": "https://invalid-host-it39.example.invalid", "username": "x", "password": "y",
        "root_folder_path": "TESTBAD"}})
    ST["commesse"].append(cid)
    did = _insert_gridfs_doc("TEST_it39_bad.txt", TXT, "text/plain", pending=True, commessa_id=cid)
    r = requests.get(f"{API}/documents/{did}/view", headers=admin, timeout=90)
    assert r.status_code == 409, r.text[:200]
    d = mdb.documents.find_one({"id": did})
    assert d["storage_type"] == "gridfs" and d["aruba_sync_pending"] is True
    mdb.documents.update_one({"id": did}, {"$set": {"aruba_sync_pending": False}})  # isolate bg-sync test


def test_view_gridfs_pending_syncs_to_aruba(admin):
    did = _insert_gridfs_doc(f"TEST_it39_sync_{uuid.uuid4().hex[:6]}.txt", TXT, "text/plain", pending=True)
    r = requests.get(f"{API}/documents/{did}/view", headers=admin, timeout=120)
    assert r.status_code == 200, f"{r.status_code} {r.text[:200]}"
    assert r.content == TXT
    assert r.headers["content-disposition"].startswith("inline")
    assert unquote(r.headers["x-aruba-path"]).startswith("/FASTWEB/")
    d = mdb.documents.find_one({"id": did}, {"_id": 0})
    assert d["storage_type"] == "nextcloud" and d["aruba_sync_pending"] is False and "gridfs_id" not in d


def test_sync_pending_endpoint(admin):
    did = _insert_gridfs_doc(f"TEST_it39_bg_{uuid.uuid4().hex[:6]}.txt", TXT, "text/plain", pending=True)
    r = requests.post(f"{API}/documents/sync-pending", headers=admin, timeout=200)
    assert r.status_code == 200, r.text[:200]
    print("sync result", r.json())
    d = mdb.documents.find_one({"id": did}, {"_id": 0})
    assert d["storage_type"] == "nextcloud" and d["aruba_sync_pending"] is False
    r2 = requests.get(f"{API}/documents/{did}/view", headers=admin, timeout=60)
    assert r2.status_code == 200 and r2.content == TXT
