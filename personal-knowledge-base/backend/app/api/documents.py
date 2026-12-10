import json
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.documents.models import Chunk, Document, DocumentVersion, ImportJob, KnowledgeBase
from app.documents.storage import ALLOWED_EXTENSIONS, store_upload
from app.indexing.ingestion import delete_document_vectors, index_document
from app.infrastructure.database import get_session

router = APIRouter(prefix="/documents", tags=["documents"])
logger = logging.getLogger(__name__)
INGEST_PROGRESS: dict[str, int] = {}


class DocumentOut(BaseModel):
    id: str
    knowledge_base_id: str
    title: str
    filename: str
    file_type: str
    status: str
    error_message: str | None
    progress: int
    size_bytes: int
    created_at: str | None


class ChunkOut(BaseModel):
    id: str
    ordinal: int
    text: str
    locator: dict | None


class BatchDeleteIn(BaseModel):
    knowledge_base_id: str
    document_ids: list[str] = Field(min_length=1, max_length=100)


def serialize(document: Document) -> dict:
    return {
        "id": document.id,
        "knowledge_base_id": document.knowledge_base_id,
        "title": document.title,
        "filename": document.filename,
        "file_type": document.file_type,
        "status": document.status,
        "error_message": document.error_message,
        "progress": 100 if document.status == "ready" else INGEST_PROGRESS.get(document.id, 0),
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


@router.get("/{document_id}/chunks", response_model=list[ChunkOut])
async def list_document_chunks(
    document_id: str,
    knowledge_base_id: str,
    session: AsyncSession = Depends(get_session),
):
    document = await session.scalar(
        select(Document.id).where(
            Document.id == document_id,
            Document.knowledge_base_id == knowledge_base_id,
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="当前知识库中找不到该文档")

    chunks = await session.scalars(
        select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.ordinal)
    )
    return [
        {
            "id": chunk.id,
            "ordinal": chunk.ordinal,
            "text": chunk.text,
            "locator": json.loads(chunk.locator_json) if chunk.locator_json else None,
        }
        for chunk in chunks
    ]


@router.post("/{document_id}/ingest", response_model=DocumentOut)
async def ingest_document(
    document_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    from sqlalchemy.orm import selectinload

    document = await session.scalar(
        select(Document).options(selectinload(Document.versions)).where(Document.id == document_id)
    )
    if document is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    if document.status == "processing":
        raise HTTPException(status_code=409, detail="文档正在入库，请稍后重试")
    if not document.versions:
        raise HTTPException(status_code=409, detail="文档没有可处理的文件版本")

    version = max(document.versions, key=lambda item: item.version_number)
    job = await session.scalar(
        select(ImportJob)
        .where(ImportJob.document_id == document.id, ImportJob.status == "pending")
        .order_by(ImportJob.created_at.desc())
        .limit(1)
    )
    if job is None:
        job = ImportJob(document_id=document.id, status="processing")
        session.add(job)
    else:
        job.status = "processing"
        job.error_message = None
    document.status = "processing"
    document.error_message = None
    await session.commit()
    INGEST_PROGRESS[document.id] = 1

    settings = request.app.state.settings
    file_path = settings.files_dir / Path(version.storage_key).name
    try:
        chunks = await run_in_threadpool(
            index_document,
            path=file_path,
            file_type=document.file_type,
            document_id=document.id,
            version_id=version.id,
            knowledge_base_id=document.knowledge_base_id,
            settings=settings,
            progress_callback=lambda value: INGEST_PROGRESS.__setitem__(document.id, value),
        )
        old_ids = (
            list(
                await session.scalars(
                    select(Chunk.id).where(
                        Chunk.document_id == document.id,
                        Chunk.id.not_in([chunk.id for chunk in chunks]),
                    )
                )
            )
            if chunks
            else list(
                await session.scalars(select(Chunk.id).where(Chunk.document_id == document.id))
            )
        )
        await session.execute(delete(Chunk).where(Chunk.document_id == document.id))
        session.add_all(
            [
                Chunk(
                    id=chunk.id,
                    document_id=document.id,
                    version_id=version.id,
                    ordinal=ordinal,
                    text=chunk.text,
                    locator_json=chunk.locator_json,
                )
                for ordinal, chunk in enumerate(chunks)
            ]
        )
        document.status = "ready"
        document.error_message = None
        job.status = "ready"
        job.error_message = None
        await session.commit()
        INGEST_PROGRESS.pop(document.id, None)
        if old_ids:
            from app.indexing.ingestion import delete_chunk_vectors

            try:
                await run_in_threadpool(delete_chunk_vectors, old_ids, settings)
            except Exception:
                logger.warning("Could not remove stale Milvus vectors for document %s", document.id)
        await session.refresh(document)
        return serialize(document)
    except Exception as error:
        await session.rollback()
        INGEST_PROGRESS.pop(document.id, None)
        failed_document = await session.get(Document, document_id)
        failed_job = await session.get(ImportJob, job.id)
        if failed_document is not None:
            failed_document.status = "failed"
            failed_document.error_message = str(error)[:2000]
        if failed_job is not None:
            failed_job.status = "failed"
            failed_job.error_message = str(error)[:2000]
        await session.commit()
        raise HTTPException(status_code=502, detail=str(error)[:1000]) from error


@router.delete("/batch")
async def delete_documents_batch(
    payload: BatchDeleteIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    from sqlalchemy.orm import selectinload

    document_ids = list(dict.fromkeys(payload.document_ids))
    documents = list(
        await session.scalars(
            select(Document)
            .options(selectinload(Document.versions))
            .where(
                Document.id.in_(document_ids),
                Document.knowledge_base_id == payload.knowledge_base_id,
            )
        )
    )
    if len(documents) != len(document_ids):
        raise HTTPException(status_code=404, detail="部分文档不存在或不属于当前知识库")
    if any(document.status == "processing" for document in documents):
        raise HTTPException(status_code=409, detail="正在入库的文档不能批量删除")

    try:
        for document in documents:
            await run_in_threadpool(
                delete_document_vectors, document.id, request.app.state.settings
            )
    except Exception as error:
        raise HTTPException(status_code=503, detail="Milvus 清理失败，文档未删除") from error

    file_keys = [version.storage_key for document in documents for version in document.versions]
    for document in documents:
        INGEST_PROGRESS.pop(document.id, None)
        await session.delete(document)
    await session.commit()
    for key in file_keys:
        (request.app.state.settings.files_dir / Path(key).name).unlink(missing_ok=True)
    return {"deleted_count": len(documents)}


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
    if document.status == "processing":
        raise HTTPException(status_code=409, detail="正在入库的文档不能删除")
    keys = [version.storage_key for version in document.versions]
    try:
        await run_in_threadpool(delete_document_vectors, document.id, request.app.state.settings)
    except Exception as error:
        raise HTTPException(
            status_code=503, detail="无法从 Milvus 移除文档向量，请稍后重试"
        ) from error
    await session.delete(document)
    await session.commit()
    for key in keys:
        (request.app.state.settings.files_dir / Path(key).name).unlink(missing_ok=True)
