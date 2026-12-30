"""Scelta admin delle commesse visibili nei Segnalatori."""
import os
import pytest
import requests
from dotenv import dotenv_values
from pymongo import MongoClient

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
ENV = dotenv_values("/app/backend/.env")
DB = MongoClient(ENV["MONGO_URL"])[ENV["DB_NAME"]]
KEY = {"key": "segnalazioni_commesse"}
FASTWEB = "4cb70f28-6278-4d0f-b2b7-65f2b783f3f1"
TLS = "cc0648c1-0df1-4530-8281-f4c940934916"
URL = f"{API}/segnalazioni/commesse-abilitate"


def login(u, p):
    d = requests.post(f"{API}/auth/login", json={"username": u, "password": p}).json()
    return {"Authorization": f"Bearer {d.get('access_token') or d.get('token')}"}


@pytest.fixture(scope="module")
def admin():
    return login("admin", "admin123")


@pytest.fixture(autouse=True)
def restore():
    prev = DB.settings.find_one(KEY)
    DB.settings.delete_one(KEY)
    yield
    DB.settings.delete_one(KEY)
    if prev:
        DB.settings.insert_one(prev)


def options(h):
    return requests.get(f"{API}/segnalazioni/options", headers=h).json()


def test_default_tutte_poi_solo_scelte(admin):
    o = options(admin)
    assert len(o["commesse"]) == len(o["commesse_tutte"]) > 1
    assert requests.put(URL, headers=admin, json={"commesse_ids": [FASTWEB]}).status_code == 200
    o2 = options(admin)
    assert [c["id"] for c in o2["commesse"]] == [FASTWEB]
    assert o2["commesse_tutte"] == o["commesse_tutte"]
    assert requests.put(URL, headers=admin, json={"commesse_ids": []}).status_code == 200
    bo = options(login("bo_segn_test", "test12345"))
    assert bo["commesse"] == [] and bo["commesse_tutte"] == []


@pytest.mark.parametrize("u", ["bo_segn_test", "segnalatore_test", "visualizzatore_test"])
def test_solo_admin(u):
    assert requests.put(URL, headers=login(u, "test12345"), json={"commesse_ids": []}).status_code == 403


def test_id_inesistente(admin):
    assert requests.put(URL, headers=admin, json={"commesse_ids": ["x"]}).status_code == 400


def test_assegnazione_rispetta_scelta(admin):
    sid = requests.post(f"{API}/segnalazioni", headers=admin,
                        json={"nome": "T", "cognome": "TEST_ABIL", "telefono": "3330000000"}).json()["id"]
    try:
        def assegna():
            return requests.put(f"{API}/segnalazioni/{sid}/assegnazione", headers=admin,
                                json={"commessa_id": FASTWEB, "servizio_id": TLS}).status_code
        requests.put(URL, headers=admin, json={"commesse_ids": []})
        assert assegna() == 400
        requests.put(URL, headers=admin, json={"commesse_ids": [FASTWEB]})
        assert assegna() == 200
        requests.put(URL, headers=admin, json={"commesse_ids": []})
        assert assegna() == 200
        assert requests.get(f"{API}/segnalazioni/{sid}", headers=admin).status_code == 200
    finally:
        DB.segnalazioni.delete_one({"id": sid})
