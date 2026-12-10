from dataclasses import dataclass

from openai import OpenAI

from app.core.config import Settings
from app.infrastructure.milvus import get_milvus_client


@dataclass(frozen=True)
class VectorHit:
    chunk_id: str
    score: float


def embed_query(question: str, settings: Settings) -> list[float]:
    api_key = settings.embedding_api_key
    if not api_key:
        raise RuntimeError("未配置阿里云百炼 Embedding API Key")
    with OpenAI(
        api_key=api_key,
        base_url=settings.embedding_api_base_url
        or "https://dashscope.aliyuncs.com/compatible-mode/v1",
        timeout=60,
        max_retries=0,
    ) as client:
        response = client.embeddings.create(
            model=settings.embedding_model or "text-embedding-v4",
            input=[question],
            dimensions=settings.embedding_vector_dimension,
            extra_body={"text_type": "query"},
        )
    vector = response.data[0].embedding
    if len(vector) != settings.milvus_vector_dimension:
        raise RuntimeError("查询向量维度与 Milvus Collection 不一致")
    return vector


def search_vectors(
    *, vector: list[float], knowledge_base_id: str, settings: Settings, limit: int = 5
) -> list[VectorHit]:
    client = get_milvus_client()
    if not client.has_collection(settings.milvus_collection):
        raise RuntimeError("Milvus Collection 不存在")
    client.load_collection(collection_name=settings.milvus_collection)
    results = client.search(
        collection_name=settings.milvus_collection,
        data=[vector],
        anns_field="embedding",
        limit=limit,
        filter=f'knowledge_base_id == "{knowledge_base_id}"',
        output_fields=["chunk_id"],
        search_params={"metric_type": "COSINE", "params": {}},
    )
    return [
        VectorHit(chunk_id=str(hit["chunk_id"]), score=float(hit["distance"]))
        for hit in (results[0] if results else [])
    ]
