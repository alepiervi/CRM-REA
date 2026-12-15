# Document View fix: /view returns guessed content-type (pdf/png/docx) + inline disposition,
# missing Aruba file -> 404 "File non trovato su Aruba Drive", download still attachment.
import os
import uuid
from datetime import datetime, timezone

import pytest
import requests
from pymongo import MongoClient
from dotenv import dotenv_values

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
CLIENT_ID = "547ba636-3d47-49b3-8803-8547053099a2"
_env = dotenv_values("/app/backend/.env")
mdb = MongoClient(_env["MONGO_URL"])[_env["DB_NAME"]]

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6300010000000500010d0a2db40000000049454e44ae426082")
PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/MediaBox[0 0 200 200]/Parent 2 0 R>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"
DOCX = b"PK\x03\x04TEST_tiny_docx"
FILES = [("TEST_view_it38.pdf", PDF, "application/pdf"), ("TEST_view_it38.png", PNG, "image/png"),
         ("TEST_view_it38.docx", DOCX, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")]
STATE = {"docs": {}, "inserted": []}


@pytest.fixture(scope="module")
def admin():
    r = requests.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"})
    if r.status_code != 200:
        pytest.skip("admin login failed")
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module", autouse=True)
def cleanup(admin):
    yield
    for d in STATE["docs"].values():
        requests.delete(f"{API}/documents/{d}", headers=admin)
    for i in STATE["inserted"]:
        mdb.documents.delete_one({"id": i})


@pytest.fixture(scope="module")
def uploaded(admin):
    for name, content, _ in FILES:
        # upload as octet-stream to simulate browsers sending a generic type
        r = requests.post(f"{API}/documents/upload", headers=admin,
                          data={"entity_type": "clienti", "entity_id": CLIENT_ID, "uploaded_by": "admin"},
                          files={"file": (name, content, "application/octet-stream")}, timeout=150)
        assert r.status_code == 200, f"{name}: {r.status_code} {r.text[:200]}"
        STATE["docs"][name] = r.json()["document_id"]
    return STATE["docs"]


@pytest.mark.parametrize("name,content,mime", FILES)
def test_view_content_type_inline(admin, uploaded, name, content, mime):
    doc = mdb.documents.find_one({"id": uploaded[name]}, {"_id": 0, "file_type": 1, "storage_type": 1})
    print("stored", name, doc)
    r = requests.get(f"{API}/documents/{uploaded[name]}/view", headers=admin, timeout=60)
    assert r.status_code == 200, r.text[:200]
    assert r.content == content
    assert r.headers["content-type"].split(";")[0] == mime, r.headers["content-type"]
    assert r.headers["content-disposition"].startswith("inline")


def test_download_attachment(admin, uploaded):
    d = uploaded["TEST_view_it38.pdf"]
    r = requests.get(f"{API}/documents/{d}/download", headers=admin, timeout=60)
    assert r.status_code == 200
    assert r.content == PDF
    assert r.headers["content-disposition"].startswith("attachment")


def test_view_missing_on_aruba(admin, uploaded):
    src = mdb.documents.find_one({"id": uploaded["TEST_view_it38.pdf"]}, {"_id": 0})
    fake = dict(src)
    fake["id"] = str(uuid.uuid4())
    fake["filename"] = "TEST_missing_it38.pdf"
    folder = (src.get("cloud_path") or "/FASTWEB/x").strip("/").rsplit("/", 1)[0]
    fake["cloud_path"] = f"/{folder}/TEST_missing_{uuid.uuid4().hex}.pdf"
    fake["aruba_drive_path"] = fake["cloud_path"]
    fake["created_at"] = datetime.now(timezone.utc)
    mdb.documents.insert_one(fake)
    STATE["inserted"].append(fake["id"])
    STATE["missing_id"] = fake["id"]
    r = requests.get(f"{API}/documents/{fake['id']}/view", headers=admin, timeout=60)
    assert r.status_code == 404, r.text[:200]
    assert r.json()["detail"] == "File non trovato su Aruba Drive"
