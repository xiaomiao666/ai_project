# 个人知识库 MVP

本项目计划先交付本地单用户 MVP：管理文档，导入 DOCX、Markdown 和文字型 PDF，进行基础语义检索，并在对话框中调用大模型回答和展示来源。

当前已实现本地文档管理、解析入库和带来源的知识问答。问答对话按知识库隔离并保存在 MySQL 中；提示词可在前端查看。

## 当前技术

- 前端：Vue 3、TypeScript、Vite。
- 后端：Python 3.12+、FastAPI。
- 数据层：MySQL 保存文档、导入任务和片段定位；Milvus 保存向量及知识库过滤字段；本地目录保存原始文件。
- 基础索引：文档入库时使用阿里云百炼 `text-embedding-v4` 生成 1024 维向量。
- 知识问答使用阿里云百炼 `qwen3.8-max`；回答仅引用所选知识库中检索到的片段。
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
