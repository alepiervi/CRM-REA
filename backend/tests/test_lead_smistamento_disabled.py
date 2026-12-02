# Regression: unit auto_assign_enabled (Smistamento) OFF -> leads stay UNASSIGNED on every entry point;
# ON -> province-based auto-assignment still works.
import os
import time
import uuid
import pytest
import requests
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv('/app/frontend/.env')
load_dotenv('/app/backend/.env')
BASE_URL = os.environ.get('REACT_APP_BACKEND_URL').rstrip('/')
API = f"{BASE_URL}/api"
mdb = MongoClient(os.environ['MONGO_URL'])[os.environ['DB_NAME']]

UNIT_OFF = "ddeec35a-489c-4004-bfa2-7e7fc61892d7"  # 'test ' unit, auto_assign_enabled=False
SUFFIX = uuid.uuid4().hex[:6]

created_leads = []
created_users = []
created_units = []


@pytest.fixture(scope="module")
def s():
    sess = requests.Session()
    r = sess.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"})
    if r.status_code != 200:
        pytest.skip(f"login failed {r.status_code}")
    sess.headers.update({"Authorization": f"Bearer {r.json()['access_token']}"})
    yield sess
    # cleanup only what we created
    for lid in created_leads:
        sess.delete(f"{API}/leads/{lid}")
        sess.delete(f"{API}/leads-cestino/{lid}/elimina-definitivo")
        mdb.leads.delete_one({"id": lid, "nome": {"$regex": "^TEST_"}})
    for uid in created_users:
        sess.delete(f"{API}/users/{uid}")
    for unid in created_units:
        r = sess.delete(f"{API}/units/{unid}")
        if r.status_code not in (200, 204):
            mdb.units.delete_one({"id": unid, "nome": {"$regex": "^TEST_"}})


def _db_lead(lid):
    for _ in range(5):
        d = mdb.leads.find_one({"id": lid}, {"_id": 0})
        if d:
            return d
        time.sleep(0.5)
    return None


def _phone():
    return "+39000" + uuid.uuid4().hex[:7].translate(str.maketrans("abcdef", "123456"))


def _latest_lead_by_nome(nome):
    time.sleep(1)
    d = mdb.leads.find_one({"nome": nome}, {"_id": 0}, sort=[("created_at", -1)])
    return d


# --- Precondition: unit OFF has referente + agente (old code would have assigned) ---
def test_unit_off_preconditions():
    unit = mdb.units.find_one({"id": UNIT_OFF})
    assert unit and unit.get("auto_assign_enabled") is False
    users = list(mdb.users.find({"is_active": True, "$or": [{"unit_id": UNIT_OFF}, {"unit_autorizzate": UNIT_OFF}],
                                 "role": {"$in": ["referente", "agente"]}}))
    roles = {u["role"] for u in users}
    assert "referente" in roles and "agente" in roles


# --- POST /api/leads ---
def test_create_lead_unit_off_unassigned(s):
    nome = f"TEST_create_{SUFFIX}"
    r = s.post(f"{API}/leads", json={"nome": nome, "cognome": "X", "telefono": _phone(),
                                     "email": f"test_{SUFFIX}@example.com", "provincia": "Milano", "unit_id": UNIT_OFF})
    assert r.status_code == 200, r.text
    data = r.json()
    created_leads.append(data["id"])
    assert data.get("assigned_agent_id") is None
    d = _db_lead(data["id"])
    assert d and d.get("assigned_agent_id") is None and d.get("unit_id") == UNIT_OFF


# --- POST /api/webhook/{unit_id} ---
def test_post_webhook_unit_off(s):
    nome = f"TEST_whpost_{SUFFIX}"
    r = requests.post(f"{API}/webhook/{UNIT_OFF}", json={"nome": nome, "cognome": "X", "telefono": _phone(),
                                                          "provincia": "Milano"})
    assert r.status_code == 200, r.text
    data = r.json()
    created_leads.append(data["lead_id"])
    assert data.get("assigned_agent_id") is None
    d = _db_lead(data["lead_id"])
    assert d and d.get("assigned_agent_id") is None


# --- GET /api/webhook/{unit_id} ---
def test_get_webhook_unit_off(s):
    nome = f"TEST_whget_{SUFFIX}"
    r = requests.get(f"{API}/webhook/{UNIT_OFF}", params={"nome": nome, "cognome": "X", "telefono": _phone(),
                                                           "provincia": "Milano"})
    assert r.status_code == 200, r.text
    data = r.json()
    lid = data.get("lead_id")
    assert lid
    created_leads.append(lid)
    assert data.get("assigned_agent_id") is None
    d = _db_lead(lid)
    assert d and d.get("assigned_agent_id") is None


