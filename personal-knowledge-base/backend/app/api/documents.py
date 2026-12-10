from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.models import Document, DocumentVersion, ImportJob, KnowledgeBase
from app.documents.storage import ALLOWED_EXTENSIONS, store_upload
from app.infrastructure.database import get_session

router = APIRouter(prefix="/documents", tags=["documents"])


class DocumentOut(BaseModel):
    id: str
    knowledge_base_id: str
    title: str
    filename: str
    file_type: str
    status: str
    error_message: str | None
    size_bytes: int
    created_at: str | None


def serialize(document: Document) -> dict:
    return {
        "id": document.id,
        "knowledge_base_id": document.knowledge_base_id,
        "title": document.title,
        "filename": document.filename,
        "file_type": document.file_type,
        "status": document.status,
        "error_message": document.error_message,
        "size_bytes": document.size_bytes,
        "created_at": document.created_at.isoformat() if document.created_at else None,
    }


@router.post("", response_model=DocumentOut, status_code=201)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    knowledge_base_id: str | None = Form(default=None),
    session: AsyncSession = Depends(get_session),
):
    settings = request.app.state.settings
    if knowledge_base_id is None:
        default_library = await session.scalar(
            select(KnowledgeBase).where(KnowledgeBase.name == "个人知识库")
        )
        if default_library is None:
            raise HTTPException(status_code=503, detail="知识库尚未初始化，请先执行数据库迁移")
        knowledge_base_id = default_library.id
    elif await session.get(KnowledgeBase, knowledge_base_id) is None:
        raise HTTPException(status_code=404, detail="知识库不存在")

    key, size, digest = await store_upload(file, settings)
    filename = Path(file.filename or "document").name
    suffix = Path(filename).suffix.lower()
    document = Document(
        title=Path(filename).stem[:255],
        filename=filename[:255],
        file_type=ALLOWED_EXTENSIONS[suffix],
        size_bytes=size,
        status="pending",
        knowledge_base_id=knowledge_base_id,
    )
    document.versions.append(DocumentVersion(version_number=1, sha256=digest, storage_key=key))
    try:
        session.add(document)
        await session.flush()
        session.add(ImportJob(document_id=document.id, status="pending"))
        await session.commit()
        await session.refresh(document)
    except Exception:
        await session.rollback()
        (settings.files_dir / key).unlink(missing_ok=True)
        raise
    return serialize(document)


@router.get("", response_model=list[DocumentOut])
async def list_documents(
    knowledge_base_id: str | None = None, session: AsyncSession = Depends(get_session)
):
    statement = select(Document).order_by(Document.created_at.desc())
    if knowledge_base_id is not None:
        statement = statement.where(Document.knowledge_base_id == knowledge_base_id)
    result = await session.scalars(statement)
    return [serialize(doc) for doc in result]


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(document_id: str, session: AsyncSession = Depends(get_session)):
    document = await session.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    return serialize(document)


@router.get("/{document_id}/preview")
async def preview_document(
    document_id: str,
    request: Request,
    knowledge_base_id: str,
    session: AsyncSession = Depends(get_session),
):
    from sqlalchemy.orm import selectinload

    document = await session.scalar(
        select(Document)
        .options(selectinload(Document.versions))
        .where(
            Document.id == document_id,
            Document.knowledge_base_id == knowledge_base_id,
        )
    )
    if document is None or not document.versions:
        raise HTTPException(status_code=404, detail="文档不存在")

    file_path = request.app.state.settings.files_dir / Path(document.versions[0].storage_key).name
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="本地文档文件不存在")
    media_type = {
        "pdf": "application/pdf",
        "markdown": "text/markdown; charset=utf-8",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }.get(document.file_type, "application/octet-stream")
    return FileResponse(
        file_path,
        media_type=media_type,
        filename=document.filename,
        content_disposition_type="inline",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.delete("/{document_id}", status_code=204)
async def delete_document(
    document_id: str, request: Request, session: AsyncSession = Depends(get_session)
):
    from sqlalchemy.orm import selectinload

    document = await session.scalar(
        select(Document).options(selectinload(Document.versions)).where(Document.id == document_id)
    )
    if document is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    keys = [version.storage_key for version in document.versions]
    await session.delete(document)
    await session.commit()
    for key in keys:
        (request.app.state.settings.files_dir / Path(key).name).unlink(missing_ok=True)
