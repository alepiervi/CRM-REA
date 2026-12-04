"""Condizioni di ricerca clienti ottimizzate per indici.

Codice fiscale, telefono, P.IVA ed email usano match per prefisso (regex ancorata, case-insensitive,
risolta tramite indice). Solo nome/cognome/ragione sociale restano "contiene" case-insensitive.
"""
import re

NAME_FIELDS = ["nome", "cognome", "ragione_sociale"]


def _prefix(field: str, value: str) -> dict:
    # Prefisso ancorato case-insensitive: maiuscole/minuscole indifferenti (es. "rssmra" trova "RSSMRA...")
    return {field: {"$regex": "^" + re.escape(value), "$options": "i"}}


def _contains_i(field: str, value: str) -> dict:
    return {field: {"$regex": re.escape(value), "$options": "i"}}


def email_conditions(t: str) -> list:
    # Prefisso ancorato case-insensitive (le email salvate possono avere maiuscole)
    return [_prefix("email", t)]


def phone_conditions(t: str) -> list:
    digits = re.sub(r"[\s.\-/()]", "", t)
    conds = [_prefix("telefono", digits)]
    if not digits.startswith("+"):
        conds += [_prefix("telefono", "+39" + digits), _prefix("telefono", "+39 " + digits)]
    return conds


def piva_conditions(t: str) -> list:
    return [_prefix("partita_iva", re.sub(r"\s", "", t))]


def cf_conditions(t: str) -> list:
    return [_prefix("codice_fiscale", t)]


def token_condition(tok: str) -> dict:
    t = tok.strip()
    if "@" in t:
        return {"$or": email_conditions(t)}
    compact = re.sub(r"[\s.\-/()]", "", t)
    if re.fullmatch(r"\+?\d{3,}", compact):
        return {"$or": phone_conditions(t) + piva_conditions(compact)}
    conds = [_contains_i(f, t) for f in NAME_FIELDS] + email_conditions(t)
    if re.fullmatch(r"[A-Za-z0-9]{3,16}", t):
        conds += cf_conditions(t)
    return {"$or": conds}


def search_condition(term: str) -> dict:
    """Ogni parola deve trovare almeno un campo (es. "Mario Rossi")."""
    tokens = [t for t in term.split() if t]
    compact = re.sub(r"[\s.\-/()]", "", term)
    if len(tokens) <= 1 or re.fullmatch(r"\+?\d{3,}", compact):
        return token_condition(term)
    return {"$and": [token_condition(t) for t in tokens]}


def search_by_type(search_type: str, value: str) -> dict:
    v = value.strip()
    if search_type == "id":
        return _prefix("id", v)
    if search_type == "cognome":
        return _contains_i("cognome", v)
    if search_type == "codice_fiscale":
        return {"$or": cf_conditions(v)}
    if search_type == "partita_iva":
        return {"$or": piva_conditions(v)}
    if search_type == "telefono":
        return {"$or": phone_conditions(v)}
    if search_type == "email":
        return {"$or": email_conditions(v)}
    cond = search_condition(v)
    return {"$or": [cond, _prefix("id", v)]}
