# Regression tests for perf work: Mongo indexes, optimized clienti search, filter-options distinct, RBAC
import os
import time
import uuid
import subprocess
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
FASTWEB = "4cb70f28-6278-4d0f-b2b7-65f2b783f3f1"
PHONE = "3924929241"


def _login(username, password):
    r = requests.post(f"{API}/auth/login", json={"username": username, "password": password}, timeout=30)
    if r.status_code != 200:
        pytest.skip(f"login {username} failed: {r.status_code}")
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {r.json()['access_token']}"})
    s.user = r.json()["user"]
    return s


@pytest.fixture(scope="module")
def admin():
    return _login("admin", "admin123")


@pytest.fixture(scope="module")
def bo():
    return _login("bo_segn_test", "test12345")


@pytest.fixture(scope="module")
def test_users(admin):
    """Create TEST_ non-admin users (store / area manager / bo sub agenzia) and delete them afterwards."""
    created = {}
    specs = {
        "store": {"role": "responsabile_store", "sub_agenzia_id": "9b0b8890-81f6-4cdf-859e-48a8ae6e9856",
                  "commesse_autorizzate": ["72d1a8da-10cb-4fa7-85fe-1f26ac9a9690"]},
        "area": {"role": "area_manager", "commesse_autorizzate": [FASTWEB]},
        "bosub": {"role": "backoffice_sub_agenzia", "sub_agenzia_id": "7c70d4b5-4be0-4707-8bca-dfe84a0b9dee",
                  "commesse_autorizzate": [FASTWEB]},
    }
    for key, spec in specs.items():
        uname = f"TEST_perf_{key}_{uuid.uuid4().hex[:6]}"
        payload = {"username": uname, "email": f"{uname.lower()}@example.com", "password": "Test12345!", **spec}
        r = admin.post(f"{API}/users", json=payload, timeout=30)
        if r.status_code in (200, 201):
            created[key] = (r.json()["id"], uname)
        else:
            print(f"create {key} failed {r.status_code} {r.text[:200]}")
    yield created
    for uid, _ in created.values():
        admin.delete(f"{API}/users/{uid}", timeout=30)


def _search(s, term, page_size=100):
    r = s.get(f"{API}/clienti", params={"search": term, "page_size": page_size}, timeout=60)
    assert r.status_code == 200, r.text[:300]
    return r.json()


# --- Search: admin ---
class TestAdminSearch:
    @pytest.mark.parametrize("term", [PHONE, "392492", "RSSMRA80", "rssmra",
                                      "alessandro.piervincenzi", "alessandro.piervincenzi@gmail.com",
                                      "Alessandro Piervincenzi", "Piervinc", "piervincenzi", "14885751"])
    def test_search_finds(self, admin, term):
        d = _search(admin, term)
        assert d["total"] > 0, f"no results for {term}"

    def test_phone_results_match(self, admin):
        d = _search(admin, PHONE)
        assert all(PHONE in (c.get("telefono") or "") or PHONE in (c.get("partita_iva") or "") for c in d["clienti"])

    def test_cf_prefix_results_match(self, admin):
        d = _search(admin, "rssmra")
        assert all((c.get("codice_fiscale") or "").startswith("RSSMRA")
                   or "rssmra" in f"{c.get('nome')} {c.get('cognome')} {c.get('ragione_sociale')}".lower()
                   or (c.get("email") or "").startswith("rssmra") for c in d["clienti"])

    def test_email_full(self, admin):
        d = _search(admin, "alessandro.piervincenzi@gmail.com")
        assert d["total"] >= 1
        assert all(c["email"] == "alessandro.piervincenzi@gmail.com" for c in d["clienti"])

    def test_segmento_nome_present(self, admin):
        d = admin.get(f"{API}/clienti", params={"page_size": 50}, timeout=60).json()
        for c in d["clienti"]:
            assert "segmento_nome" in c
            if c.get("segmento"):
                assert c["segmento_nome"] and c["segmento_nome"] != "N/A"

    def test_no_results(self, admin):
        d = _search(admin, "ZZZNOEXIST_XYZ")
        assert d["total"] == 0


# --- Search: RBAC ---
class TestRBACSearch:
    def test_bo_commessa_phone_only_authorized(self, bo, admin):
        d = _search(bo, PHONE)
        assert d["total"] > 0
        assert all(c["commessa_id"] in bo.user["commesse_autorizzate"] for c in d["clienti"])
        assert d["total"] <= _search(admin, PHONE)["total"]

    def test_bo_commessa_cf_email(self, bo):
        assert _search(bo, "rssmra")["total"] > 0
        d = _search(bo, "alessandro.piervincenzi")
        assert all(c["commessa_id"] == FASTWEB for c in d["clienti"])

    def test_store_user_only_own(self, test_users):
        if "store" not in test_users:
            pytest.skip("store user not created")
        s = _login(test_users["store"][1], "Test12345!")
        d = _search(s, PHONE)
        uid = test_users["store"][0]
        assert all(c.get("created_by") == uid or c.get("assigned_to") == uid for c in d["clienti"])

    def test_area_manager_search(self, test_users):
        if "area" not in test_users:
            pytest.skip("area user not created")
        s = _login(test_users["area"][1], "Test12345!")
        r = s.get(f"{API}/clienti", params={"search": PHONE}, timeout=60)
        assert r.status_code == 200, r.text[:300]

    def test_bosub_search_scoped(self, test_users):
        if "bosub" not in test_users:
            pytest.skip("bosub user not created")
        s = _login(test_users["bosub"][1], "Test12345!")
        d = _search(s, PHONE)
        assert all(c.get("sub_agenzia_id") == "7c70d4b5-4be0-4707-8bca-dfe84a0b9dee" for c in d["clienti"])


