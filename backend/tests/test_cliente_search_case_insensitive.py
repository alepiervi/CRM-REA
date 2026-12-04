# Case-insensitive clienti search: list (all + per search_type), RBAC user, export, search-entities
import io
import os
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
PIER_ID = "8aed1232-c18e-4444-844d-2a2cf21ae282"


def _login(u, p):
    r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}, timeout=30)
    if r.status_code != 200:
        pytest.skip(f"login {u} failed")
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {r.json()['access_token']}"})
    return s


@pytest.fixture(scope="module")
def admin():
    return _login("admin", "admin123")


@pytest.fixture(scope="module")
def bo():
    return _login("bo_segn_test", "test12345")


def _ids(s, term, stype=None):
    p = {"search": term, "page_size": 200}
    if stype:
        p["search_type"] = stype
    r = s.get(f"{API}/clienti", params=p, timeout=60)
    assert r.status_code == 200, r.text[:300]
    d = r.json()
    return d["total"], {c["id"] for c in d["clienti"]}


VARIANTS = [
    ("piervincenzi", "PIERVINCENZI", "PierVincenzi"),
    ("alessandro piervincenzi", "ALESSANDRO PIERVINCENZI", "Alessandro PIERvincenzi"),
    ("weprofit", "WEPROFIT SRL", "WeProfit Srl"),
    ("bncmra80", "BNCMRA80", "BncMra80"),
    ("alessandro.pier", "ALESSANDRO.PIER", "Alessandro.Pier"),
    ("giuseppebismara", "GIUSEPPEBISMARA", "GiuseppeBismara@Gmail"),
    ("8aed1232", "8AED1232", "8aEd1232"),
]


class TestAllFieldsCase:
    @pytest.mark.parametrize("variants", VARIANTS, ids=[v[0] for v in VARIANTS])
    def test_admin_same_results(self, admin, variants):
        results = [_ids(admin, v) for v in variants]
        assert results[0][0] > 0, f"no results for {variants[0]}"
        for (t, ids), v in zip(results, variants):
            assert ids == results[0][1], f"{v} differs: {t} vs {results[0][0]}"


TYPED = [
    ("cognome", ("piervincenzi", "PIERVINCENZI", "PIERvincenzi")),
    ("codice_fiscale", ("bncmra80", "BNCMRA80", "bNcMrA")),
    ("email", ("alessandro.pier", "ALESSANDRO.PIER", "GIUSEPPEBISMARA@GMAIL.COM")),
    ("id", ("8aed1232", "8AED1232", "8AeD")),
    ("partita_iva", ("14885751", "14885751", "1488")),
    ("telefono", ("3924929241", "392 492 9241", "392492")),
]


class TestSearchTypeCase:
    @pytest.mark.parametrize("stype,variants", TYPED, ids=[t[0] for t in TYPED])
    def test_typed_case(self, admin, stype, variants):
        base_t, base = _ids(admin, variants[0], stype)
        assert base_t > 0
        for v in variants[1:2]:
            assert _ids(admin, v, stype)[1] == base, f"{stype}:{v}"
        assert _ids(admin, variants[2], stype)[0] > 0

    def test_search_type_honoured(self, admin):
        # 'piervincenzi' via cognome only must not match clients where it's only in nome/email
        t_all, _ = _ids(admin, "piervincenzi", "all")
        t_cog, ids_cog = _ids(admin, "piervincenzi", "cognome")
        t_cf, _ = _ids(admin, "piervincenzi", "codice_fiscale")
        assert t_cf == 0
        assert t_cog <= t_all
        r = admin.get(f"{API}/clienti", params={"search": "piervincenzi", "search_type": "cognome", "page_size": 200}).json()
        assert all("piervincenzi" in (c.get("cognome") or "").lower() for c in r["clienti"])

    def test_cognome_does_not_match_nome(self, admin):
        # "alessandro" is in nome, not cognome
        t_all, _ = _ids(admin, "ALESSANDRO", "all")
        t_cog, _ = _ids(admin, "ALESSANDRO", "cognome")
        assert t_all > 0 and t_cog < t_all


class TestRBACCase:
    @pytest.mark.parametrize("variants", [VARIANTS[0], VARIANTS[3], VARIANTS[1]], ids=["cog", "cf", "full"])
    def test_bo_same_results(self, bo, admin, variants):
        res = [_ids(bo, v) for v in variants]
        assert res[0][0] > 0
        for (_, ids), v in zip(res, variants):
            assert ids == res[0][1], v
        # scope: bo subset of admin
        assert res[0][1] <= _ids(admin, variants[0])[1] or res[0][0] > 200


class TestExportAndEntitiesCase:
    def test_search_entities_case(self, admin, bo):
        for s in (admin, bo):
            out = []
            for q in ("piervincenzi", "PIERVINCENZI", "bncmra80", "BNCMRA80"):
                r = s.get(f"{API}/search-entities", params={"entity_type": "clienti", "query": q}, timeout=60)
                assert r.status_code == 200
                out.append({x.get("id") for x in r.json()["results"]})
            assert out[0] and out[0] == out[1]
            assert out[2] and out[2] == out[3]

    def _rows(self, s, params):
        r = s.get(f"{API}/clienti/export/excel", params=params, timeout=120)
        assert r.status_code == 200, r.text[:300]
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(r.content), read_only=True)
        return wb.active.max_row

    def test_export_case(self, admin):
        a = self._rows(admin, {"search": "piervincenzi"})
        b = self._rows(admin, {"search": "PIERVINCENZI"})
        c = self._rows(admin, {"search": "BNCMRA80", "search_type": "codice_fiscale"})
        d = self._rows(admin, {"search": "bncmra80", "search_type": "codice_fiscale"})
        assert a == b and a > 1
        assert c == d and c > 1

    def test_export_async_job_case(self, admin):
        sizes = []
        for q in ("piervincenzi", "PIERVINCENZI"):
            r = admin.post(f"{API}/clienti/export/excel/start", params={"search": q}, timeout=60)
            assert r.status_code == 200, r.text[:200]
            jid = r.json()["job_id"]
            for _ in range(60):
                st = admin.get(f"{API}/clienti/export/excel/status/{jid}").json()
                if st["status"] != "processing":
                    break
                time.sleep(1)
            assert st["ready"], st
            dl = admin.get(f"{API}/clienti/export/excel/download/{jid}", timeout=60)
            import openpyxl
            sizes.append(openpyxl.load_workbook(io.BytesIO(dl.content), read_only=True).active.max_row)
        assert sizes[0] == sizes[1] and sizes[0] > 1
