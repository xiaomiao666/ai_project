<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import mammoth from 'mammoth/mammoth.browser'

interface DocumentItem {
  id: string
  knowledge_base_id: string
  title: string
  filename: string
  file_type: string
  status: string
  error_message: string | null
  progress: number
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

interface ChatSource {
  source_id: string
  document_id: string
  chunk_id: string
  title: string
  filename: string
  file_type: string
  ordinal: number
  locator: ChunkLocator | null
  location: string
  excerpt: string
  score: number
}

interface ChatMessage {
  id: string
  sequence?: number
  role: 'user' | 'assistant'
  content: string
  sources: ChatSource[]
  created_at?: string
}

interface ConversationItem {
  id: string
  knowledge_base_id: string
  title: string
  created_at: string
  updated_at: string
}

interface PromptItem {
  id: string
  name: string
  purpose: string
  role: string
  content: string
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
const focusedChunkId = ref('')
const chatQuestion = ref('')
const chatMessages = ref<ChatMessage[]>([])
const chatBusy = ref(false)
const chatError = ref('')
let activeChatRequest = 0
const conversations = ref<ConversationItem[]>([])
const activeConversationId = ref('')
const conversationsLoading = ref(false)
const creatingConversation = ref(false)
const promptItems = ref<PromptItem[]>([])
const promptsLoading = ref(false)
const promptsError = ref('')
type AppPage = 'documents' | 'chat' | 'prompts'
const activePage = ref<AppPage>('documents')
const loading = ref(false)
const uploading = ref(false)
const backendUnavailable = ref(false)
const query = ref('')
const activeFilter = ref('全部')
const openActionMenuId = ref<string | null>(null)
const ingestingDocumentIds = ref(new Set<string>())
const selectedDocumentIds = ref(new Set<string>())
const currentPage = ref(1)
const pageSize = 10
const newestFirst = ref(true)
const bulkBusy = ref(false)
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
const sortedDocuments = computed(() =>
  [...filteredDocuments.value].sort((a, b) => {
    const left = a.created_at ? Date.parse(a.created_at) : 0
    const right = b.created_at ? Date.parse(b.created_at) : 0
    return newestFirst.value ? right - left : left - right
  }),
)
const pageCount = computed(() => Math.max(1, Math.ceil(sortedDocuments.value.length / pageSize)))
const pageDocuments = computed(() =>
  sortedDocuments.value.slice((currentPage.value - 1) * pageSize, currentPage.value * pageSize),
)
const pageStart = computed(() => (sortedDocuments.value.length ? (currentPage.value - 1) * pageSize + 1 : 0))
const pageEnd = computed(() => Math.min(currentPage.value * pageSize, sortedDocuments.value.length))
const selectedDocuments = computed(() =>
  documents.value.filter((doc) => selectedDocumentIds.value.has(doc.id)),
)
const selectablePageIds = computed(() =>
  pageDocuments.value.filter((doc) => doc.status !== 'processing').map((doc) => doc.id),
)
const pageFullySelected = computed(
  () => selectablePageIds.value.length > 0 && selectablePageIds.value.every((id) => selectedDocumentIds.value.has(id)),
)
const selectedCount = computed(() => selectedDocuments.value.length)
const readyCount = computed(() => documents.value.filter((doc) => doc.status === 'ready').length)
watch(() => [query.value, activeFilter.value, activeKnowledgeBaseId.value], () => { currentPage.value = 1 })
watch(pageCount, (count) => { if (currentPage.value > count) currentPage.value = count })
watch(activeKnowledgeBaseId, () => {
  activeChatRequest += 1
  chatBusy.value = false
  chatMessages.value = []
  chatError.value = ''
  conversations.value = []
  activeConversationId.value = ''
  if (activePage.value === 'chat' && activeKnowledgeBaseId.value) {
    void loadConversations(activeKnowledgeBaseId.value)
  }
})
const todayLabel = new Intl.DateTimeFormat('en-US', {
  weekday: 'long',
  month: 'long',
  day: 'numeric',
  year: 'numeric',
})
  .format(new Date())
  .toUpperCase()

function pageFromHash(): AppPage {
  const page = globalThis.location.hash.replace(/^#\/?/, '').split('?')[0]
  return page === 'chat' || page === 'prompts' ? page : 'documents'
}

function syncPageFromHash() {
  activePage.value = pageFromHash()
}

function navigatePage(page: AppPage) {
  globalThis.location.hash = `/${page}`
}

watch(activePage, (page) => {
  if (page === 'chat' && activeKnowledgeBaseId.value && !conversations.value.length) {
    void loadConversations(activeKnowledgeBaseId.value)
  }
  if (page === 'prompts' && !promptItems.value.length) void loadPrompts()
})

async function loadConversations(knowledgeBaseId: string) {
  conversationsLoading.value = true
  chatError.value = ''
  try {
    const response = await fetch(
      `${apiBase}/chat/conversations?knowledge_base_id=${encodeURIComponent(knowledgeBaseId)}`,
    )
    const result = await response.json().catch(() => [])
    if (!response.ok) throw new Error(result.detail ?? '读取对话列表失败。')
    conversations.value = result as ConversationItem[]
    if (!conversations.value.some((item) => item.id === activeConversationId.value)) {
      activeConversationId.value = ''
      chatMessages.value = []
    }
  } catch (reason) {
    chatError.value = reason instanceof Error ? reason.message : '读取对话列表失败。'
  } finally {
    conversationsLoading.value = false
  }
}

async function createConversation() {
  if (!activeKnowledgeBaseId.value || creatingConversation.value) return
  activeChatRequest += 1
  chatBusy.value = false
  creatingConversation.value = true
  chatError.value = ''
  try {
    const response = await fetch(`${apiBase}/chat/conversations`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ knowledge_base_id: activeKnowledgeBaseId.value }),
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail ?? '创建对话失败。')
    const conversation = result as ConversationItem
    conversations.value = [conversation, ...conversations.value]
    activeConversationId.value = conversation.id
    chatMessages.value = []
    chatQuestion.value = ''
    await nextTick()
    globalThis.document.getElementById('chat-question')?.focus()
  } catch (reason) {
    chatError.value = reason instanceof Error ? reason.message : '创建对话失败。'
  } finally {
    creatingConversation.value = false
  }
}

async function selectConversation(conversation: ConversationItem) {
  activeChatRequest += 1
  activeConversationId.value = conversation.id
  chatMessages.value = []
  chatError.value = ''
  chatBusy.value = false
  const queryParams = new URLSearchParams({
    knowledge_base_id: conversation.knowledge_base_id,
  })
  try {
    const response = await fetch(
      `${apiBase}/chat/conversations/${conversation.id}?${queryParams.toString()}`,
    )
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail ?? '读取对话记录失败。')
    if (activeConversationId.value === conversation.id) {
      chatMessages.value = result.messages as ChatMessage[]
    }
  } catch (reason) {
    chatError.value = reason instanceof Error ? reason.message : '读取对话记录失败。'
  }
}

