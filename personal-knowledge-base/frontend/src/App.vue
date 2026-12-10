<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import mammoth from 'mammoth/mammoth.browser'

interface DocumentItem {
  id: string
  knowledge_base_id: string
  title: string
  filename: string
  file_type: string
  status: string
  error_message: string | null
  size_bytes: number
  created_at: string | null
}

interface ChunkSource {
  page?: number
  paragraph?: number
  line?: number
  heading?: string | null
  part?: number
}

interface ChunkLocator extends ChunkSource {
  sources?: ChunkSource[]
}

interface DocumentChunk {
  id: string
  ordinal: number
  text: string
  locator: ChunkLocator | null
}

interface KnowledgeBaseItem {
  id: string
  name: string
  description: string | null
  document_count: number
  created_at: string | null
}

const documents = ref<DocumentItem[]>([])
const knowledgeBases = ref<KnowledgeBaseItem[]>([])
const activeKnowledgeBaseId = ref('')
const knowledgeBaseMenuOpen = ref(false)
const createDialogOpen = ref(false)
const creatingKnowledgeBase = ref(false)
const newKnowledgeBaseName = ref('')
const newKnowledgeBaseDescription = ref('')
const previewDocument = ref<DocumentItem | null>(null)
const previewObjectUrl = ref('')
const previewText = ref('')
const previewLoading = ref(false)
const previewError = ref('')
const chunkDocument = ref<DocumentItem | null>(null)
const documentChunks = ref<DocumentChunk[]>([])
const chunksLoading = ref(false)
const chunksError = ref('')
const loading = ref(false)
const uploading = ref(false)
const backendUnavailable = ref(false)
const query = ref('')
const activeFilter = ref('全部')
const openActionMenuId = ref<string | null>(null)
const ingestingDocumentIds = ref(new Set<string>())
const notice = ref('')
const apiBase = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api'
const filters = ['全部', 'PDF', 'DOCX', 'Markdown']
const selectedKnowledgeBase = computed(() =>
  knowledgeBases.value.find((library) => library.id === activeKnowledgeBaseId.value),
)
const previewIsPdf = computed(() => previewDocument.value?.file_type === 'pdf')
const filteredDocuments = computed(() =>
  documents.value.filter((doc) => {
    const matchesQuery = `${doc.title} ${doc.filename}`
      .toLowerCase()
      .includes(query.value.trim().toLowerCase())
    const selectedType =
      activeFilter.value === 'PDF' ? 'pdf' : activeFilter.value === 'DOCX' ? 'docx' : 'markdown'
    return matchesQuery && (activeFilter.value === '全部' || doc.file_type === selectedType)
  }),
)
const readyCount = computed(() => documents.value.filter((doc) => doc.status === 'ready').length)
const todayLabel = new Intl.DateTimeFormat('en-US', {
  weekday: 'long',
  month: 'long',
  day: 'numeric',
  year: 'numeric',
})
  .format(new Date())
  .toUpperCase()

async function refresh() {
  loading.value = true
  notice.value = ''
  try {
    const response = await fetch(`${apiBase}/knowledge-bases`)
    if (!response.ok)
      throw new Error(`读取知识库失败（HTTP ${response.status}）。请检查后端和 MySQL 配置。`)
    knowledgeBases.value = await response.json()
    if (!knowledgeBases.value.length) throw new Error('暂时没有可用知识库，请检查数据库迁移状态。')
    if (!knowledgeBases.value.some((library) => library.id === activeKnowledgeBaseId.value)) {
      activeKnowledgeBaseId.value = knowledgeBases.value[0].id
    }
    await loadDocuments(activeKnowledgeBaseId.value)
    backendUnavailable.value = false
  } catch (reason) {
    documents.value = []
    knowledgeBases.value = []
    backendUnavailable.value = true
    notice.value =
      reason instanceof Error && !(reason instanceof TypeError)
        ? reason.message
        : '无法连接后端。请启动 FastAPI，并确认 MySQL 已配置且已执行数据库迁移。'
  } finally {
    loading.value = false
  }
}

