from fastapi import APIRouter, Request
from sqlalchemy import text

from app.infrastructure.milvus import get_milvus_client

router = APIRouter(tags=["health"])


@router.get("/health")
async def liveness() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def readiness(request: Request) -> dict:
    checks = {"mysql": "unavailable", "milvus": "unavailable"}
    try:
        from app.infrastructure.database import get_session_factory

        async with get_session_factory()() as session:
            await session.execute(text("SELECT 1"))
        checks["mysql"] = "ok"
    except Exception:
        pass
    try:
        get_milvus_client().list_databases()
        checks["milvus"] = "ok"
    except Exception:
        pass
    ready = all(value == "ok" for value in checks.values())
    return {"status": "ready" if ready else "degraded", "checks": checks}
