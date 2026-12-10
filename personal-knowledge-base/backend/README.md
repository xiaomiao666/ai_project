# 后端

FastAPI 单体应用，Python 3.12+，依赖由本目录 `pyproject.toml` 和 `uv.lock` 管理。

## 当前状态

当前包含 MySQL/Milvus 连接封装、Alembic 迁移、知识库列表与创建 API、本地文档上传/列表/详情/预览/删除，以及 `/api/health` 和 `/api/ready`。文档关联 MySQL 中的知识库；原文件保存在配置目录。入库按钮会同步解析 PDF、DOCX、Markdown，切分文本，调用百炼 `text-embedding-v4`（1024 维），并将正文/定位保存在 MySQL、向量及知识库过滤字段写入 Milvus。语义检索和模型回答尚未实现。

## 运行

```powershell
uv sync --extra dev
uv run pytest
uv run uvicorn app.main:app --reload
```

模块按功能放入 `app/`：`api` 管路由，`core` 管配置，其他业务模块在对应阶段建立。测试放在 `tests/`。

根目录 `.env.example` 是数据库、Milvus、本地文件和模型 API 配置模板。不要提交实际密钥或本地文件数据。

## 第二阶段初始化

配置根目录 `.env` 后，先确认目标数据库地址和库名，再手动执行 `uv run alembic upgrade head`。回滚当前迁移使用 `uv run alembic downgrade base`（会删除本迁移创建的四张表及其中数据）。`uv run python -m app.infrastructure.provision_milvus` 会显式创建配置的 Milvus Database/Collection；服务启动和健康检查均不会创建 schema。

- `GET /api/health` 只检查进程存活，不连接依赖。
- `GET /api/ready` 试连 MySQL 和 Milvus，失败返回 `degraded` 和依赖状态；不会初始化依赖。
- 上传支持 `.docx`、`.md`、`.pdf`，默认最大 20 MiB。上传后状态为 `pending`，需要在文档操作栏点击“入库”。
- 入库 API：`POST /api/documents/{document_id}/ingest`。需在后端 `.env` 配置 `EMBEDDING_API_KEY`；使用 `text-embedding-v4`、1024 维。解析/向量化同步执行，扫描版 PDF 暂不支持。
- 切分详情 API：`GET /api/documents/{document_id}/chunks?knowledge_base_id=...`，只返回该知识库下文档的片段正文、序号和定位信息。
- 文档列表/详情的 `progress` 字段用于展示当前入库进度；进度在当前 API 进程内更新，服务重启不保留瞬时进度。
- 批量删除 API：`DELETE /api/documents/batch`，要求传入当前知识库 ID 和文档 ID 列表，单次最多 100 份。
- Milvus Collection 必须包含 `chunk_id`、`document_id`、`version_id`、`knowledge_base_id`、1024 维 `embedding` 字段及 COSINE 向量索引。`uv run python -m app.infrastructure.provision_milvus` 显式创建缺少的 Collection/索引，不会删除现有 Collection；旧 Collection 如结构不符，需先备份再由操作者手动重建。
- `GET/POST /api/knowledge-bases` 用于列出和创建知识库；文档上传可传 `knowledge_base_id`，列表可用相同参数限定知识库。
- 本地文件目录由 `FILES_DIR` 指定；API 不接收路径。

第二阶段知识库迁移 `0002_knowledge_bases` 新增知识库表，并把现有文档关联到默认“个人知识库”。升级：`uv run alembic upgrade head`。回滚到上一版：`uv run alembic downgrade 0001_document_library`；回滚会删除知识库分类和关联字段，但不删除原始文档、文档记录或文件。不要回滚到 `base`，第一版迁移的 downgrade 会删除文档业务表及其中数据。