async function loadDocuments(knowledgeBaseId: string) {
  const response = await fetch(
    `${apiBase}/documents?knowledge_base_id=${encodeURIComponent(knowledgeBaseId)}`,
  )
  if (!response.ok) throw new Error(`读取文档失败（HTTP ${response.status}）。`)
  documents.value = await response.json()
}

async function selectKnowledgeBase(knowledgeBase: KnowledgeBaseItem) {
  activeKnowledgeBaseId.value = knowledgeBase.id
  knowledgeBaseMenuOpen.value = false
  loading.value = true
  notice.value = ''
  try {
    await loadDocuments(knowledgeBase.id)
    backendUnavailable.value = false
  } catch (reason) {
    documents.value = []
    backendUnavailable.value = true
    notice.value = reason instanceof Error ? reason.message : '读取文档失败。'
  } finally {
    loading.value = false
  }
}

async function createKnowledgeBase() {
  const name = newKnowledgeBaseName.value.trim()
  if (!name) return
  creatingKnowledgeBase.value = true
  notice.value = ''
  try {
    const response = await fetch(`${apiBase}/knowledge-bases`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name,
        description: newKnowledgeBaseDescription.value.trim() || null,
      }),
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail ?? '创建知识库失败。')
    const library = result as KnowledgeBaseItem
    knowledgeBases.value.push(library)
    activeKnowledgeBaseId.value = library.id
    documents.value = []
    createDialogOpen.value = false
    knowledgeBaseMenuOpen.value = false
    newKnowledgeBaseName.value = ''
    newKnowledgeBaseDescription.value = ''
    backendUnavailable.value = false
    notice.value = `已创建「${library.name}」。`
  } catch (reason) {
    backendUnavailable.value = reason instanceof TypeError
    notice.value = backendUnavailable.value
      ? '无法连接后端，请确认 FastAPI 和 MySQL 正常运行。'
      : reason instanceof Error
        ? reason.message
        : '创建知识库失败。'
  } finally {
    creatingKnowledgeBase.value = false
  }
}

function openCreateDialog() {
  createDialogOpen.value = true
  knowledgeBaseMenuOpen.value = false
}

function closePreview() {
  if (previewObjectUrl.value) URL.revokeObjectURL(previewObjectUrl.value)
  previewDocument.value = null
  previewObjectUrl.value = ''
  previewText.value = ''
  previewError.value = ''
  previewLoading.value = false
}

async function openPreview(document: DocumentItem) {
  openActionMenuId.value = null
  closePreview()
  previewDocument.value = document
  previewLoading.value = true
  const url = `${apiBase}/documents/${document.id}/preview?knowledge_base_id=${encodeURIComponent(document.knowledge_base_id)}`
  try {
    const response = await fetch(url)
    if (!response.ok) {
      const result = await response.json().catch(() => ({}))
      throw new Error(result.detail ?? `打开预览失败（HTTP ${response.status}）。`)
    }
    const file = await response.blob()
    previewObjectUrl.value = URL.createObjectURL(file)
    if (document.file_type === 'markdown') {
      previewText.value = await file.text()
    } else if (document.file_type === 'docx') {
      const result = await mammoth.extractRawText({ arrayBuffer: await file.arrayBuffer() })
      previewText.value = result.value
    }
  } catch (reason) {
    previewError.value = reason instanceof Error ? reason.message : '无法打开文档预览。'
  } finally {
    previewLoading.value = false
  }
}

function closeChunkDetails() {
  chunkDocument.value = null
  documentChunks.value = []
  chunksError.value = ''
  chunksLoading.value = false
}

async function openChunkDetails(document: DocumentItem) {
  openActionMenuId.value = null
  chunkDocument.value = document
  documentChunks.value = []
  chunksError.value = ''
  chunksLoading.value = true
  try {
    const params = new URLSearchParams({ knowledge_base_id: document.knowledge_base_id })
    const response = await fetch(
      `${apiBase}/documents/${document.id}/chunks?${params.toString()}`,
    )
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail ?? `读取切分详情失败（HTTP ${response.status}）。`)
    documentChunks.value = result as DocumentChunk[]
  } catch (reason) {
    chunksError.value = reason instanceof Error ? reason.message : '读取切分详情失败。'
  } finally {
    chunksLoading.value = false
  }
}