# --- filter-options ---
class TestFilterOptions:
    def _check(self, s):
        t0 = time.time()
        r = s.get(f"{API}/clienti/filter-options", timeout=60)
        el = time.time() - t0
        assert r.status_code == 200, r.text[:300]
        d = r.json()
        for k in ["users", "sub_agenzie", "tipologie_contratto", "status_values", "servizi", "commesse"]:
            assert k in d, f"missing {k}: keys={list(d.keys())}"
        assert el < 5, f"slow filter-options {el:.2f}s"
        return d

    def test_admin(self, admin):
        d = self._check(admin)
        assert len(d["users"]) > 0 and len(d["commesse"]) > 0

    def test_bo(self, bo):
        d = self._check(bo)
        assert all(c.get("value", c.get("id")) in bo.user["commesse_autorizzate"] for c in d["commesse"])

    def test_test_roles(self, test_users):
        for key, (uid, uname) in test_users.items():
            self._check(_login(uname, "Test12345!"))

    def test_no_query_iter_error_in_log(self, admin):
        admin.get(f"{API}/clienti/filter-options", timeout=60)
        out = subprocess.run("tail -n 400 /var/log/supervisor/backend.out.log /var/log/supervisor/backend.err.log",
                             shell=True, capture_output=True, text=True).stdout
        assert "'Query' object is not iterable" not in out


# --- export + search-entities ---
class TestExportAndEntities:
    def test_search_entities(self, admin, bo):
        for s in (admin, bo):
            r = s.get(f"{API}/search-entities", params={"entity_type": "clienti", "query": "rssmra"}, timeout=60)
            assert r.status_code == 200
            assert len(r.json()["results"]) > 0
        r = bo.get(f"{API}/search-entities", params={"entity_type": "clienti", "query": PHONE}, timeout=60)
        assert r.status_code == 200 and len(r.json()["results"]) > 0

    def test_search_entities_leads(self, admin):
        r = admin.get(f"{API}/search-entities", params={"entity_type": "leads", "query": "39"}, timeout=60)
        assert r.status_code == 200

    def test_export_with_search(self, admin):
        r = admin.get(f"{API}/clienti/export/excel", params={"search": PHONE}, timeout=120)
        assert r.status_code == 200, r.text[:300]
        ct = r.headers.get("content-type", "")
        if "json" in ct:
            print("export json:", r.json())
        else:
            assert len(r.content) > 1000

    def test_export_search_type_cf(self, bo):
        r = bo.get(f"{API}/clienti/export/excel", params={"search": "rssmra", "search_type": "codice_fiscale"}, timeout=120)
        assert r.status_code == 200, r.text[:300]


# --- regression: leads, qualifications, documents, display-name ---
class TestRegression:
    def test_leads(self, admin, bo):
        for s in (admin, bo):
            r = s.get(f"{API}/leads", timeout=60)
            assert r.status_code == 200, r.text[:300]

    def test_lead_qualification_active(self, admin, bo):
        for s in (admin, bo):
            r = s.get(f"{API}/lead-qualification/active", timeout=60)
            assert r.status_code in (200, 403), r.text[:300]
            print("qual", s.user["username"], r.status_code)

    def test_lead_qualification_analytics(self, admin):
        r = admin.get(f"{API}/lead-qualification/analytics", timeout=60)
        assert r.status_code == 200, r.text[:300]

    def test_documents(self, admin, bo):
        for s in (admin, bo):
            for dt in ("clienti", "lead"):
                r = s.get(f"{API}/documents", params={"document_type": dt}, timeout=60)
                assert r.status_code in (200, 403), f"{s.user['username']} {dt} {r.status_code} {r.text[:300]}"
                print("docs", s.user["username"], dt, r.status_code, len(r.json()) if r.status_code == 200 else "")

    def test_display_name(self, admin, bo):
        r = admin.get(f"{API}/users/display-name/{bo.user['id']}", timeout=30)
        assert r.status_code == 200
        assert r.json()["username"] == "bo_segn_test"
        r2 = bo.get(f"{API}/users/display-name/{admin.user['id']}", timeout=30)
        assert r2.json()["username"] == "admin"
