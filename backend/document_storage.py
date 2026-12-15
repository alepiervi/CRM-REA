"""Lettura documenti da Aruba Drive (Nextcloud): permessi, configurazione e risposta HTTP condivisi."""
import logging
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import HTTPException
from fastapi.responses import Response, FileResponse

from database import db
from models import User, UserRole
from services import NextcloudClient

logger = logging.getLogger(__name__)


def content_disposition(kind: str, filename: str) -> str:
    """Header sicuro anche con accenti/spazi (RFC 5987)."""
    name = filename or "documento"
    ascii_name = name.encode("ascii", "ignore").decode() or "documento"
    ascii_name = ascii_name.replace('"', "").replace("\\", "")
    return f"{kind}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"


async def _load_entity(document: dict):
    coll = db.clienti if document.get("entity_type") == "clienti" else db.leads
    return await coll.find_one({"id": document.get("entity_id")}, {"_id": 0})


def _user_can_access(user: User, document: dict, entity: dict) -> bool:
    if user.role == UserRole.ADMIN:
        return True
    if document.get("created_by") in (user.id, user.username):
        return True
    if not entity:
        return False
    if user.id in (entity.get("assigned_to"), entity.get("created_by"), entity.get("assigned_agent_id")):
        return True
    commesse = user.commesse_autorizzate or []
    if commesse and entity.get("commessa_id") not in commesse:
        return False
    if user.role in (UserRole.RESPONSABILE_COMMESSA, UserRole.BACKOFFICE_COMMESSA):
        return bool(commesse)
    sub_ids = set(filter(None, [user.sub_agenzia_id, *(user.sub_agenzie_autorizzate or [])]))
    unit_ids = set(filter(None, [user.unit_id, *(getattr(user, "unit_autorizzate", None) or [])]))
    return bool((entity.get("sub_agenzia_id") and entity.get("sub_agenzia_id") in sub_ids)
                or (entity.get("unit_id") and entity.get("unit_id") in unit_ids))


async def _aruba_config(document: dict, entity: dict):
    """Config usata all'upload (salvata sul documento), poi commessa del cliente, poi config globale."""
    for cid in (document.get("aruba_commessa_id"), (entity or {}).get("commessa_id")):
        if cid:
            c = await db.commesse.find_one({"id": cid}, {"_id": 0, "nome": 1, "aruba_drive_config": 1})
            if c and (c.get("aruba_drive_config") or {}).get("enabled"):
                return c["aruba_drive_config"], c.get("nome")
    g = await db.settings.find_one({"key": "aruba_drive_global"}, {"_id": 0})
    if g and (g.get("value") or {}).get("enabled"):
        return g["value"], None
    return None, None


def _bucket():
    from motor.motor_asyncio import AsyncIOMotorGridFSBucket
    return AsyncIOMotorGridFSBucket(db, bucket_name="documents_fallback")


async def save_gridfs(content: bytes, filename: str, metadata: dict):
    return await _bucket().upload_from_stream(filename, content, metadata=metadata)


async def read_gridfs(file_id) -> bytes:
    stream = await _bucket().open_download_stream(file_id)
    return await stream.read()


async def _sync_one(doc: dict) -> Optional[bool]:
    """Copia un documento GridFS su Aruba. None = impossibile (config/lettura), False = Aruba giù."""
    entity = await _load_entity(doc)
    config, commessa_nome = await _aruba_config(doc, entity)
    if not config:
        return None
    folder = doc.get("aruba_folder") or (config.get("root_folder_path") or commessa_nome or "Documenti").strip("/")
    filename = doc.get("aruba_filename") or doc.get("filename")
    try:
        content = await read_gridfs(doc["gridfs_id"])
    except Exception as e:
        logger.error(f"[DOCS SYNC] GridFS read fallita {doc['id']}: {e}")
        return None
    client = NextcloudClient(base_url=config.get("url"), username=config.get("username"),
                             password=config.get("password"), folder_path=folder)
    ok, path = await client.upload_file(content, filename)
    if not ok:
        return False
    await db.documents.update_one({"id": doc["id"]}, {"$set": {
        "storage_type": "nextcloud", "cloud_path": path, "aruba_drive_path": path, "aruba_sync_pending": False},
        "$unset": {"gridfs_id": ""}})
    try:
        await _bucket().delete(doc["gridfs_id"])
    except Exception:
        pass
    return True


