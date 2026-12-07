<script setup lang="ts">
import { onMounted, ref } from 'vue'

interface DocumentItem {
  id: string
  title: string
  filename: string
  file_type: string
  status: string
  error_message: string | null
  size_bytes: number
  created_at: string | null
}

const documents = ref<DocumentItem[]>([])
const loading = ref(false)
const uploading = ref(false)
const error = ref('')
const apiBase = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api'

async function refresh() {
  loading.value = true
  error.value = ''
  try {
    const response = await fetch(`${apiBase}/documents`)
    if (!response.ok) throw new Error('无法读取文档列表，请确认后端和数据库已启动。')
    documents.value = await response.json()
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '读取文档失败。'
  } finally {
    loading.value = false
  }
}

async function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  uploading.value = true
  error.value = ''
  const body = new FormData()
  body.append('file', file)
  try {
    const response = await fetch(`${apiBase}/documents`, { method: 'POST', body })
    if (!response.ok) {
      const result = await response.json().catch(() => ({}))
      throw new Error(result.detail ?? '上传失败。')
    }
    await refresh()
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '上传失败。'
  } finally {
    uploading.value = false
    input.value = ''
  }
}

async function remove(document: DocumentItem) {
  if (!window.confirm(`确定删除「${document.title}」吗？`)) return
  error.value = ''
  try {
    const response = await fetch(`${apiBase}/documents/${document.id}`, { method: 'DELETE' })
    if (!response.ok) throw new Error('删除失败。')
    documents.value = documents.value.filter((item) => item.id !== document.id)
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '删除失败。'
  }
}

function sizeLabel(bytes: number) {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

onMounted(refresh)
</script>

<template>
  <main class="layout">
    <header class="topbar">
      <a class="brand" href="#"><span class="brand-mark">知</span>个人知识库</a>
      <span class="phase">本地文档空间</span>
    </header>

    <section class="intro">
      <p class="eyebrow">YOUR PRIVATE LIBRARY</p>
      <h1>把重要的内容，<br /><em>收进自己的知识库。</em></h1>
      <p class="subhead">上传文档并集中管理。支持 DOCX、Markdown 和文字型 PDF。</p>
    </section>

    <section class="library" aria-labelledby="library-heading">
      <div class="section-heading">
        <div><p class="eyebrow">LIBRARY</p><h2 id="library-heading">我的文档 <span class="count">{{ documents.length }}</span></h2></div>
        <label class="upload-button" :class="{ disabled: uploading }">
          <input type="file" accept=".docx,.md,.pdf" :disabled="uploading" @change="upload" />
          <span>{{ uploading ? '正在上传…' : '＋ 上传文档' }}</span>
        </label>
      </div>

      <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      <div v-if="loading && !documents.length" class="empty">正在读取文档…</div>
      <div v-else-if="!documents.length" class="empty">
        <div class="empty-icon">↥</div><strong>这里还没有文档</strong>
        <span>选择一份文件，开始整理你的个人知识。</span>
      </div>
      <div v-else class="document-list">
        <article v-for="item in documents" :key="item.id" class="document-row">
          <div class="file-icon" :class="item.file_type">{{ item.file_type === 'pdf' ? 'PDF' : item.file_type === 'docx' ? 'DOC' : 'MD' }}</div>
          <div class="doc-info"><strong>{{ item.title }}</strong><span>{{ item.filename }} · {{ sizeLabel(item.size_bytes) }}</span></div>
          <span class="status"><i></i>{{ item.error_message ? '导入失败' : item.status === 'pending' ? '等待处理' : item.status }}</span>
          <button class="delete-button" :aria-label="`删除${item.title}`" @click="remove(item)">删除</button>
        </article>
      </div>
      <p class="footnote">当前仅保存文档和导入状态；文本解析与检索将在后续阶段启用。</p>
    </section>
    <footer>你的文件保存在本机配置的知识库目录中。</footer>
  </main>
</template>
