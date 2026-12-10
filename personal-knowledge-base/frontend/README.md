# 前端

Vue 3、TypeScript、Vite 单页应用。

## 当前状态

当前提供知识库与文档管理界面：切换主题知识库、创建自定义知识库、按当前库查看文档，上传 DOCX、Markdown 和 PDF，并点击文档打开只读浮窗预览。PDF 使用内嵌阅读器；Markdown 和 DOCX 展示纯文本预览。界面通过后端 API 操作；后端将原文件保存到 `FILES_DIR`，并把知识库、文档归属、版本和导入任务信息写入 MySQL。后端不可用时不会伪造上传成功，页面会提示检查后端、数据库配置和迁移状态。入库解析、检索和对话功能在后续阶段实现。

## 运行

```powershell
npm ci
npm run dev
npm run build
```

`src/main.ts` 是应用入口，`src/App.vue` 是根组件，`src/style.css` 提供全局样式。默认 API 地址为 `http://127.0.0.1:8000/api`，可通过 `VITE_API_BASE_URL` 覆盖。

上传前需先按 `backend/README.md` 配置后端环境并执行 `uv run alembic upgrade head`，再启动 FastAPI。服务不会在启动或上传时自动创建数据库表。
