from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_database: str = "knowledge_base"
    mysql_user: str = "root"
    mysql_password: str = ""
    mysql_pool_size: int = 5

    milvus_host: str = "127.0.0.1"
    milvus_port: int = 19530
    milvus_database: str = "my_knowledge"
    milvus_collection: str = "my_knowledge"
    milvus_token: str = ""
    milvus_secure: bool = False
    milvus_vector_dimension: int = 1024
    upload_max_bytes: int = 20 * 1024 * 1024

    files_dir: Path = Path("./data/files")

    chat_api_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    chat_api_key: str = ""
    chat_model: str = "qwen3.8-max"
    embedding_api_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    embedding_api_key: str = ""
    embedding_model: str = "text-embedding-v4"
    embedding_vector_dimension: int = 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
