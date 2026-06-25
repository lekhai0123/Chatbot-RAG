import asyncio
import mimetypes
from urllib.parse import quote
import os
import shutil
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.config import settings
from app.schemas.document_schema import DocumentListResponse, TextIngestRequest, TextIngestResponse
from app import database

router = APIRouter(prefix="/api/documents", tags=["Documents"])


def _save_record(doc_id: str, file_name: str, chunk_count: int,
                 content_type: str = "text/plain", file_path: str | None = None,
                 preview_path: str | None = None):
    with database.get_conn() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO documents
               (doc_id, file_name, content_type, file_path, chunk_count, uploaded_at, preview_path)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (doc_id, file_name, content_type, file_path, chunk_count,
             datetime.now(timezone.utc).isoformat(), preview_path)
        )


def _trigger_graph_extraction(background_tasks: BackgroundTasks, doc_id: str, file_name: str):
    if not settings.graph_enabled:
        return
    from app.services.qdrant_service import qdrant_service
    from app.services.graph_extraction_service import graph_extraction_service
    chunks = qdrant_service.get_chunks_by_doc_id(doc_id)
    background_tasks.add_task(
        graph_extraction_service.run_extraction, doc_id, file_name, chunks
    )


TRASH_TTL_DAYS = 30


def _purge_expired_trash():
    """Permanently delete documents trashed more than TRASH_TTL_DAYS ago."""
    with database.get_conn() as conn:
        rows = conn.execute(
            "SELECT doc_id, file_name, file_path FROM documents WHERE deleted_at IS NOT NULL"
        ).fetchall()
    for row in rows:
        deleted_at = row["deleted_at"] if "deleted_at" in row.keys() else None
        if not deleted_at:
            continue
        try:
            dt = datetime.fromisoformat(deleted_at)
            age = (datetime.now(timezone.utc) - dt).days
            if age >= TRASH_TTL_DAYS:
                _permanent_delete(row["doc_id"], row["file_path"])
        except Exception:
            pass