async def sync_pending_documents() -> int:
    """Copia su Aruba i documenti salvati su GridFS durante un'interruzione di Aruba Drive."""
    synced = 0
    async for doc in db.documents.find({"aruba_sync_pending": True}, {"_id": 0}).limit(50):
        result = await _sync_one(doc)
        if result is False:
            logger.warning(f"[DOCS SYNC] Aruba non raggiungibile per {doc['id']}, riprovo più tardi")
        if result:
            synced += 1
    if synced:
        logger.info(f"[DOCS SYNC] {synced} documenti copiati su Aruba Drive")
    return synced


async def sync_pending_loop(interval_seconds: int = 300):
    import asyncio
    while True:
        try:
            await sync_pending_documents()
        except Exception as e:
            logger.error(f"[DOCS SYNC] errore: {e}")
        await asyncio.sleep(interval_seconds)


async def serve_document(document_id: str, user: User, inline: bool) -> Response:
    document = await db.documents.find_one({"id": document_id}, {"_id": 0})
    if not document:
        raise HTTPException(status_code=404, detail="Documento non trovato")
    entity = await _load_entity(document)
    if not _user_can_access(user, document, entity):
        raise HTTPException(status_code=403, detail="Non autorizzato ad aprire questo documento")

    kind = "inline" if inline else "attachment"
    display_name = document.get("filename") or document.get("original_filename") or "documento"
    media_type = document.get("file_type") or "application/octet-stream"
    if media_type in ("application/octet-stream", "binary/octet-stream"):
        import mimetypes
        media_type = mimetypes.guess_type(display_name)[0] or media_type

    if inline and document.get("storage_type") == "gridfs":
        # Visualizza mostra solo il file presente su Aruba Drive: se non c'è ancora, provo a copiarlo ora
        if not (document.get("aruba_sync_pending") and document.get("gridfs_id")):
            raise HTTPException(status_code=409, detail="Il file non è presente su Aruba Drive: usa Scarica per aprirlo")
        if not await _sync_one(document):
            raise HTTPException(status_code=409, detail="Il file non è ancora presente su Aruba Drive: riprova tra qualche minuto")
        document = await db.documents.find_one({"id": document_id}, {"_id": 0})

    if document.get("storage_type") == "gridfs" and document.get("gridfs_id"):
        content = await read_gridfs(document["gridfs_id"])
        return Response(content=content, media_type=media_type, headers={
            "Content-Disposition": content_disposition(kind, display_name)})

    if document.get("storage_type", "local") != "nextcloud":
        for p in (document.get("local_path"), document.get("file_path")):
            if p and Path(p).exists():
                return FileResponse(path=p, media_type=media_type, headers={"Content-Disposition": content_disposition(kind, display_name)})
        raise HTTPException(status_code=404, detail=f"File fisico non trovato per il documento {display_name}.")

    config, commessa_nome = await _aruba_config(document, entity)
    if not config:
        raise HTTPException(status_code=503, detail="Aruba Drive non configurato: impossibile recuperare il documento")
    cloud_path = (document.get("cloud_path") or document.get("aruba_drive_path") or "").strip("/")
    if "/" in cloud_path:
        folder, filename = cloud_path.rsplit("/", 1)
    else:
        folder = (config.get("root_folder_path") or commessa_nome or "Documenti").strip("/")
        filename = cloud_path or document.get("filename", "documento")
    client = NextcloudClient(base_url=config.get("url"), username=config.get("username"),
                             password=config.get("password"), folder_path=folder)
    import asyncio
    try:
        ok, content = await asyncio.wait_for(client.download_file(filename), timeout=40)
    except asyncio.TimeoutError:
        ok, content = False, b""
    if not ok or not content:
        logger.error(f"[DOCS] download fallito doc={document_id} path=/{folder}/{filename} status={getattr(client, 'last_status', None)}")
        if getattr(client, "last_status", None) == 404:
            raise HTTPException(status_code=404, detail="File non trovato su Aruba Drive")
        raise HTTPException(status_code=503, detail="Aruba Drive momentaneamente non raggiungibile: il documento è salvato, riprova tra qualche istante")
    return Response(content=content, media_type=media_type, headers={
        "Content-Disposition": content_disposition(kind, display_name), "X-Aruba-Path": quote(f"/{folder}/{filename}")})
