"""Indici MongoDB creati all'avvio (idempotenti: create_index non ricrea indici esistenti)."""
import logging

from pymongo import ASCENDING, DESCENDING

from database import db

logger = logging.getLogger(__name__)

INDEXES = {
    "clienti": [
        ([("created_at", DESCENDING)], {}),
        ([("commessa_id", ASCENDING), ("created_at", DESCENDING)], {}),
        ([("sub_agenzia_id", ASCENDING), ("created_at", DESCENDING)], {}),
        ([("assigned_to", ASCENDING)], {}),
        ([("created_by", ASCENDING)], {}),
        ([("servizio_id", ASCENDING)], {}),
        ([("status", ASCENDING)], {}),
        ([("codice_fiscale", ASCENDING)], {}),
        ([("telefono", ASCENDING)], {}),
        ([("partita_iva", ASCENDING)], {}),
        ([("email", ASCENDING)], {}),
    ],
    "clienti_logs": [([("cliente_id", ASCENDING), ("timestamp", DESCENDING)], {})],
    "users": [([("id", ASCENDING)], {}), ([("username", ASCENDING)], {}), ([("role", ASCENDING)], {})],
    "cliente_note_history": [([("cliente_id", ASCENDING)], {})],
    "cliente_locks": [([("cliente_id", ASCENDING)], {})],
    "leads": [([("id", ASCENDING)], {}), ([("unit_id", ASCENDING)], {}), ([("workflow_id", ASCENDING)], {}),
              ([("created_at", DESCENDING)], {})],
    "workflow_nodes": [([("workflow_id", ASCENDING)], {})],
    "node_connections": [([("workflow_id", ASCENDING)], {})],
    "segnalazioni": [([("id", ASCENDING)], {"unique": True}), ([("created_at", DESCENDING)], {}),
                     ([("created_by", ASCENDING)], {}), ([("commessa_id", ASCENDING)], {}), ([("esito", ASCENDING)], {})],
    "commesse": [([("id", ASCENDING)], {})],
    "servizi": [([("id", ASCENDING)], {}), ([("commessa_id", ASCENDING)], {})],
    "sub_agenzie": [([("id", ASCENDING)], {})],
    "units": [([("id", ASCENDING)], {})],
}


async def _clienti_id_index():
    """id univoco su clienti: se ci sono duplicati storici, ripiega su indice non univoco."""
    try:
        await db.clienti.create_index([("id", ASCENDING)], unique=True)
    except Exception as e:
        logger.warning(f"[INDEX] clienti.id unique non creato ({e}); creo indice non univoco")
        await db.clienti.create_index([("id", ASCENDING)])


async def ensure_indexes():
    await _clienti_id_index()
    for coll, specs in INDEXES.items():
        for keys, opts in specs:
            try:
                await db[coll].create_index(keys, background=True, **opts)
            except Exception as e:
                logger.warning(f"[INDEX] {coll} {keys}: {e}")
    logger.info("✅ MongoDB indexes ensured")
