import mimetypes
from pathlib import Path
from shutil import copyfileobj
from uuid import UUID, uuid4

import mammoth
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app import limits
from app.config import settings
from app.db.database import get_pool
from app.db.document_access import CAN_READ_DOCUMENT
from app.dependencies import get_current_user
from app.uploads import read_upload, validate_content
from app.worker.processor import process_document

router = APIRouter(prefix="/documents", tags=["documents"])

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)


class DocumentOut(BaseModel):
    id: UUID
    filename: str
    size_bytes: int
    status: str
    created_at: str


class ContentOut(BaseModel):
    type: str
    content: str


@router.post(
    "/", response_model=DocumentOut, status_code=201,
    openapi_extra={"requestBody": {"required": True, "content": {"multipart/form-data": {
        "schema": {"type": "object", "required": ["file"],
                   "properties": {"file": {"type": "string", "format": "binary"}}}
    }}}},
)
async def upload_document(
    request: Request,
    background_tasks: BackgroundTasks,
    user_id: UUID = Depends(get_current_user),
):
    limits.uploads.check(user_id, settings.uploads_per_hour)
    async with read_upload(request) as (file, suffix):
        pool = await get_pool()
        existing = await pool.fetchrow(
            "SELECT id FROM documents WHERE filename = $1 AND user_id = $2",
            file.filename, user_id,
        )
        if existing:
            raise HTTPException(409, "Document already uploaded. Delete it first or rename it.")

        await run_in_threadpool(validate_content, file.file, suffix)
        doc_id = uuid4()
        file_path = UPLOAD_DIR / f"{doc_id}{suffix}"
        output = file_path.open("xb")
        try:
            with output:
                await run_in_threadpool(copyfileobj, file.file, output, 65536)
            row = await pool.fetchrow(
                """
                INSERT INTO documents (id, filename, storage_path, size_bytes, status, user_id)
                VALUES ($1, $2, $3, $4, 'pending', $5)
                RETURNING id, filename, size_bytes, status, created_at
                """,
                doc_id, file.filename, str(file_path), file.size, user_id,
            )
        except BaseException:
            file_path.unlink(missing_ok=True)
            raise

    background_tasks.add_task(process_document, doc_id)

    return DocumentOut(
        id=row["id"],
        filename=row["filename"],
        size_bytes=row["size_bytes"],
        status=row["status"],
        created_at=str(row["created_at"]),
    )


@router.get("/", response_model=list[DocumentOut])
async def list_documents(user_id: UUID = Depends(get_current_user)):
    pool = await get_pool()
    rows = await pool.fetch(
        f"""
        SELECT d.id, d.filename, d.size_bytes, d.status, d.created_at
        FROM documents d
        WHERE {CAN_READ_DOCUMENT}
        ORDER BY d.created_at DESC
        """,
        user_id,
    )
    return [
        DocumentOut(
            id=r["id"],
            filename=r["filename"],
            size_bytes=r["size_bytes"],
            status=r["status"],
            created_at=str(r["created_at"]),
        )
        for r in rows
    ]


GROUP_ACCESS_QUERY = f"""
    SELECT storage_path, filename FROM documents d
    WHERE {CAN_READ_DOCUMENT} AND d.id = $2
"""


@router.get("/{document_id}/file")
async def serve_file(document_id: UUID, user_id: UUID = Depends(get_current_user)):
    pool = await get_pool()
    row = await pool.fetchrow(GROUP_ACCESS_QUERY, user_id, document_id)
    if not row:
        raise HTTPException(status_code=404, detail="Document not found.")

    file_path = Path(row["storage_path"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk.")

    media_type, _ = mimetypes.guess_type(row["filename"])
    return FileResponse(
        path=str(file_path),
        media_type=media_type or "application/octet-stream",
        filename=row["filename"],
    )


@router.get("/{document_id}/content", response_model=ContentOut)
async def get_content(document_id: UUID, user_id: UUID = Depends(get_current_user)):
    pool = await get_pool()
    row = await pool.fetchrow(GROUP_ACCESS_QUERY, user_id, document_id)
    if not row:
        raise HTTPException(status_code=404, detail="Document not found.")

    file_path = Path(row["storage_path"])
    suffix = file_path.suffix.lower()

    if suffix == ".docx":
        with open(file_path, "rb") as f:
            result = mammoth.convert_to_html(f)
        return ContentOut(type="html", content=result.value)

    if suffix == ".txt":
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        return ContentOut(type="text", content=text)

    raise HTTPException(status_code=400, detail="Use the /file endpoint for PDF preview.")


@router.delete("/{document_id}", status_code=204)
async def delete_document(document_id: UUID, user_id: UUID = Depends(get_current_user)):
    pool = await get_pool()
    row = await pool.fetchrow(
        "SELECT storage_path FROM documents WHERE id = $1 AND user_id = $2",
        document_id,
        user_id,
    )
    if not row:
        raise HTTPException(status_code=404, detail="Document not found.")

    file_path = Path(row["storage_path"])
    if file_path.exists():
        file_path.unlink()

    await pool.execute("DELETE FROM documents WHERE id = $1", document_id)