def _permanent_delete(doc_id: str, file_path: str | None = None):
    """Remove a document from Qdrant, Neo4j, SQLite and disk."""
    from app.services.rag_service import rag_service
    rag_service.delete_document(doc_id)
    fp = file_path
    if not fp:
        with database.get_conn() as conn:
            row = conn.execute("SELECT file_path FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
            if row:
                fp = row["file_path"]
    if fp:
        file_dir = os.path.dirname(fp)
        if os.path.exists(file_dir):
            shutil.rmtree(file_dir, ignore_errors=True)
    with database.get_conn() as conn:
        conn.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
        conn.execute("DELETE FROM graph_jobs WHERE doc_id = ?", (doc_id,))


@router.get("", response_model=DocumentListResponse)
def list_documents():
    _purge_expired_trash()
    with database.get_conn() as conn:
        rows = conn.execute(
            "SELECT doc_id, file_name, content_type, file_path, chunk_count, uploaded_at, deleted_at "
            "FROM documents WHERE deleted_at IS NULL ORDER BY uploaded_at DESC"
        ).fetchall()
    return {"documents": [dict(r) for r in rows]}


@router.get("/trash")
def list_trash():
    _purge_expired_trash()
    with database.get_conn() as conn:
        rows = conn.execute(
            "SELECT doc_id, file_name, content_type, chunk_count, uploaded_at, deleted_at "
            "FROM documents WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC"
        ).fetchall()
    items = []
    now = datetime.now(timezone.utc)
    for r in rows:
        d = dict(r)
        try:
            dt = datetime.fromisoformat(r["deleted_at"])
            d["days_remaining"] = max(0, TRASH_TTL_DAYS - (now - dt).days)
        except Exception:
            d["days_remaining"] = TRASH_TTL_DAYS
        items.append(d)
    return {"items": items}


@router.post("/text", response_model=TextIngestResponse)
async def ingest_text(request: TextIngestRequest, background_tasks: BackgroundTasks):
    from app.services.rag_service import rag_service
    result = await asyncio.to_thread(rag_service.ingest_text, request.file_name, request.text)

    doc_id = result["doc_id"]
    file_dir = os.path.join(settings.uploads_dir, doc_id)
    os.makedirs(file_dir, exist_ok=True)
    file_path = os.path.join(file_dir, request.file_name)
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(request.text)

    _save_record(doc_id, request.file_name, result["chunk_count"],
                 content_type="text/plain", file_path=file_path)
    _trigger_graph_extraction(background_tasks, doc_id, request.file_name)
    return result


@router.post("/upload", response_model=TextIngestResponse)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    parser: str = Form("fast")
):
    from app.services.document_service import document_service
    from app.services.rag_service import rag_service

    try:
        raw_bytes = await file.read()
        content_type = file.content_type or "application/octet-stream"
        original_name = file.filename or "upload"
        ext = original_name.rsplit(".", 1)[-1].lower()

        # CSV: use per-row chunking (one chunk per row, LangChain CSVLoader style)
        if ext == "csv":
            csv_rows = await asyncio.to_thread(document_service.extract_csv_as_rows, raw_bytes)
            if not csv_rows:
                raise HTTPException(status_code=400, detail="File CSV rỗng hoặc không đọc được.")
            result = await asyncio.to_thread(rag_service.ingest_pre_chunked, original_name, csv_rows)
        else:
            file_name, text, parse_metrics = await asyncio.to_thread(
                document_service.extract_from_bytes, raw_bytes, original_name, parser
            )

            if not text.strip():
                raise HTTPException(status_code=400, detail="Không đọc được nội dung từ file.")

            result = await asyncio.to_thread(rag_service.ingest_text, file_name, text)
            metrics = result.get("metrics") or {}
            metrics.update(parse_metrics)
            result["metrics"] = metrics

        doc_id = result["doc_id"]
        file_dir = os.path.join(settings.uploads_dir, doc_id)
        os.makedirs(file_dir, exist_ok=True)
        file_path = os.path.join(file_dir, original_name)
        with open(file_path, "wb") as f:
            f.write(raw_bytes)

        # PPTX: convert to PDF preview via Gotenberg
        preview_path = None
        if ext == "pptx":
            from app.services.gotenberg_service import convert_pptx_to_pdf
            pdf_bytes = await convert_pptx_to_pdf(raw_bytes, original_name)
            if pdf_bytes:
                pdf_path = os.path.join(file_dir, "preview.pdf")
                with open(pdf_path, "wb") as f:
                    f.write(pdf_bytes)
                preview_path = pdf_path
                print(f"[GOTENBERG] converted {original_name} → preview.pdf", flush=True)
            else:
                print(f"[GOTENBERG] conversion failed for {original_name}, no preview available", flush=True)

        _save_record(doc_id, result["file_name"], result["chunk_count"],
                     content_type=content_type, file_path=file_path, preview_path=preview_path)
        if ext not in {"json", "csv"}:
            _trigger_graph_extraction(background_tasks, doc_id, result["file_name"])
        return result

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.get("/{doc_id}/chunks")
def get_document_chunks(doc_id: str):
    from app.services.qdrant_service import qdrant_service
    chunks = qdrant_service.get_chunks_by_doc_id(doc_id)
    if not chunks:
        raise HTTPException(status_code=404, detail="Document not found")
    return {"doc_id": doc_id, "chunks": chunks}


