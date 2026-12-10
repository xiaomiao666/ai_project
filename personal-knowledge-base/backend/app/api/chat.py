import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.chat.models import Conversation, ConversationMessage
from app.chat.prompts import PROMPT_CATALOG
from app.chat.service import REFUSAL, answer_from_evidence
from app.core.config import Settings
from app.documents.models import Chunk, Document, KnowledgeBase
from app.infrastructure.database import get_session
from app.retrieval.service import embed_query, search_vectors

router = APIRouter(prefix="/chat", tags=["chat"])


class ConversationIn(BaseModel):
    knowledge_base_id: str


class SendMessageIn(BaseModel):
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


class ConversationOut(BaseModel):
    id: str
    knowledge_base_id: str
    title: str
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    id: str
    sequence: int
    role: str
    content: str
    sources: list[SourceOut]
    created_at: datetime


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut]


class PromptOut(BaseModel):
    id: str
    name: str
    purpose: str
    role: str
    content: str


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


def serialize_message(message: ConversationMessage) -> MessageOut:
    try:
        raw_sources = json.loads(message.sources_json)
    except json.JSONDecodeError:
        raw_sources = []
    return MessageOut(
        id=message.id,
        sequence=message.sequence,
        role=message.role,
        content=message.content,
        sources=raw_sources,
        created_at=message.created_at,
    )


@router.get("/prompts", response_model=list[PromptOut])
async def list_prompts():
    return PROMPT_CATALOG


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    knowledge_base_id: str,
    session: AsyncSession = Depends(get_session),
):
    if await session.get(KnowledgeBase, knowledge_base_id) is None:
        raise HTTPException(status_code=404, detail="知识库不存在")
    conversations = await session.scalars(
        select(Conversation)
        .where(Conversation.knowledge_base_id == knowledge_base_id)
        .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
    )
    return list(conversations)


@router.post("/conversations", response_model=ConversationOut)
async def create_conversation(
    payload: ConversationIn,
    session: AsyncSession = Depends(get_session),
):
    if await session.get(KnowledgeBase, payload.knowledge_base_id) is None:
        raise HTTPException(status_code=404, detail="知识库不存在")
    conversation = Conversation(knowledge_base_id=payload.knowledge_base_id, title="新对话")
    session.add(conversation)
    await session.commit()
    await session.refresh(conversation)
    return conversation


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailOut)
async def get_conversation(
    conversation_id: str,
    knowledge_base_id: str,
    session: AsyncSession = Depends(get_session),
):
    conversation = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.knowledge_base_id == knowledge_base_id,
        )
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在或不属于当前知识库")
    messages = await session.scalars(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation.id)
        .order_by(ConversationMessage.sequence)
    )
    return ConversationDetailOut(
        id=conversation.id,
        knowledge_base_id=conversation.knowledge_base_id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[serialize_message(message) for message in messages],
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=MessageOut,
)
async def send_message(
    conversation_id: str,
    payload: SendMessageIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    conversation = await session.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    knowledge_base = await session.get(KnowledgeBase, conversation.knowledge_base_id)
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="该对话所属知识库不存在")

    history_rows = list(
        await session.scalars(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation.id)
            .order_by(ConversationMessage.sequence.desc())
            .limit(8)
        )
    )
    history = [
        {"role": message.role, "content": message.content} for message in reversed(history_rows)
    ]
    last_sequence = await session.scalar(
        select(func.max(ConversationMessage.sequence)).where(
            ConversationMessage.conversation_id == conversation.id
        )
    )
    user_message = ConversationMessage(
        conversation_id=conversation.id,
        sequence=(last_sequence or 0) + 1,
        role="user",
        content=payload.question,
        sources_json="[]",
    )
    session.add(user_message)
    if conversation.title == "新对话":
        conversation.title = payload.question[:60]
    conversation.updated_at = func.now()
    await session.commit()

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

    evidence = []
    source_rows: dict[str, SourceOut] = {}
    if hits:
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

    generated = {"answer": REFUSAL, "source_ids": []}
    if evidence:
        try:
            generated = await run_in_threadpool(
                answer_from_evidence, payload.question, evidence, settings, history
            )
        except Exception as error:
            raise HTTPException(
                status_code=502, detail="百炼问答调用失败，请检查 Chat 模型配置"
            ) from error

    cited_sources = [source_rows[source_id] for source_id in generated["source_ids"]]
    last_sequence = await session.scalar(
        select(func.max(ConversationMessage.sequence)).where(
            ConversationMessage.conversation_id == conversation.id
        )
    )
    assistant_message = ConversationMessage(
        conversation_id=conversation.id,
        sequence=(last_sequence or 0) + 1,
        role="assistant",
        content=generated["answer"],
        sources_json=json.dumps(
            [source.model_dump(mode="json") for source in cited_sources], ensure_ascii=False
        ),
    )
    session.add(assistant_message)
    conversation.updated_at = func.now()
    await session.commit()
    await session.refresh(assistant_message)
    return serialize_message(assistant_message)
