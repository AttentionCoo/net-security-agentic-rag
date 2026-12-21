import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { ask, fetchKnowledge, removeDocument } from './api.js'
import { scopeInfo } from './utils/library.js'

const CACHE_KEY = 'anzhi.conversations.v1'

function loadConversations() {
  try {
    const data = JSON.parse(localStorage.getItem(CACHE_KEY) || '[]')
    return Array.isArray(data) ? data.filter(s => s.id && Array.isArray(s.turns)) : []
  } catch {
    return []
  }
}

export function useWorkspace() {
  const page = ref('chat')
  const sessions = ref(loadConversations())
  const activeId = ref(null)
  const draft = ref('')
  const scope = ref('all')
  const pending = ref(false)
  const info = ref(null)
  const unavailable = ref(false)
  const notice = ref('')
  const panel = ref(null)
  const mobileOpen = ref(false)
  const conversation = ref(null)
  const composer = ref(null)
  const current = computed(() => sessions.value.find(s => s.id === activeId.value))
  const documents = computed(() => info.value?.documents || [])
  const selected = computed(() => scopeInfo(scope.value, documents.value))
  const useModel = ref(false)
  const canUseModel = computed(() => !!info.value?.model_enabled && selected.value.available && !selected.value.private)
  const saved = computed(() => sessions.value.flatMap(s => s.turns.filter(t => t.starred)))
  const ready = computed(() => !!info.value && !unavailable.value)
  let controller
  let notificationTimer

  function notify(message) {
    notice.value = message
    clearTimeout(notificationTimer)
    notificationTimer = setTimeout(() => { notice.value = '' }, 3200)
  }
  function persist() {
    try {
      const clean = sessions.value.map(s => ({ ...s, turns: s.turns.filter(t => !t.pending) }))
        .filter(s => s.turns.length)
      localStorage.setItem(CACHE_KEY, JSON.stringify(clean))
    } catch {
      notify('本机存储空间不足，本次更改仅保留在当前页面。')
    }
  }
  async function refresh() {
    unavailable.value = false
    try {
      const next = await fetchKnowledge()
      if (info.value?.model_local !== next.model_local) useModel.value = !!next.model_local
      info.value = next
    } catch {
      unavailable.value = true
    }
  }
  function scrollToTurn() {
    nextTick(() => {
      const target = conversation.value?.querySelector('.turn:last-child')
      if (target) target.scrollIntoView({ block: 'start' })
    })
  }
  function go(target) {
    page.value = target
    mobileOpen.value = false
    panel.value = null
    if (target === 'chat') scrollToTurn()
  }
  function create(scopeId = 'all') {
    if (pending.value) return notify('请先等待当前提问完成，或停止生成。')
    activeId.value = null
    draft.value = ''
    scope.value = scopeId
    go('chat')
    nextTick(() => composer.value?.focus())
  }
  function openSession(session) {
    if (pending.value && current.value?.id !== session.id) return notify('请先停止当前提问。')
    activeId.value = session.id
    scope.value = session.turns.at(-1)?.scope || 'all'
    draft.value = ''
    go('chat')
  }
  function showReferences(answer, number) {
    panel.value = { type: 'sources', answer, number }
  }
  function inspect(doc) {
    panel.value = doc ? { type: 'document', id: doc.id, citation: doc.citation } : { type: 'help' }
  }
  function mark(turn) {
    turn.starred = !turn.starred
    persist()
    notify(turn.starred ? '回答已收藏' : '已取消收藏')
  }
  function removeSession(session) {
    if (pending.value && current.value?.id === session.id) return notify('请先停止当前提问。')
    panel.value = {
      type: 'confirm', title: '删除对话', message: '将移除此对话的所有问答和收藏。删除后无法恢复。',
      action: () => {
        sessions.value = sessions.value.filter(s => s.id !== session.id)
        if (activeId.value === session.id) { activeId.value = null; draft.value = ''; scope.value = 'all' }
        persist()
        notify('对话已删除')
      },
    }
  }
  function removeFile(doc) {
    panel.value = {
      type: 'confirm', title: '移除资料', message: '将永久移除“' + doc.title + '”及它的索引。已保存在本机历史中的问答摘录仍会保留，可通过删除对应对话清理。',
      action: async () => {
        await removeDocument(doc.id)
        await refresh()
        notify('资料已移除')
      },
    }
  }
  async function confirmAction() {
    const action = panel.value.action
    panel.value = null
    try { await action() }
    catch (error) { notify(error.message) }
  }
  async function imported(result) {
    panel.value = null
    await refresh()
    if (page.value === 'chat') {
      scope.value = result.document.id
      nextTick(() => composer.value?.focus())
    }
    notify(result.created ? '已导入资料，可立即提问' : '相同内容已存在，已使用原资料')
  }

  async function send(question, retry = null) {
    if (pending.value || !question.trim() || !ready.value) return
    const id = retry?.scope || scope.value
    const range = scopeInfo(id, documents.value)
    if (!range.available) return notify('原资料已不可用，请重新选择范围后提问。')
    // 重试保留原提问的限制。历史记录缺少明确授权时使用本地证据。
    const allowModel = !!info.value.model_enabled && useModel.value && !range.private &&
      (!retry || retry.allowModel === true && retry.localModel === info.value.model_local)
    if (!current.value) {
      const id = crypto.randomUUID()
      sessions.value.unshift({ id, title: question.slice(0, 48), turns: [], time: Date.now() })
      activeId.value = id
    }
    const session = current.value
    const original = retry && session.turns.at(-1) === retry ? session.turns.pop() : null
    const previous = session.turns.findLast(t => t.scope === id && t.result?.status === 'answered' &&
      (!allowModel || t.allowModel && t.localModel === info.value.model_local))
    session.time = Date.now()
    sessions.value.sort((a, b) => b.time - a.time)
    session.turns.push({ id: crypto.randomUUID(), question, scope: id, scopeTitle: range.title,
      allowModel, localModel: info.value.model_local, trace: [], pending: true, starred: !!original?.starred })
    const turn = session.turns.at(-1)
    if (!retry) draft.value = ''
    pending.value = true
    controller = new AbortController()
    scrollToTurn()
    try {
      turn.result = await ask({
        question, scope: id, previous_question: previous?.question || '', allow_model: allowModel,
      }, step => turn.trace.push(step), controller.signal)
      delete turn.trace
    } catch (error) {
      const message = error.name === 'AbortError' ? '已停止生成。' :
        error instanceof TypeError ? '无法连接问答服务，请稍后重试。' : error.message
      if (original?.result) {
        session.turns.splice(-1, 1, original)
        notify(message)
      } else turn.error = message
    } finally {
      turn.pending = false
      controller = null
      pending.value = false
      persist()
    }
  }
  function stop() { controller?.abort() }

  watch(page, () => { if (page.value === 'chat') scrollToTurn() })
  onMounted(refresh)
  onUnmounted(() => { clearTimeout(notificationTimer); stop() })
  return {
    page, sessions, current, draft, scope, pending, info, unavailable, notice, panel, mobileOpen, ready,
    conversation, composer, documents, saved, notify, refresh, go, create, openSession, send, stop,
    showReferences, inspect, mark, removeSession, removeFile, confirmAction, imported, selected, useModel, canUseModel,
  }
}
