from functools import lru_cache

from pymilvus import CollectionSchema, DataType, FieldSchema, MilvusClient

from app.core.config import get_settings


@lru_cache
def get_milvus_client() -> MilvusClient:
    settings = get_settings()
    return MilvusClient(
        uri=f"{'https' if settings.milvus_secure else 'http'}://{settings.milvus_host}:{settings.milvus_port}",
        token=settings.milvus_token or None,
        db_name=settings.milvus_database,
    )


def create_collection_schema(vector_dimension: int | None = None) -> CollectionSchema:
    dimension = vector_dimension or get_settings().milvus_vector_dimension
    return CollectionSchema(
        fields=[
            FieldSchema("chunk_id", DataType.VARCHAR, is_primary=True, max_length=36),
            FieldSchema("document_id", DataType.VARCHAR, max_length=36),
            FieldSchema("version_id", DataType.VARCHAR, max_length=36),
            FieldSchema("knowledge_base_id", DataType.VARCHAR, max_length=36),
            FieldSchema("embedding", DataType.FLOAT_VECTOR, dim=dimension),
        ],
        description="Knowledge base chunk vectors",
    )


def ensure_collection(client: MilvusClient | None = None) -> None:
    """Explicit provisioning operation; never invoked by app startup or health checks."""
    settings = get_settings()
    active_client = client or get_milvus_client()
    if not active_client.has_collection(settings.milvus_collection):
        active_client.create_collection(
            collection_name=settings.milvus_collection,
            schema=create_collection_schema(),
            consistency_level="Strong",
        )
    if not active_client.list_indexes(
        collection_name=settings.milvus_collection, field_name="embedding"
    ):
        index_params = active_client.prepare_index_params()
        index_params.add_index(
            field_name="embedding",
            index_type="AUTOINDEX",
            metric_type="COSINE",
        )
        active_client.create_index(
            collection_name=settings.milvus_collection,
            index_params=index_params,
        )


def ensure_database_and_collection() -> None:
    """Explicitly provision the configured Milvus database and collection."""
    settings = get_settings()
    uri = f"{'https' if settings.milvus_secure else 'http'}://{settings.milvus_host}:{settings.milvus_port}"
    admin = MilvusClient(uri=uri, token=settings.milvus_token or None)
    try:
        if settings.milvus_database not in admin.list_databases():
            admin.create_database(db_name=settings.milvus_database)
    finally:
        admin.close()
    ensure_collection()