async function loadPrompts() {
  promptsLoading.value = true
  promptsError.value = ''
  try {
    const response = await fetch(`${apiBase}/chat/prompts`)
    const result = await response.json().catch(() => [])
    if (!response.ok) throw new Error(result.detail ?? '读取提示词失败。')
    promptItems.value = result as PromptItem[]
  } catch (reason) {
    promptsError.value = reason instanceof Error ? reason.message : '读取提示词失败。'
  } finally {
    promptsLoading.value = false
  }
}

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
  selectedDocumentIds.value = new Set()
  knowledgeBaseMenuOpen.value = false
  loading.value = true
  notice.value = ''
  try {
    await loadDocuments(knowledgeBase.id)
    backendUnavailable.value = false
  } catch (reason) {
    documents.value = []
    selectedDocumentIds.value = new Set()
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
  focusedChunkId.value = ''
  chunksError.value = ''
  chunksLoading.value = false
}

async function openChunkDetails(document: DocumentItem, focusId = '') {
  openActionMenuId.value = null
  chunkDocument.value = document
  focusedChunkId.value = focusId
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
    if (focusId) {
      await nextTick()
      globalThis.document
        .getElementById(`chunk-${focusId}`)
        ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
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

async function openSource(source: ChatSource) {
  try {
    const response = await fetch(`${apiBase}/documents/${source.document_id}`)
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail ?? '来源文档已不可用。')
    await openChunkDetails(result as DocumentItem, source.chunk_id)
  } catch (reason) {
    chatError.value = reason instanceof Error ? reason.message : '无法打开来源片段。'
  }
}

function suggestQuestion(question: string) {
  chatQuestion.value = question
  globalThis.document.getElementById('chat-question')?.focus()
}

async function sendQuestion() {
  const question = chatQuestion.value.trim()
  if (!question || chatBusy.value || !activeKnowledgeBaseId.value || !activeConversationId.value) return
  const knowledgeBaseId = activeKnowledgeBaseId.value
  const conversationId = activeConversationId.value
  const requestId = ++activeChatRequest
  const messageId = `${Date.now()}-${Math.random().toString(36).slice(2)}`
  chatMessages.value.push({ id: messageId, role: 'user', content: question, sources: [] })
  chatQuestion.value = ''
  chatError.value = ''
  chatBusy.value = true
  try {
    const response = await fetch(`${apiBase}/chat/conversations/${conversationId}/messages`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        question,
      }),
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail ?? `问答失败（HTTP ${response.status}）。`)
    if (requestId !== activeChatRequest || knowledgeBaseId !== activeKnowledgeBaseId.value) return
    chatMessages.value.push(result as ChatMessage)
    await loadConversations(knowledgeBaseId)
  } catch (reason) {
    if (requestId === activeChatRequest) {
      chatError.value = reason instanceof Error ? reason.message : '问答服务暂不可用。'
    }
  } finally {
    if (requestId === activeChatRequest) chatBusy.value = false
  }
}