# --- GET /api/webhook/lead?unit_id= ---
def test_get_webhook_lead_unit_off(s):
    nome = f"TEST_whlead_get_{SUFFIX}"
    r = requests.get(f"{API}/webhook/lead", params={"nome": nome, "cognome": "X", "telefono": _phone(),
                                                     "provincia": "Milano", "unit_id": UNIT_OFF})
    assert r.status_code == 200, r.text
    data = r.json()
    lid = data.get("lead_id") or (data.get("lead") or {}).get("id")
    d = _db_lead(lid) if lid else _latest_lead_by_nome(nome)
    assert d, f"lead not found, resp={data}"
    created_leads.append(d["id"])
    assert d.get("assigned_agent_id") is None
    assert d.get("unit_id") == UNIT_OFF


# --- POST /api/webhook/lead ---
def test_post_webhook_lead_unit_off(s):
    nome = f"TEST_whlead_post_{SUFFIX}"
    r = requests.post(f"{API}/webhook/lead", json={"nome": nome, "cognome": "X", "telefono": _phone(),
                                                    "provincia": "MI", "unit_id": UNIT_OFF})
    assert r.status_code == 200, r.text
    data = r.json()
    lid = data.get("lead_id") or data.get("id") or (data.get("lead") or {}).get("id")
    d = _db_lead(lid) if lid else _latest_lead_by_nome(nome)
    assert d, f"lead not found, resp={data}"
    created_leads.append(d["id"])
    assert d.get("assigned_agent_id") is None


# --- POST /api/webhook/lead with gruppo name ---
def test_post_webhook_lead_gruppo_name_unit_off(s):
    nome = f"TEST_whlead_gruppo_{SUFFIX}"
    r = requests.post(f"{API}/webhook/lead", json={"nome": nome, "cognome": "X", "telefono": _phone(),
                                                    "provincia": "MI", "gruppo": "test "})
    assert r.status_code == 200, r.text
    d = _latest_lead_by_nome(nome)
    assert d
    created_leads.append(d["id"])
    assert d.get("unit_id") == UNIT_OFF
    assert d.get("assigned_agent_id") is None


# --- PUT /api/leads/{id} esito -> Lead Interessato on unit OFF ---
def test_status_change_unit_off_stays_unassigned(s):
    lid = created_leads[0]
    r = s.put(f"{API}/leads/{lid}", json={"esito": "Lead Interessato"})
    assert r.status_code == 200, r.text
    assert r.json().get("assigned_agent_id") is None
    d = _db_lead(lid)
    assert d.get("esito") == "Lead Interessato"
    assert d.get("assigned_agent_id") is None


# --- Regression: TEST unit with auto_assign ON still assigns by province ---
@pytest.fixture(scope="module")
def unit_on(s):
    r = s.post(f"{API}/units", json={"nome": f"TEST_unit_on_{SUFFIX}", "auto_assign_enabled": True,
                                     "commesse_autorizzate": ["17ee548d-955e-4fb1-a1ce-aa2637c4176f"]})
    assert r.status_code == 200, r.text
    unit_id = r.json()["id"]
    created_units.append(unit_id)
    r = s.post(f"{API}/users", json={"username": f"TEST_agent_{SUFFIX}", "email": f"test_agent_{SUFFIX}@example.com",
                                     "password": "Test12345!", "role": "agente", "unit_id": unit_id,
                                     "provinces": ["Milano"]})
    assert r.status_code == 200, r.text
    agent_id = r.json()["id"]
    created_users.append(agent_id)
    return unit_id, agent_id


def test_unit_on_status_change_assigns_by_province(s, unit_on):
    unit_id, agent_id = unit_on
    r = s.post(f"{API}/leads", json={"nome": f"TEST_on_{SUFFIX}", "cognome": "X", "telefono": _phone(),
                                     "provincia": "Milano", "unit_id": unit_id})
    assert r.status_code == 200, r.text
    lid = r.json()["id"]
    created_leads.append(lid)
    assert r.json().get("assigned_agent_id") is None  # assigned only on Lead Interessato
    r = s.put(f"{API}/leads/{lid}", json={"esito": "Lead Interessato"})
    assert r.status_code == 200, r.text
    d = _db_lead(lid)
    assert d.get("assigned_agent_id") == agent_id


def test_unit_on_webhook_with_provincia_assigns(s, unit_on):
    unit_id, agent_id = unit_on
    r = requests.post(f"{API}/webhook/{unit_id}", json={"nome": f"TEST_on_wh_{SUFFIX}", "cognome": "X",
                                                         "telefono": _phone(), "provincia": "Milano"})
    assert r.status_code == 200, r.text
    data = r.json()
    created_leads.append(data["lead_id"])
    assert data.get("assigned_agent_id") == agent_id
    d = _db_lead(data["lead_id"])
    assert d.get("assigned_agent_id") == agent_id