function chunkLocation(chunk: DocumentChunk) {
  const sources: ChunkSource[] = chunk.locator?.sources ?? (chunk.locator ? [chunk.locator] : [])
  if (!sources.length) return '未记录原文位置'
  const values = (items: number[]) => {
    const unique = [...new Set(items)]
    const visible = unique.slice(0, 4).join('、')
    return unique.length > 4 ? `${visible} 等 ${unique.length} 处` : visible
  }
  const pages = sources.flatMap((source) => (source.page ? [source.page] : []))
  if (pages.length) return `PDF 第 ${values(pages)} 页`
  const paragraphs = sources.flatMap((source) =>
    source.paragraph ? [source.paragraph] : [],
  )
  if (paragraphs.length) return `DOCX 段落 ${values(paragraphs)}`
  const lines = sources.flatMap((source) => (source.line ? [source.line] : []))
  const headings = [...new Set(sources.flatMap((source) => (source.heading ? [source.heading] : [])))]
  const position = lines.length ? `Markdown 第 ${values(lines)} 行` : 'Markdown'
  const headingLabel = headings.slice(0, 3).join(' / ')
  return headings.length
    ? `${headingLabel}${headings.length > 3 ? ' 等' : ''} · ${position}`
    : position
}

function toggleActionMenu(documentId: string) {
  openActionMenuId.value = openActionMenuId.value === documentId ? null : documentId
}

async function ingest(document: DocumentItem) {
  openActionMenuId.value = null
  if (ingestingDocumentIds.value.has(document.id)) return
  ingestingDocumentIds.value.add(document.id)
  notice.value = `正在解析并索引「${document.title}」…`
  try {
    const response = await fetch(`${apiBase}/documents/${document.id}/ingest`, { method: 'POST' })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail ?? `入库失败（HTTP ${response.status}）。`)
    const updated = result as DocumentItem
    documents.value = documents.value.map((item) => (item.id === updated.id ? updated : item))
    notice.value = `「${document.title}」已完成入库。`
  } catch (reason) {
    try {
      const response = await fetch(`${apiBase}/documents/${document.id}`)
      if (response.ok) {
        const updated = (await response.json()) as DocumentItem
        documents.value = documents.value.map((item) => (item.id === updated.id ? updated : item))
      }
    } catch {
      // Keep the original ingestion error visible.
    }
    notice.value = reason instanceof Error ? reason.message : '文档入库失败。'
  } finally {
    const active = new Set(ingestingDocumentIds.value)
    active.delete(document.id)
    ingestingDocumentIds.value = active
  }
}

async function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  uploading.value = true
  notice.value = ''
  const body = new FormData()
  body.append('file', file)
  body.append('knowledge_base_id', activeKnowledgeBaseId.value)
  try {
    const response = await fetch(`${apiBase}/documents`, { method: 'POST', body })
    if (!response.ok) {
      const result = await response.json().catch(() => ({}))
      throw new Error(
        result.detail ?? `上传失败（HTTP ${response.status}）。请检查后端和 MySQL 配置。`,
      )
    }
    const document = (await response.json()) as DocumentItem
    documents.value.unshift(document)
    const currentLibrary = selectedKnowledgeBase.value
    if (currentLibrary) currentLibrary.document_count += 1
    backendUnavailable.value = false
    notice.value = '文档已加入知识库。'
  } catch (reason) {
    backendUnavailable.value = reason instanceof TypeError
    notice.value = backendUnavailable.value
      ? '无法连接后端。请启动 FastAPI，并确认 MySQL 已配置且已执行数据库迁移。'
      : reason instanceof Error
        ? reason.message
        : '上传失败。'
  } finally {
    uploading.value = false
    input.value = ''
  }
}

