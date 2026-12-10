from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.models import Document, KnowledgeBase
from app.infrastructure.database import get_session

router = APIRouter(prefix="/knowledge-bases", tags=["knowledge-bases"])


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=255)


class KnowledgeBaseOut(BaseModel):
    id: str
    name: str
    description: str | None
    document_count: int
    created_at: datetime | None


@router.get("", response_model=list[KnowledgeBaseOut])
async def list_knowledge_bases(session: AsyncSession = Depends(get_session)):
    rows = await session.execute(
        select(KnowledgeBase, func.count(Document.id))
        .outerjoin(Document, Document.knowledge_base_id == KnowledgeBase.id)
        .group_by(KnowledgeBase.id)
        .order_by(
            case((KnowledgeBase.name == "个人知识库", 0), else_=1),
            KnowledgeBase.created_at,
            KnowledgeBase.name,
        )
    )
    return [
        {
            "id": knowledge_base.id,
            "name": knowledge_base.name,
            "description": knowledge_base.description,
            "document_count": count,
            "created_at": knowledge_base.created_at,
        }
        for knowledge_base, count in rows
    ]


@router.post("", response_model=KnowledgeBaseOut, status_code=201)
async def create_knowledge_base(
    payload: KnowledgeBaseCreate, session: AsyncSession = Depends(get_session)
):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="知识库名称不能为空")
    knowledge_base = KnowledgeBase(name=name, description=payload.description)
    session.add(knowledge_base)
    try:
        await session.commit()
        await session.refresh(knowledge_base)
    except IntegrityError as error:
        await session.rollback()
        raise HTTPException(status_code=409, detail="同名知识库已存在") from error
    return {
        "id": knowledge_base.id,
        "name": knowledge_base.name,
        "description": knowledge_base.description,
        "document_count": 0,
        "created_at": knowledge_base.created_at,
    }
