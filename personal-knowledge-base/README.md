# 个人知识库 MVP

本项目计划先交付本地单用户 MVP：管理文档，导入 DOCX、Markdown 和文字型 PDF，进行基础语义检索，并在对话框中调用大模型回答和展示来源。

当前已完成仓库基础阶段，正在实现基础连接与本地文档管理。解析、检索和模型调用尚未实现。

## 当前技术

- 前端：Vue 3、TypeScript、Vite。
- 后端：Python 3.12+、FastAPI。
- 计划中的数据层：MySQL 保存业务元数据，Milvus 保存向量，本地目录保存原始文件。
- 计划中的语义检索：Embedding + Milvus 向量相似度检索。
- 模型 API 的提供商、模型和 Embedding 选型将在对应阶段确定。
- 服务按请求访问 MySQL/Milvus；启动与存活检查不会初始化数据库。Redis、Dramatiq 和 OSS 暂不接入。

## 目录

- `backend/`：FastAPI 服务，运行方式和模块边界见 `backend/README.md`。
- `frontend/`：Vue 应用，运行方式和页面计划见 `frontend/README.md`。
- `docs/ARCHITECTURE.md`：MVP 架构和数据链路。
- `docs/ROADMAP.md`：阶段任务和验收条件。
- `AGENTS.md`：项目约束与当前阶段范围。

## 本地开发

```powershell
cd backend
uv sync --extra dev
uv run pytest
uv run uvicorn app.main:app --reload
```

健康检查：`GET http://127.0.0.1:8000/api/health`

```powershell
cd frontend
npm ci
npm run dev
npm run build
```

本地数据目录和数据库配置示例见根目录 `.env.example`。`/api/health` 为存活检查；`/api/ready` 检查依赖连接状态。
