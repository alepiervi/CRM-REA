import requests, os, json
B = "https://crm-workflow-advance.preview.emergentagent.com/api"
t = requests.post(f"{B}/auth/login", json={"username": "admin", "password": "admin123"}).json()["access_token"]
H = {"Authorization": f"Bearer {t}"}
subs = requests.get(f"{B}/cascade/sub-agenzie", headers=H).json()
for s in subs:
    print("SUB", s["id"], s["nome"])
    cms = requests.get(f"{B}/cascade/commesse-by-subagenzia/{s['id']}", headers=H).json()
    for c in cms:
        if not any(k in c["nome"].lower() for k in ["vodafone", "fastweb", "ho", "union", "telepass"]):
            pass
        print("  COM", c["id"], c["nome"])
        sv = requests.get(f"{B}/cascade/servizi-by-sub-agenzia/{s['id']}?commessa_id={c['id']}", headers=H).json()
        for v in sv if isinstance(sv, list) else []:
            tps = requests.get(f"{B}/cascade/tipologie-by-servizio/{v['id']}?sub_agenzia_id={s['id']}", headers=H).json()
            names = [x.get("nome") for x in tps] if isinstance(tps, list) else tps
            print("    SRV", v["id"], v["nome"], names)