async function remove(document: DocumentItem) {
  if (!window.confirm(`确定删除「${document.title}」吗？`)) return
  openActionMenuId.value = null
  try {
    const response = await fetch(`${apiBase}/documents/${document.id}`, { method: 'DELETE' })
    if (!response.ok) throw new Error('删除失败。')
    documents.value = documents.value.filter((item) => item.id !== document.id)
    const currentLibrary = selectedKnowledgeBase.value
    if (currentLibrary)
      currentLibrary.document_count = Math.max(0, currentLibrary.document_count - 1)
  } catch (reason) {
    backendUnavailable.value = reason instanceof TypeError
    notice.value = backendUnavailable.value
      ? '无法连接后端，请确认 FastAPI 和 MySQL 正常运行。'
      : reason instanceof Error
        ? reason.message
        : '删除失败。'
  }
}

function sizeLabel(bytes: number) {
  return bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`
}
function fileLabel(type: string) {
  return type === 'pdf' ? 'PDF' : type === 'docx' ? 'DOC' : 'MD'
}

onMounted(refresh)
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <a class="brand" href="#"
        ><span class="brand-mark">知</span><span>知间 <small>PERSONAL LIBRARY</small></span></a
      >
      <div class="side-label">工作空间</div>
      <nav class="nav-list">
        <a class="nav-item active" href="#library"
          ><span class="nav-icon">▤</span>文档库
          <span class="nav-count">{{ documents.length }}</span></a
        >
        <a class="nav-item muted" href="#assistant" @click.prevent
          ><span class="nav-icon">✳</span>知识问答 <span class="soon">即将开放</span></a
        >
      </nav>
      <div class="side-label library-switch-label">知识库</div>
      <div class="knowledge-switcher">
        <button
          class="knowledge-switch-button"
          :aria-expanded="knowledgeBaseMenuOpen"
          @click="knowledgeBaseMenuOpen = !knowledgeBaseMenuOpen"
        >
          <span class="knowledge-mark">◈</span>
          <span class="knowledge-selected">{{ selectedKnowledgeBase?.name ?? '选择知识库' }}</span>
          <span class="knowledge-chevron">⌄</span>
        </button>
        <div v-if="knowledgeBaseMenuOpen" class="knowledge-menu">
          <div class="menu-heading">切换知识库</div>
          <button
            v-for="library in knowledgeBases"
            :key="library.id"
            class="knowledge-option"
            :class="{ chosen: library.id === activeKnowledgeBaseId }"
            @click="selectKnowledgeBase(library)"
          >
            <span class="option-mark">◈</span>
            <span class="option-copy"
              ><strong>{{ library.name }}</strong
              ><small>{{ library.document_count }} 份文档</small></span
            >
            <span v-if="library.id === activeKnowledgeBaseId" class="option-check">✓</span>
          </button>
          <button class="create-library-option" @click="openCreateDialog">
            <span>＋</span> 创建自定义知识库
          </button>
        </div>
      </div>
      <div class="side-hint">每个知识库独立管理自己的文档</div>
      <div class="sidebar-bottom">
        <div class="storage-icon">⌂</div>
        <strong>你的知识，安心存放</strong>
        <p>文件保存在本机配置的知识库目录中。</p>
        <span class="local-badge"><i></i>本地空间</span>
      </div>
    </aside>

    <main class="main-area">
      <header class="topbar">
        <div class="breadcrumb">
          {{ selectedKnowledgeBase?.name ?? '知识空间' }} <span>/</span> <b>文档库</b>
        </div>
        <div class="top-actions">
          <span class="demo-pill" v-if="backendUnavailable"><i></i>后端未连接</span
          ><button class="avatar" aria-label="个人资料">知</button>
        </div>
      </header>
      <div class="content-wrap">
        <section class="welcome-row">
          <div>
            <p class="eyebrow">{{ todayLabel }} <span class="sparkle">✳</span></p>
            <h1>把灵感收好，<em>让知识生长。</em></h1>
            <p class="welcome-copy">所有值得记住的事，都有一个自己的位置。</p>
          </div>
          <div class="welcome-art" aria-hidden="true">
            <span class="art-sun"></span><span class="art-book book-back"></span
            ><span class="art-book book-front"></span><span class="art-leaf">⌁</span>
          </div>
        </section>

        <section class="stats-grid" aria-label="知识库概况">
          <article class="stat-card">
            <span class="stat-icon sage">▤</span>
            <div>
              <span class="stat-label">收录文档</span
              ><strong>{{ documents.length }} <small>份</small></strong>
            </div>
            <span class="stat-foot">持续积累中</span>
          </article>
          <article class="stat-card">
            <span class="stat-icon blue">✧</span>
            <div>
              <span class="stat-label">已整理</span
              ><strong>{{ readyCount }} <small>份</small></strong>
            </div>
            <span class="stat-foot">可以开始探索</span>
          </article>
          <article class="stat-card">
            <span class="stat-icon peach">↗</span>
            <div>
              <span class="stat-label">最近更新</span
              ><strong class="date-stat">{{ documents[0]?.created_at ?? '—' }}</strong>
            </div>
            <span class="stat-foot">最近一次添加</span>
          </article>
        </section>

        <section id="library" class="library-card">
          <div class="library-head">
            <div>
              <div class="title-line">
                <h2>{{ selectedKnowledgeBase?.name ?? '我的文档' }}</h2>
                <span class="count-badge">{{ filteredDocuments.length }}</span>
              </div>
              <p>{{ selectedKnowledgeBase?.description || '收集、整理，随时找回重要内容' }}</p>
            </div>
            <label class="upload-button" :class="{ busy: uploading }"
              ><input
                type="file"
                accept=".docx,.md,.pdf"
                :disabled="uploading"
                @change="upload"
              /><span class="plus">＋</span>{{ uploading ? '正在添加…' : '添加文档' }}</label
            >
          </div>
          <div class="toolbar">
            <div class="search-box">
              <span>⌕</span
              ><input
                v-model="query"
                type="search"
                placeholder="搜索文档名称…"
                aria-label="搜索文档"
              /><kbd>⌘ K</kbd>
            </div>
            <div class="filter-list">
              <button
                v-for="filter in filters"
                :key="filter"
                :class="{ selected: activeFilter === filter }"
                @click="activeFilter = filter"
              >
                {{ filter }}
              </button>
            </div>
            <button class="sort-button" title="按最近添加排序">↕ <span>最近添加</span></button>
          </div>
          <p v-if="notice" class="notice" :class="{ demo: backendUnavailable }">
            <span>{{ backendUnavailable ? 'ⓘ' : '✓' }}</span>{{ notice
            }}<button v-if="backendUnavailable" class="retry-button" @click="refresh">
              重新连接</button
            ><button aria-label="关闭提示" @click="notice = ''">×</button>
          </p>
          <div v-if="loading && !documents.length" class="loading-state">正在准备你的知识空间…</div>
          <div v-else-if="!filteredDocuments.length" class="empty-state">
            <div class="empty-symbol">⌕</div>
            <strong>{{ documents.length ? '没有找到匹配的文档' : '你的知识库还空着' }}</strong><span
              >试试其他关键词，或添加一份新文档。</span
            >
          </div>
          <div v-else class="doc-table">
            <div class="table-header">
              <span>名称</span><span>类型</span><span>状态</span><span>添加日期</span><span></span>
            </div>
            <article v-for="item in filteredDocuments" :key="item.id" class="doc-row">
              <div
                class="doc-name doc-name-clickable"
                role="button"
                tabindex="0"
                :aria-label="`预览${item.title}`"
                @click="openPreview(item)"
                @keydown.enter.prevent="openPreview(item)"
                @keydown.space.prevent="openPreview(item)"
              >
                <div class="file-icon" :class="item.file_type">{{ fileLabel(item.file_type) }}</div>
                <div class="doc-copy">
                  <strong>{{ item.title }}</strong><span
                    >{{ item.filename }} <i>·</i> {{ sizeLabel(item.size_bytes) }}</span
                  >
                </div>
              </div>
              <span class="category"
                ><i
                  :class="`dot dot-${Math.max(0, filters.slice(1).indexOf(fileLabel(item.file_type)))}`"
                ></i
                >{{ fileLabel(item.file_type) }}</span
              ><span class="status-tag" :class="item.status === 'ready' ? 'done' : 'pending'"
                ><i></i
                >{{
                  item.error_message
                    ? '导入失败'
                    : item.status === 'pending'
                      ? '等待处理'
                      : item.status === 'processing'
                        ? '处理中'
                      : item.status
                }}</span
              ><span class="date-cell">{{ item.created_at?.slice(0, 10) }}</span>
              <div class="doc-actions">
                <div class="primary-doc-actions">
                  <button
                    class="row-action ingest-action"
                    :disabled="ingestingDocumentIds.has(item.id) || item.status === 'processing'"
                    @click="ingest(item)"
                  >
                    {{ item.status === 'ready' ? '重新入库' : '入库' }}
                  </button>
                  <button
                    class="row-action chunks-action"
                    :disabled="item.status !== 'ready'"
                    @click="openChunkDetails(item)"
                  >切分详情</button>
                  <button class="row-action preview-action" @click="openPreview(item)">预览</button>
                  <button class="row-action delete-action" @click="remove(item)">删除</button>
                </div>
                <button
                  class="row-more-button"
                  :aria-label="`更多操作：${item.title}`"
                  :aria-expanded="openActionMenuId === item.id"
                  title="更多操作"
                  @click.stop="toggleActionMenu(item.id)"
                >
                  ⋯
                </button>
                <div v-if="openActionMenuId === item.id" class="doc-action-menu" @click.stop>
                  <button
                    :disabled="ingestingDocumentIds.has(item.id) || item.status === 'processing'"
                    @click="ingest(item)"
                  >
                    {{ item.status === 'ready' ? '重新入库' : '入库' }}
                  </button>
                  <button :disabled="item.status !== 'ready'" @click="openChunkDetails(item)">
                    切分详情
                  </button>
                  <button @click="openPreview(item)">预览</button>
                  <button class="delete-menu-action" @click="remove(item)">删除</button>
                </div>
              </div>
            </article>
          </div>
          <div class="table-footer">
            <span
              >显示 <b>{{ filteredDocuments.length }}</b> 份文档</span
            ><span class="footer-hint"
              >支持 DOCX、Markdown、文字型 PDF <span>·</span> 单个文件最大 20 MB</span
            >
          </div>
        </section>

        <section id="assistant" class="assistant-card">
          <div class="assistant-icon">✳</div>
          <div class="assistant-text">
            <span class="assistant-kicker">YOUR KNOWLEDGE, IN CONVERSATION</span>
            <h3>让知识库回答你的问题</h3>
            <p>文档整理完成后，你可以用自然语言探索自己的知识。</p>
          </div>
          <div class="assistant-preview">
            <span>试着问问</span>
            <div>“我最近收集了哪些关于专注的想法？” <b>↗</b></div>
          </div>
          <span class="coming-soon">即将开放</span>
        </section>
        <footer class="page-footer">
          <span>知间 <i>·</i> 为自己的知识留一盏灯</span><span>本地优先，安心使用 <b>✳</b></span>
        </footer>
      </div>
    </main>

    <div v-if="createDialogOpen" class="modal-backdrop" @click.self="createDialogOpen = false">
      <form class="create-library-modal" @submit.prevent="createKnowledgeBase">
        <button
          class="modal-close"
          type="button"
          aria-label="关闭"
          @click="createDialogOpen = false"
        >
          ×
        </button>
        <p class="eyebrow">NEW KNOWLEDGE LIBRARY</p>
        <h2>创建知识库</h2>
        <p class="modal-description">按主题整理文档，为之后的知识问答准备独立空间。</p>
        <label class="form-field">
          <span>知识库名称</span>
          <input
            v-model="newKnowledgeBaseName"
            maxlength="80"
            required
            autofocus
            placeholder="例如：医学问答"
          />
        </label>
        <label class="form-field">
          <span>说明 <small>选填</small></span>
          <textarea
            v-model="newKnowledgeBaseDescription"
            maxlength="255"
            rows="3"
            placeholder="简单描述这个知识库的用途"
          />
        </label>
        <div class="modal-actions">
          <button type="button" class="cancel-button" @click="createDialogOpen = false">
            取消
          </button>
          <button
            type="submit"
            class="confirm-button"
            :disabled="creatingKnowledgeBase || !newKnowledgeBaseName.trim()"
          >
            {{ creatingKnowledgeBase ? '正在创建…' : '创建知识库' }}
          </button>
        </div>
      </form>
    </div>

    <div
      v-if="previewDocument"
      class="modal-backdrop preview-backdrop"
      tabindex="-1"
      @click.self="closePreview"
      @keydown.esc.window="closePreview"
    >
      <section
        class="preview-dialog"
        role="dialog"
        aria-modal="true"
        :aria-label="`预览${previewDocument.title}`"
      >
        <header class="preview-header">
          <div class="file-icon" :class="previewDocument.file_type">
            {{ fileLabel(previewDocument.file_type) }}
          </div>
          <div class="preview-heading">
            <strong>{{ previewDocument.title }}</strong>
            <span
              >{{ previewDocument.filename }} · {{ sizeLabel(previewDocument.size_bytes) }}</span
            >
          </div>
          <a
            v-if="previewObjectUrl"
            class="preview-download"
            :href="previewObjectUrl"
            :download="previewDocument.filename"
            >下载原件</a
          >
          <button class="modal-close" aria-label="关闭预览" @click="closePreview">×</button>
        </header>
        <div class="preview-content">
          <div v-if="previewLoading" class="preview-message">正在打开文档…</div>
          <div v-else-if="previewError" class="preview-message preview-error">
            {{ previewError }}
          </div>
          <iframe
            v-else-if="previewIsPdf && previewObjectUrl"
            class="pdf-preview"
            :src="previewObjectUrl"
            :title="`预览${previewDocument.filename}`"
          ></iframe>
          <pre v-else-if="previewText" class="text-preview">{{ previewText }}</pre>
          <div v-else class="preview-message">文档没有可显示的文字内容。</div>
        </div>
      </section>
    </div>

    <div
      v-if="chunkDocument"
      class="modal-backdrop preview-backdrop"
      tabindex="-1"
      @click.self="closeChunkDetails"
      @keydown.esc.window="closeChunkDetails"
    >
      <section
        class="preview-dialog chunks-dialog"
        role="dialog"
        aria-modal="true"
        :aria-label="`${chunkDocument.title}切分详情`"
      >
        <header class="preview-header">
          <div class="file-icon" :class="chunkDocument.file_type">
            {{ fileLabel(chunkDocument.file_type) }}
          </div>
          <div class="preview-heading">
            <strong>{{ chunkDocument.title }} · 切分详情</strong>
            <span>{{ chunkDocument.filename }} · 共 {{ documentChunks.length }} 个片段</span>
          </div>
          <button class="modal-close" aria-label="关闭切分详情" @click="closeChunkDetails">
            ×
          </button>
        </header>
        <div class="preview-content chunks-content">
          <div v-if="chunksLoading" class="preview-message">正在读取片段…</div>
          <div v-else-if="chunksError" class="preview-message preview-error">
            {{ chunksError }}
          </div>
          <div v-else-if="!documentChunks.length" class="preview-message">
            暂无切分片段，请重新入库后查看。
          </div>
          <div v-else class="chunks-list">
            <article v-for="chunk in documentChunks" :key="chunk.id" class="chunk-card">
              <header>
                <strong>片段 {{ chunk.ordinal + 1 }}</strong>
                <span>{{ chunkLocation(chunk) }}</span>
              </header>
              <pre class="chunk-text">{{ chunk.text }}</pre>
            </article>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>
