import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid5

import pymupdf
from docx import Document as DocxDocument
from openai import OpenAI

from app.core.config import Settings
from app.infrastructure.milvus import get_milvus_client

CHUNK_CHARACTERS = 1200
CHUNK_OVERLAP = 150
CHUNK_NAMESPACE = UUID("6d581c94-7f26-40f1-8769-f7613462c251")


@dataclass(frozen=True)
class TextUnit:
    text: str
    locator: dict


@dataclass(frozen=True)
class PreparedChunk:
    id: str
    text: str
    locator_json: str


def extract_units(path: Path, file_type: str) -> list[TextUnit]:
    if file_type == "pdf":
        with pymupdf.open(path) as pdf:
            units = [
                TextUnit(page.get_text("text").strip(), {"page": number})
                for number, page in enumerate(pdf, start=1)
            ]
    elif file_type == "docx":
        doc = DocxDocument(path)
        units = [
            TextUnit(paragraph.text.strip(), {"paragraph": number})
            for number, paragraph in enumerate(doc.paragraphs, start=1)
        ]
    elif file_type == "markdown":
        text = path.read_text(encoding="utf-8-sig")
        headings: list[tuple[int, str]] = []
        units = []
        block: list[str] = []
        block_start = 1

        def flush_block() -> None:
            if block:
                heading_path = " > ".join(title for _, title in headings)
                content = "\n".join(block)
                units.append(
                    TextUnit(
                        f"{heading_path}\n{content}" if heading_path else content,
                        {"line": block_start, "heading": heading_path or None},
                    )
                )
                block.clear()

        for number, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                flush_block()
                continue
            if stripped.replace(" ", "") in {"---", "***", "___"}:
                flush_block()
                continue
            if stripped.startswith("#"):
                flush_block()
                level = len(stripped) - len(stripped.lstrip("#"))
                heading = stripped[level:].strip()
                headings = [(depth, title) for depth, title in headings if depth < level]
                if heading:
                    headings.append((level, heading))
                continue
            if not block:
                block_start = number
            block.append(stripped)
        flush_block()
    else:
        raise ValueError("不支持的文档格式")

    return [unit for unit in units if unit.text]


def split_units(units: list[TextUnit], version_id: str) -> list[PreparedChunk]:
    chunks: list[PreparedChunk] = []
    for unit_index, unit in enumerate(units):
        start = 0
        part = 0
        while start < len(unit.text):
            end = min(start + CHUNK_CHARACTERS, len(unit.text))
            content = unit.text[start:end].strip()
            if content:
                chunk_id = str(uuid5(CHUNK_NAMESPACE, f"{version_id}:{unit_index}:{part}"))
                locator = {**unit.locator, "part": part + 1}
                chunks.append(
                    PreparedChunk(chunk_id, content, json.dumps(locator, ensure_ascii=False))
                )
            if end == len(unit.text):
                break
            start = end - CHUNK_OVERLAP
            part += 1
    return chunks


def embed_chunks(
    texts: list[str],
    settings: Settings,
    progress_callback: Callable[[int], None] | None = None,
) -> list[list[float]]:
    if not settings.embedding_api_key:
        raise RuntimeError("尚未配置阿里云百炼 API Key（EMBEDDING_API_KEY）")
    if not settings.embedding_model or settings.embedding_model != "text-embedding-v4":
        raise RuntimeError("Embedding 模型需配置为 text-embedding-v4")
    if settings.embedding_vector_dimension != settings.milvus_vector_dimension:
        raise RuntimeError("百炼与 Milvus 向量维度配置不一致")

    client = OpenAI(
        api_key=settings.embedding_api_key,
        base_url=(
            settings.embedding_api_base_url or "https://dashscope.aliyuncs.com/compatible-mode/v1"
        ),
        timeout=60,
        max_retries=0,
    )
    vectors: list[list[float]] = []
    for offset in range(0, len(texts), 10):
        response = client.embeddings.create(
            model=settings.embedding_model,
            input=texts[offset : offset + 10],
            dimensions=settings.embedding_vector_dimension,
            extra_body={"text_type": "document"},
        )
        ordered = sorted(response.data, key=lambda item: item.index)
        vectors.extend(item.embedding for item in ordered)
        if progress_callback:
            progress_callback(10 + min(80, int(80 * len(vectors) / len(texts))))
    return vectors


def validate_collection(client, collection: str, dimension: int) -> None:
    description = client.describe_collection(collection_name=collection)
    fields = {field["name"]: field for field in description.get("fields", [])}
    required = {"chunk_id", "document_id", "version_id", "knowledge_base_id", "embedding"}
    missing = required - fields.keys()
    vector_field = fields.get("embedding", {})
    vector_dimension = vector_field.get("params", {}).get("dim")
    if missing or vector_dimension != dimension:
        missing_text = ", ".join(sorted(missing)) or "无"
        raise RuntimeError(
            "Milvus Collection 结构与入库配置不匹配。"
            f"缺少字段：{missing_text}；向量维度：{vector_dimension}（需要 {dimension}）。"
            "请先备份并按 backend/app/infrastructure/milvus.py 的 schema 重建 Collection。"
        )


def index_document(
    *,
    path: Path,
    file_type: str,
    document_id: str,
    version_id: str,
    knowledge_base_id: str,
    settings: Settings,
    progress_callback: Callable[[int], None] | None = None,
) -> list[PreparedChunk]:
    units = extract_units(path, file_type)
    if not units:
        raise ValueError("文档中没有提取到可入库的文字；扫描版 PDF 暂不支持")
    chunks = split_units(units, version_id)
    if progress_callback:
        progress_callback(5)
    client = get_milvus_client()
    if not client.has_collection(settings.milvus_collection):
        raise RuntimeError("Milvus Collection 不存在，请先按配置显式创建 Collection")
    validate_collection(client, settings.milvus_collection, settings.milvus_vector_dimension)
    if progress_callback:
        progress_callback(10)
    vectors = embed_chunks([chunk.text for chunk in chunks], settings, progress_callback)
    if len(vectors) != len(chunks):
        raise RuntimeError("Embedding 返回的向量数量不正确")

    entities = [
        {
            "chunk_id": chunk.id,
            "document_id": document_id,
            "version_id": version_id,
            "knowledge_base_id": knowledge_base_id,
            "embedding": vector,
        }
        for chunk, vector in zip(chunks, vectors, strict=True)
    ]
    client.upsert(collection_name=settings.milvus_collection, data=entities)
    if progress_callback:
        progress_callback(98)
    return chunks


def delete_document_vectors(document_id: str, settings: Settings) -> None:
    client = get_milvus_client()
    if client.has_collection(settings.milvus_collection):
        client.delete(
            collection_name=settings.milvus_collection,
            filter=f'document_id == "{document_id}"',
        )


def delete_chunk_vectors(chunk_ids: list[str], settings: Settings) -> None:
    if not chunk_ids:
        return
    client = get_milvus_client()
    if client.has_collection(settings.milvus_collection):
        ids = ", ".join(f'"{chunk_id}"' for chunk_id in chunk_ids)
        client.delete(
            collection_name=settings.milvus_collection,
            filter=f"chunk_id in [{ids}]",
        )