function toggleActionMenu(documentId: string) {
  openActionMenuId.value = openActionMenuId.value === documentId ? null : documentId
}

function toggleDocumentSelection(documentId: string) {
  const selected = new Set(selectedDocumentIds.value)
  if (selected.has(documentId)) selected.delete(documentId)
  else selected.add(documentId)
  selectedDocumentIds.value = selected
}

function togglePageSelection() {
  const selected = new Set(selectedDocumentIds.value)
  if (pageFullySelected.value) selectablePageIds.value.forEach((id) => selected.delete(id))
  else selectablePageIds.value.forEach((id) => selected.add(id))
  selectedDocumentIds.value = selected
}

function toggleSort() {
  newestFirst.value = !newestFirst.value
}

async function ingest(document: DocumentItem, showNotice = true): Promise<boolean> {
  openActionMenuId.value = null
  if (ingestingDocumentIds.value.has(document.id)) return false
  const ingesting = new Set(ingestingDocumentIds.value)
  ingesting.add(document.id)
  ingestingDocumentIds.value = ingesting
  const selected = new Set(selectedDocumentIds.value)
  selected.delete(document.id)
  selectedDocumentIds.value = selected
  documents.value = documents.value.map((item) =>
    item.id === document.id ? { ...item, status: 'processing', progress: 1 } : item,
  )
  if (showNotice) notice.value = `正在解析并索引「${document.title}」…`
  let succeeded = false
  const poll = async () => {
    try {
      const response = await fetch(`${apiBase}/documents/${document.id}`)
      if (!response.ok) return
      const updated = (await response.json()) as DocumentItem
      documents.value = documents.value.map((item) => (item.id === updated.id ? updated : item))
    } catch {
      // Keep showing the last known progress while the ingest request is active.
    }
  }
  const timer = window.setInterval(() => void poll(), 700)
  try {
    const response = await fetch(`${apiBase}/documents/${document.id}/ingest`, { method: 'POST' })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail ?? `入库失败（HTTP ${response.status}）。`)
    const updated = result as DocumentItem
    documents.value = documents.value.map((item) => (item.id === updated.id ? updated : item))
    succeeded = true
    if (showNotice) notice.value = `「${document.title}」已完成入库。`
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
    if (showNotice) notice.value = reason instanceof Error ? reason.message : '文档入库失败。'
  } finally {
    window.clearInterval(timer)
    const active = new Set(ingestingDocumentIds.value)
    active.delete(document.id)
    ingestingDocumentIds.value = active
  }
  return succeeded
}

