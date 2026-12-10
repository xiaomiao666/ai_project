import json

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.chat.service import REFUSAL, answer_from_evidence
from app.core.config import Settings
from app.documents.models import Chunk, Document, KnowledgeBase
from app.infrastructure.database import get_session
from app.retrieval.service import embed_query, search_vectors

router = APIRouter(prefix="/chat", tags=["chat"])


class AskIn(BaseModel):
    knowledge_base_id: str
    question: str = Field(min_length=1, max_length=2000)


class SourceOut(BaseModel):
    source_id: str
    document_id: str
    chunk_id: str
    title: str
    filename: str
    file_type: str
    ordinal: int
    locator: dict | None
    location: str
    excerpt: str
    score: float


class AskOut(BaseModel):
    answer: str
    sources: list[SourceOut]


def location_label(locator: dict | None) -> str:
    if not locator:
        return "位置未记录"
    sources = locator.get("sources")
    if not isinstance(sources, list):
        sources = [locator]
    labels = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        if source.get("page") is not None:
            label = f"第 {source['page']} 页"
        elif source.get("paragraph") is not None:
            label = f"第 {source['paragraph']} 段"
        elif source.get("line") is not None:
            label = f"第 {source['line']} 行"
        else:
            label = "文档片段"
        if source.get("heading"):
            label = f"{source['heading']} · {label}"
        if label not in labels:
            labels.append(label)
    return "；".join(labels[:3]) or "位置未记录"


@router.post("/ask", response_model=AskOut)
async def ask(
    payload: AskIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    knowledge_base = await session.get(KnowledgeBase, payload.knowledge_base_id)
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="知识库不存在")

    settings: Settings = request.app.state.settings
    try:
        query_vector = await run_in_threadpool(embed_query, payload.question, settings)
        hits = await run_in_threadpool(
            search_vectors,
            vector=query_vector,
            knowledge_base_id=knowledge_base.id,
            settings=settings,
            limit=10,
        )
    except Exception as error:
        raise HTTPException(
            status_code=502, detail="检索服务暂不可用，请检查 Embedding 与 Milvus 配置"
        ) from error

    if not hits:
        return {"answer": REFUSAL, "sources": []}

    rows = await session.execute(
        select(Chunk, Document)
        .join(Document, Document.id == Chunk.document_id)
        .where(
            Chunk.id.in_([hit.chunk_id for hit in hits]),
            Document.knowledge_base_id == knowledge_base.id,
            Document.status == "ready",
        )
    )
    chunk_documents = {chunk.id: (chunk, document) for chunk, document in rows}
    evidence = []
    source_rows: dict[str, SourceOut] = {}
    for hit in hits:
        pair = chunk_documents.get(hit.chunk_id)
        if pair is None:
            continue
        chunk, document = pair
        try:
            locator = json.loads(chunk.locator_json) if chunk.locator_json else None
        except json.JSONDecodeError:
            locator = None
        source_id = f"S{len(evidence) + 1}"
        location = location_label(locator)
        evidence.append(
            {
                "source_id": source_id,
                "title": document.title,
                "filename": document.filename,
                "location": location,
                "text": chunk.text,
            }
        )
        source_rows[source_id] = SourceOut(
            source_id=source_id,
            document_id=document.id,
            chunk_id=chunk.id,
            title=document.title,
            filename=document.filename,
            file_type=document.file_type,
            ordinal=chunk.ordinal,
            locator=locator,
            location=location,
            excerpt=chunk.text[:400],
            score=hit.score,
        )

    if not evidence:
        return {"answer": REFUSAL, "sources": []}

    try:
        generated = await run_in_threadpool(
            answer_from_evidence, payload.question, evidence, settings
        )
    except Exception as error:
        raise HTTPException(
            status_code=502, detail="百炼问答调用失败，请检查 Chat 模型配置"
        ) from error

    cited_sources = [source_rows[source_id] for source_id in generated["source_ids"]]
    return {"answer": generated["answer"], "sources": cited_sources}
