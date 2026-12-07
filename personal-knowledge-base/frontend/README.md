# 前端

Vue 3、TypeScript、Vite 单页应用。

## 当前状态

当前提供基础文档管理界面：上传 DOCX/Markdown/PDF、查看导入状态和元数据、删除文档。解析、检索和对话功能在后续阶段实现。

## 运行

```powershell
npm ci
npm run dev
npm run build
```

`src/main.ts` 是应用入口，`src/App.vue` 是根组件，`src/style.css` 提供全局样式。默认 API 地址为 `http://127.0.0.1:8000/api`，可通过 `VITE_API_BASE_URL` 覆盖。