@router.api_route("/{doc_id}/preview", methods=["GET", "HEAD"])
def get_document_preview(doc_id: str):
    """Serve PDF preview if available (e.g. converted from PPTX), else fall back to original."""
    with database.get_conn() as conn:
        row = conn.execute(
            "SELECT file_name, content_type, file_path, preview_path FROM documents WHERE doc_id = ?",
            (doc_id,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")

    # Use preview_path (PDF) if available
    preview = row["preview_path"]
    if preview and os.path.exists(preview):
        encoded_name = quote(os.path.basename(preview), safe="")
        return FileResponse(
            path=preview,
            media_type="application/pdf",
            headers={"Content-Disposition": f"inline; filename*=UTF-8''{encoded_name}"}
        )

    # Fall back to original file
    file_path = row["file_path"]
    if not file_path or not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not available on disk")
    media_type = row["content_type"] or mimetypes.guess_type(file_path)[0] or "application/octet-stream"
    encoded_name = quote(row["file_name"], safe="")
    return FileResponse(
        path=file_path,
        media_type=media_type,
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{encoded_name}"}
    )


@router.get("/{doc_id}/file")
def get_document_file(doc_id: str):
    with database.get_conn() as conn:
        row = conn.execute(
            "SELECT file_name, content_type, file_path FROM documents WHERE doc_id = ?",
            (doc_id,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")
    file_path = row["file_path"]
    if not file_path or not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not available on disk")
    media_type = row["content_type"] or mimetypes.guess_type(file_path)[0] or "application/octet-stream"
    encoded_name = quote(row["file_name"], safe="")
    return FileResponse(
        path=file_path,
        media_type=media_type,
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{encoded_name}"}
    )


@router.delete("")
def reset_all_documents():
    """Wipe everything: Qdrant collection, Neo4j graph, SQLite records, upload files."""
    from app.services.qdrant_service import qdrant_service
    from app.services.neo4j_service import neo4j_service

    qdrant_service.reset_collection()

    if neo4j_service.is_connected():
        with neo4j_service.driver.session() as session:
            session.run("MATCH (n) DETACH DELETE n")

    with database.get_conn() as conn:
        conn.execute("DELETE FROM documents")
        conn.execute("DELETE FROM graph_jobs")
        conn.execute("DELETE FROM chat_messages")
        conn.execute("DELETE FROM chat_sessions")

    if os.path.isdir(settings.uploads_dir):
        for entry in os.scandir(settings.uploads_dir):
            if entry.is_dir():
                shutil.rmtree(entry.path, ignore_errors=True)

    return {"reset": True}


@router.delete("/{doc_id}")
def delete_document(doc_id: str):
    """Soft-delete: move to trash, hide from search (vector + graph)."""
    from app.services.qdrant_service import qdrant_service
    from app.services.neo4j_service import neo4j_service
    with database.get_conn() as conn:
        row = conn.execute(
            "SELECT doc_id FROM documents WHERE doc_id = ? AND deleted_at IS NULL", (doc_id,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Document not found")
        conn.execute(
            "UPDATE documents SET deleted_at = ? WHERE doc_id = ?",
            (datetime.now(timezone.utc).isoformat(), doc_id)
        )
    qdrant_service.mark_deleted(doc_id, deleted=True)
    neo4j_service.mark_deleted(doc_id, deleted=True)
    return {"trashed": True, "doc_id": doc_id}


@router.post("/{doc_id}/restore")
def restore_document(doc_id: str):
    from app.services.qdrant_service import qdrant_service
    from app.services.neo4j_service import neo4j_service
    with database.get_conn() as conn:
        row = conn.execute(
            "SELECT doc_id FROM documents WHERE doc_id = ? AND deleted_at IS NOT NULL", (doc_id,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Document not in trash")
        conn.execute("UPDATE documents SET deleted_at = NULL WHERE doc_id = ?", (doc_id,))
    qdrant_service.mark_deleted(doc_id, deleted=False)
    neo4j_service.mark_deleted(doc_id, deleted=False)
    return {"restored": True, "doc_id": doc_id}


@router.delete("/{doc_id}/permanent")
def permanent_delete(doc_id: str):
    with database.get_conn() as conn:
        row = conn.execute("SELECT file_path FROM documents WHERE doc_id = ?", (doc_id,)).fetchone()
        fp = row["file_path"] if row else None
    _permanent_delete(doc_id, fp)
    return {"deleted": True, "doc_id": doc_id}