async function ingestSelected() {
  if (bulkBusy.value) return
  const targets = selectedDocuments.value.filter((document) => document.status !== 'processing')
  if (!targets.length) return
  if (targets.length > 100) {
    notice.value = '一次最多批量处理 100 份文档。'
    return
  }
  bulkBusy.value = true
  const failures: string[] = []
  for (const [index, document] of targets.entries()) {
    notice.value = `正在批量入库 ${index + 1}/${targets.length}：${document.title}`
    if (!(await ingest(document, false))) failures.push(document.title)
  }
  selectedDocumentIds.value = new Set()
  notice.value = failures.length
    ? `批量处理完成，${targets.length - failures.length} 份成功，${failures.length} 份失败：${failures.join('、')}`
    : `批量处理完成，${targets.length} 份文档已入库。`
  bulkBusy.value = false
}

async function deleteSelected() {
  if (bulkBusy.value || !selectedDocuments.value.length) return
  const targets = [...selectedDocuments.value]
  if (targets.length > 100) {
    notice.value = '一次最多批量删除 100 份文档。'
    return
  }
  if (!window.confirm(`确定删除选中的 ${targets.length} 份文档吗？`)) return
  bulkBusy.value = true
  try {
    const response = await fetch(`${apiBase}/documents/batch`, {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        knowledge_base_id: activeKnowledgeBaseId.value,
        document_ids: targets.map((document) => document.id),
      }),
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail ?? '批量删除失败。')
    const ids = new Set(targets.map((document) => document.id))
    documents.value = documents.value.filter((document) => !ids.has(document.id))
    selectedDocumentIds.value = new Set()
    const currentLibrary = selectedKnowledgeBase.value
    if (currentLibrary)
      currentLibrary.document_count = Math.max(0, currentLibrary.document_count - result.deleted_count)
    notice.value = `已删除 ${result.deleted_count} 份文档。`
  } catch (reason) {
    notice.value = reason instanceof Error ? reason.message : '批量删除失败。'
  } finally {
    bulkBusy.value = false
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
    currentPage.value = 1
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
    const selected = new Set(selectedDocumentIds.value)
    selected.delete(document.id)
    selectedDocumentIds.value = selected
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

onMounted(() => {
  if (!globalThis.location.hash) globalThis.location.hash = '/documents'
  syncPageFromHash()
  globalThis.addEventListener('hashchange', syncPageFromHash)
  void refresh()
})
onUnmounted(() => globalThis.removeEventListener('hashchange', syncPageFromHash))
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <a class="brand" href="#/documents"
        ><span class="brand-mark">知</span><span>知间 <small>PERSONAL LIBRARY</small></span></a
      >
      <div class="side-label">工作空间</div>
      <nav class="nav-list">
        <a class="nav-item" :class="{ active: activePage === 'documents' }" href="#/documents"
          ><span class="nav-icon">▤</span>文档库
          <span class="nav-count">{{ documents.length }}</span></a
        >
        <a class="nav-item" :class="{ active: activePage === 'chat' }" href="#/chat"
          ><span class="nav-icon">✳</span>知识问答</a
        >
        <a class="nav-item" :class="{ active: activePage === 'prompts' }" href="#/prompts"
          ><span class="nav-icon">⌘</span>提示词</a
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
      <div class="side-hint">{{ activePage === 'chat' ? '对话按知识库分别保存' : '每个知识库独立管理自己的文档' }}</div>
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
          {{ selectedKnowledgeBase?.name ?? '知识空间' }} <span>/</span>
          <b>{{ activePage === 'chat' ? '知识问答' : activePage === 'prompts' ? '提示词' : '文档库' }}</b>
        </div>
        <div class="top-actions">
          <span class="demo-pill" v-if="backendUnavailable"><i></i>后端未连接</span
          ><button class="avatar" aria-label="个人资料">知</button>
        </div>
      </header>
      <div class="content-wrap">
        <template v-if="activePage === 'documents'">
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
            <button class="sort-button" @click="toggleSort">
              {{ newestFirst ? '↓' : '↑' }} <span>{{ newestFirst ? '最近添加' : '最早添加' }}</span>
            </button>
          </div>
          <div class="selection-toolbar">
            <button :disabled="!selectablePageIds.length" @click="togglePageSelection">
              {{ pageFullySelected ? '取消本页选择' : '选择本页' }}
            </button>
            <div v-if="selectedCount" class="bulk-actions">
              <span>已选 {{ selectedCount }} 份</span>
              <button :disabled="bulkBusy" @click="ingestSelected">
                {{ bulkBusy ? '批量处理中…' : '批量入库 / 重新入库' }}
              </button>
              <button class="bulk-delete" :disabled="bulkBusy" @click="deleteSelected">
                批量删除
              </button>
              <button class="clear-selection" :disabled="bulkBusy" @click="selectedDocumentIds = new Set()">
                取消选择
              </button>
            </div>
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
            <article v-for="item in pageDocuments" :key="item.id" class="doc-row">
              <div class="doc-name">
                <input
                  class="row-select"
                  type="checkbox"
                  :aria-label="`选择${item.title}`"
                  :checked="selectedDocumentIds.has(item.id)"
                  :disabled="item.status === 'processing' || bulkBusy"
                  @change="toggleDocumentSelection(item.id)"
                />
                <button class="doc-name-preview" :aria-label="`预览${item.title}`" @click="openPreview(item)">
                  <div class="file-icon" :class="item.file_type">{{ fileLabel(item.file_type) }}</div>
                  <div class="doc-copy">
                    <strong>{{ item.title }}</strong><span
                      >{{ item.filename }} <i>·</i> {{ sizeLabel(item.size_bytes) }}</span
                    >
                  </div>
                </button>
              </div>
              <span class="category"
                ><i
                  :class="`dot dot-${Math.max(0, filters.slice(1).indexOf(fileLabel(item.file_type)))}`"
                ></i
                >{{ fileLabel(item.file_type) }}</span
              ><div class="status-cell"><span class="status-tag" :class="item.status === 'ready' ? 'done' : 'pending'"
                ><i></i
                >{{
                  item.error_message
                    ? '导入失败'
                    : item.status === 'pending'
                      ? '等待处理'
                      : item.status === 'processing'
                        ? '处理中'
                      : item.status
                }}</span><div v-if="item.status === 'processing'" class="ingest-progress" :aria-label="`入库进度 ${item.progress}%`"><i :style="{ width: `${item.progress}%` }"></i></div><small v-if="item.status === 'processing'" class="progress-label">{{ item.progress }}%</small></div
              ><span class="date-cell">{{ item.created_at?.slice(0, 10) }}</span>
              <div class="doc-actions">
                <div class="primary-doc-actions">
                  <button
                    class="row-action ingest-action"
                    :disabled="bulkBusy || ingestingDocumentIds.has(item.id) || item.status === 'processing'"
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
                  <button
                    class="row-action delete-action"
                    :disabled="bulkBusy || item.status === 'processing'"
                    @click="remove(item)"
                  >删除</button>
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
                    :disabled="bulkBusy || ingestingDocumentIds.has(item.id) || item.status === 'processing'"
                    @click="ingest(item)"
                  >
                    {{ item.status === 'ready' ? '重新入库' : '入库' }}
                  </button>
                  <button :disabled="item.status !== 'ready'" @click="openChunkDetails(item)">
                    切分详情
                  </button>
                  <button @click="openPreview(item)">预览</button>
                  <button
                    class="delete-menu-action"
                    :disabled="bulkBusy || item.status === 'processing'"
                    @click="remove(item)"
                  >删除</button>
                </div>
              </div>
            </article>
          </div>
          <div class="table-footer">
            <span>显示 <b>{{ pageStart }}–{{ pageEnd }}</b> / {{ sortedDocuments.length }} 份文档</span>
            <div v-if="pageCount > 1" class="pagination-controls">
              <button :disabled="currentPage === 1" @click="currentPage--">上一页</button>
              <span>{{ currentPage }} / {{ pageCount }}</span>
              <button :disabled="currentPage === pageCount" @click="currentPage++">下一页</button>
            </div>
            <span class="footer-hint"
              >支持 DOCX、Markdown、文字型 PDF <span>·</span> 单个文件最大 20 MB</span
            >
          </div>
        </section>
        <footer class="page-footer">
          <span>知间 <i>·</i> 为自己的知识留一盏灯</span><span>本地优先，安心使用 <b>✳</b></span>
        </footer>
        </template>
        <template v-else-if="activePage === 'chat'">
        <section class="chat-page-intro">
          <p class="eyebrow">KNOWLEDGE Q&amp;A <span class="sparkle">✳</span></p>
          <h1>在你的知识库里，<em>寻找答案。</em></h1>
          <p>每个对话独立保存，切换知识库即可切换问答主题。</p>
        </section>
        <div class="chat-workspace">
          <aside class="conversation-sidebar">
            <div class="conversation-list-head">
              <div><strong>对话</strong><span>{{ conversations.length }}</span></div>
              <button :disabled="creatingConversation || !activeKnowledgeBaseId" @click="createConversation">
                {{ creatingConversation ? '创建中…' : '＋ 新对话' }}
              </button>
            </div>
            <p v-if="conversationsLoading" class="conversation-list-empty">正在读取对话…</p>
            <p v-else-if="!conversations.length" class="conversation-list-empty">这个知识库还没有对话</p>
            <button
              v-for="conversation in conversations"
              :key="conversation.id"
              class="conversation-item"
              :class="{ selected: conversation.id === activeConversationId }"
              @click="selectConversation(conversation)"
            >
              <strong>{{ conversation.title }}</strong>
              <small>{{ conversation.updated_at?.slice(0, 16).replace('T', ' ') }}</small>
            </button>
          </aside>
        <section id="assistant" class="chat-panel">
          <header class="chat-header">
            <div class="assistant-icon">✳</div>
            <div>
              <span class="assistant-kicker">KNOWLEDGE Q&amp;A</span>
              <h3>{{ selectedKnowledgeBase?.name ?? '知识库' }}问答</h3>
              <p>回答只依据当前知识库中已入库的文档，并附上来源片段。</p>
            </div>
            <span class="chat-model-badge">Qwen3.8 Max</span>
          </header>
          <div class="chat-transcript" aria-live="polite">
            <div v-if="!activeConversationId && !chatBusy" class="chat-empty">
              <strong>先创建或选择一个对话</strong>
              <span>对话记录会按知识库分别保存在 MySQL 中。</span>
              <button @click="createConversation">＋ 新建对话</button>
            </div>
            <div v-if="activeConversationId && !chatMessages.length && !chatBusy" class="chat-empty">
              <strong>想从这份知识库中了解什么？</strong>
              <span>可以试试这些问题</span>
              <div class="suggested-questions">
                <button @click="suggestQuestion('这份知识库中最重要的内容有哪些？')">
                  这份知识库中最重要的内容有哪些？
                </button>
                <button @click="suggestQuestion('请总结相关文档中的关键步骤。')">
                  请总结相关文档中的关键步骤。
                </button>
              </div>
            </div>
            <article
              v-for="message in chatMessages"
              :key="message.id"
              class="chat-message"
              :class="message.role"
            >
              <span class="message-role">{{ message.role === 'user' ? '你' : '知识助手' }}</span>
              <p>{{ message.content }}</p>
              <div v-if="message.sources.length" class="chat-sources">
                <span class="sources-label">参考来源</span>
                <button
                  v-for="source in message.sources"
                  :key="source.source_id"
                  class="chat-source"
                  @click="openSource(source)"
                >
                  <span class="source-id">{{ source.source_id }}</span>
                  <strong>{{ source.title }}</strong>
                  <small>{{ source.location }}</small>
                  <span class="source-excerpt">{{ source.excerpt }}</span>
                  <span class="source-open">查看片段 ↗</span>
                </button>
              </div>
            </article>
            <div v-if="chatBusy" class="chat-thinking"><i></i>正在检索资料并整理回答…</div>
            <p v-if="chatError" class="chat-error">{{ chatError }}</p>
          </div>
          <form class="chat-composer" @submit.prevent="sendQuestion">
            <textarea
              id="chat-question"
              v-model="chatQuestion"
              maxlength="2000"
              rows="2"
              :disabled="chatBusy || !selectedKnowledgeBase || !activeConversationId"
              placeholder="输入关于当前知识库的问题…"
              @keydown.ctrl.enter.prevent="sendQuestion"
              @keydown.meta.enter.prevent="sendQuestion"
            ></textarea>
            <button type="submit" :disabled="chatBusy || !chatQuestion.trim() || !activeConversationId">
              {{ chatBusy ? '检索中…' : '发送' }} <span>↑</span>
            </button>
          </form>
          <p class="chat-footnote">仅根据当前选择的知识库回答；证据不足时会明确说明无法确定。</p>
        </section>
        </div>
        <footer class="page-footer">
          <span>知间 <i>·</i> 为自己的知识留一盏灯</span><span>本地优先，安心使用 <b>✳</b></span>
        </footer>
        </template>
        <template v-else>
          <section class="prompt-page-intro">
            <p class="eyebrow">PROMPT LIBRARY <span class="sparkle">⌘</span></p>
            <h1>提示词，<em>透明可见。</em></h1>
            <p>这里展示知识问答实际发送给模型的提示词模板。</p>
          </section>
          <p v-if="promptsError" class="notice demo">{{ promptsError }}</p>
          <div v-if="promptsLoading" class="loading-state">正在读取提示词…</div>
          <section v-else class="prompt-list">
            <article v-for="prompt in promptItems" :key="prompt.id" class="prompt-card">
              <header>
                <div><span>{{ prompt.role.toUpperCase() }}</span><h2>{{ prompt.name }}</h2></div>
                <code>{{ prompt.id }}</code>
              </header>
              <p>{{ prompt.purpose }}</p>
              <pre>{{ prompt.content }}</pre>
            </article>
          </section>
          <footer class="page-footer">
            <span>知间 <i>·</i> 提示词目录</span><span>{{ promptItems.length }} 个已注册模板</span>
          </footer>
        </template>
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
              <article
                v-for="chunk in documentChunks"
                :id="`chunk-${chunk.id}`"
                :key="chunk.id"
                class="chunk-card"
                :class="{ focused: focusedChunkId === chunk.id }"
              >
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
