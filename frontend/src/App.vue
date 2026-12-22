<script setup>
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import {
  ArrowUpRight, BookOpen, Bookmark, ChevronRight, CircleHelp, Database, FileUp, History,
  Layers, LockKeyhole, MessageSquareText, Moon, PanelLeft, Plus, RefreshCw, Search, ShieldCheck,
  Sparkles, Sun, Trash2, Workflow, X, Menu, CircleAlert, ArrowDown, LoaderCircle,
} from '@lucide/vue'
import { useWorkspace } from './useWorkspace.js'
import { suggestions } from './utils/library.js'
import AnswerTurn from './components/AnswerTurn.vue'
import ComposerBox from './components/ComposerBox.vue'
import DocumentDrawer from './components/DocumentDrawer.vue'
import ImportDialog from './components/ImportDialog.vue'
import KnowledgeView from './components/KnowledgeView.vue'
import OverlayPanel from './components/OverlayPanel.vue'
import ReferenceDrawer from './components/ReferenceDrawer.vue'

const {
  page, sessions, current, draft, scope, pending, info, unavailable, notice, panel, mobileOpen, ready,
  conversation, composer, documents, saved, notify, refresh, go, create, openSession, send, stop,
  showReferences, inspect, mark, removeSession, removeFile, confirmAction, imported, selected, useModel, canUseModel,
  refreshing, confirming, atBottom, updateScroll, scrollToLatest,
} = useWorkspace()
const group = ref(0)
const collapsed = ref(false)
const searching = ref(false)
const searchText = ref('')
const historySearch = ref(null)
const dark = ref(false)
try { dark.value = localStorage.getItem('anzhi.theme') === 'dark' } catch { /* 使用浅色默认值 */ }
watch(dark, value => {
  document.documentElement.dataset.theme = value ? 'dark' : 'light'
  try { localStorage.setItem('anzhi.theme', value ? 'dark' : 'light') } catch { /* 本次仍可切换主题 */ }
}, { immediate: true })

const navigation = [
  ['chat', '智能问答', MessageSquareText],
  ['knowledge', '知识库', BookOpen],
  ['saved', '我的收藏', Bookmark],
]
const pageTitle = computed(() => navigation.find(([id]) => id === page.value)?.[1])
const recent = computed(() => sessions.value.filter(session =>
  session.turns.some(turn => turn.question.toLowerCase().includes(searchText.value.trim().toLowerCase()))))
const modeHint = computed(() => {
  if (ready.value && !selected.value.available) return '原资料不可用，请重新选择资料范围'
  if (selected.value.private) return '范围含个人资料，仅使用本地证据'
  if (!canUseModel.value || !useModel.value) return '基于本地知识库回答，重要决策请核对原文'
  return info.value.model_local ? '本机模型辅助回答，重要决策请核对原文' : '问题与公共证据可发送至已配置的外部模型'
})
const status = computed(() => refreshing.value ? '正在连接…' : unavailable.value ? '服务未连接' : !info.value ? '连接中' :
  info.value.retrieval === 'hybrid' ? '混合检索在线' : '关键词检索在线')
const selectedDoc = computed(() => documents.value.find(d => d.id === scope.value))

function toggleSearch() {
  searching.value = !searching.value
  searchText.value = ''
  if (searching.value) nextTick(() => historySearch.value?.focus())
}
function keyboard(event) {
  if (panel.value || event.isComposing) return
  if (event.key === 'Escape') mobileOpen.value = false
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    create()
  }
}
document.addEventListener('keydown', keyboard)
onUnmounted(() => document.removeEventListener('keydown', keyboard))
</script>

<template>
  <div class="workspace" :class="{ collapsed, 'mobile-open': mobileOpen }">
    <button v-if="mobileOpen" class="nav-overlay" aria-label="关闭导航" @click="mobileOpen = false"></button>
    <aside class="sidebar">
      <div class="brand">
        <img src="/brand.svg" alt="" width="37" height="39"/>
        <b>安知</b><span>安全知识库</span>
        <button class="icon-btn mobile-only" aria-label="收起导航" @click="mobileOpen = false"><X :size="20"/></button>
      </div>
      <button class="new-chat" @click="create()">
        <Plus :size="19" :stroke-width="2.2"/>新建对话<kbd>Ctrl K</kbd>
      </button>
      <nav aria-label="工作区">
        <button v-for="[id, title, icon] in navigation" :key="id"
          :class="{ active: page === id }" :aria-current="page === id ? 'page' : undefined" @click="go(id)">
          <component :is="icon" :size="18"/>{{ title }}
          <span v-if="id === 'knowledge' && info" class="nav-count">{{ info.count }}</span>
          <span v-if="id === 'saved' && saved.length" class="nav-count">{{ saved.length }}</span>
        </button>
      </nav>
      <div class="history-heading"><span>最近对话</span>
        <button class="icon-btn" :title="searching ? '关闭搜索' : '搜索对话'" aria-label="搜索对话" :aria-expanded="searching" @click="toggleSearch">
          <component :is="searching ? X : Search" :size="16"/>
        </button>
      </div>
      <label v-if="searching" class="search-field side-search">
        <Search :size="15"/><input ref="historySearch" v-model="searchText" placeholder="搜索历史问题" aria-label="搜索历史问题" @keydown.esc.stop="toggleSearch"/>
      </label>
      <div class="history-list">
        <div v-if="!recent.length" class="history-empty">
          <History :size="22"/><span>{{ searching ? '没有匹配的对话' : '暂无对话记录' }}</span>
        </div>
        <div v-for="session in recent" :key="session.id" class="history-item"
          :class="{ active: page === 'chat' && session.id === current?.id }">
          <button :title="session.title" @click="openSession(session)">{{ session.title }}</button>
          <button class="icon-btn" title="删除对话" aria-label="删除对话" @click="removeSession(session)"><Trash2 :size="14"/></button>
        </div>
      </div>
      <button class="side-info" @click="go('knowledge')">
        <span class="side-db"><Database :size="18"/></span>
        <span><b>本地知识库</b><small>{{ info ? info.count + ' 份资料 · ' + info.chunks + ' 条证据' : status }}</small></span>
        <ChevronRight :size="16"/>
      </button>
    </aside>

    <main>
      <header class="topbar">
        <button class="icon-btn desktop-only" :title="collapsed ? '展开导航' : '收起导航'" aria-label="切换导航" @click="collapsed = !collapsed"><PanelLeft :size="19"/></button>
        <button class="icon-btn mobile-only" aria-label="展开导航" @click="mobileOpen = true"><Menu :size="21"/></button>
        <span class="bar-divider"></span>
        <h2>{{ pageTitle }}</h2>
        <span v-if="page === 'chat'" class="rag-label">Agentic RAG</span>
        <div class="grow"></div>
        <button class="status" :class="{ disconnected: !ready }" :disabled="refreshing" :aria-busy="refreshing" :title="unavailable ? '点击重新连接' : '查看运行方式'" @click="unavailable ? refresh() : inspect(null)">
          <LoaderCircle v-if="refreshing" class="spinning" :size="14"/><i v-else></i>{{ status }}
        </button>
        <span class="bar-divider"></span>
        <button class="icon-btn" :title="dark ? '浅色模式' : '深色模式'" aria-label="切换主题" @click="dark = !dark">
          <component :is="dark ? Sun : Moon" :size="19"/>
        </button>
        <button class="icon-btn" aria-label="使用帮助" title="使用帮助" @click="inspect(null)"><CircleHelp :size="19"/></button>
      </header>
      <div v-if="unavailable" class="offline" role="alert">
        <CircleAlert :size="16"/>知识服务暂时无法连接，请确认本地服务已启动。
        <button :disabled="refreshing" @click="refresh">{{ refreshing ? '正在重连…' : '重新连接' }}</button>
      </div>
      <template v-if="page === 'chat'">
        <section v-if="!current" class="welcome">
          <div class="welcome-box">
            <div class="intro">
              <img class="hero-shield" src="/shield.svg" alt="" />
              <h1>网络安全知识问答</h1>
              <p v-if="selectedDoc">正在查阅<span class="scope-name">{{ selectedDoc.title }}</span></p>
              <p v-else>从安全指南、法规和个人资料中检索证据，回答可追溯到原文</p>
            </div>
            <ComposerBox ref="composer" v-model="draft" v-model:scope="scope" :ready="ready"
              :documents="documents" @send="send" @upload="panel = { type: 'import' }"/>
            <section v-if="['all', 'public'].includes(scope)" class="suggestions">
              <div class="suggest-heading">
                <h3><Sparkles :size="17"/>推荐提问</h3>
                <button @click="group = (group + 1) % suggestions.length"><RefreshCw :size="14"/>换一批</button>
              </div>
              <div class="suggest-grid">
                <button v-for="[tag, text, icon, color] in suggestions[group]" :key="text" :disabled="!ready"
                  class="suggestion" @click="send(text)">
                  <i class="topic-icon" :class="color"><component :is="icon" :size="21"/></i>
                  <span><small>{{ tag }}</small><strong>{{ text }}</strong></span>
                  <ArrowUpRight class="question-arrow" :size="16"/>
                </button>
              </div>
            </section>
            <div v-else class="scope-info"><BookOpen :size="17"/>{{ selected.available ? '本次仅检索选定资料。' : '原资料已不可用。' }}<button @click="scope = 'all'">恢复全部范围</button></div>
          </div>
        </section>
        <template v-else>
          <div class="conversation-area">
            <div ref="conversation" class="conversation" @scroll.passive="updateScroll">
              <div class="chat-inner">
                <AnswerTurn v-for="(turn, index) in current.turns" :key="turn.id" :turn="turn"
                  :last="index === current.turns.length - 1" :busy="pending" @references="showReferences"
                  @again="turn => send(turn.question, turn)" @star="mark" @notice="notify"/>
              </div>
            </div>
            <Transition name="float">
              <button v-if="!atBottom" class="jump-latest" @click="scrollToLatest()"><ArrowDown :size="16"/>回到最新回答</button>
            </Transition>
          </div>
          <div class="composer-bottom">
            <ComposerBox ref="composer" v-model="draft" v-model:scope="scope" compact :busy="pending" :ready="ready"
              :documents="documents" @send="send" @stop="stop" @upload="panel = { type: 'import' }"/>
          </div>
        </template>
        <footer class="disclaimer">
          <ShieldCheck :size="14"/>{{ modeHint }}
          <button v-if="canUseModel" :disabled="pending" @click="useModel = !useModel">
            {{ useModel ? '仅用本地证据' : info.model_local ? '使用本机模型' : '启用外部模型' }}
          </button>
        </footer>
      </template>
      <div v-else-if="page === 'knowledge'" class="page-scroll">
        <KnowledgeView :documents="documents" :ready="ready" :loading="refreshing" @open="inspect" @upload="panel = { type: 'import' }"
          @choose="create" @delete="removeFile"/>
      </div>
      <div v-else class="page-scroll">
        <section class="page-view saved-page">
          <div class="page-title"><div><h1>我的收藏</h1><p>已收藏 {{ saved.length }} 条回答，仅保存在本浏览器</p></div></div>
          <div v-if="!saved.length" class="empty-view"><Bookmark :size="35"/><h3>暂未收藏回答</h3>
            <p>点击回答下方的收藏图标，方便随时回看。</p>
            <button class="secondary" @click="go('chat')">返回问答<ArrowUpRight :size="16"/></button>
          </div>
          <AnswerTurn v-for="turn in saved" :key="turn.id" :turn="turn" saved
            @references="showReferences" @star="mark" @notice="notify"/>
        </section>
      </div>
    </main>
    <ImportDialog v-if="panel?.type === 'import'" @close="panel = null" @complete="imported"/>
    <ReferenceDrawer v-if="panel?.type === 'sources'" :answer="panel.answer" :number="panel.number"
      @close="panel = null" @open="inspect"/>
    <DocumentDrawer v-if="panel?.type === 'document'" :id="panel.id" :citation="panel.citation" @close="panel = null" @choose="create"/>
    <OverlayPanel v-if="panel?.type === 'confirm'" :title="panel.title" :locked="confirming" @close="panel = null">
      <p class="form-info">{{ panel.message }}</p>
      <p v-if="panel.error" class="inline-error" role="alert">{{ panel.error }}</p>
      <template #footer>
        <button class="secondary" :disabled="confirming" @click="panel = null">取消</button>
        <button class="primary danger" :disabled="confirming" :aria-busy="confirming" @click="confirmAction"><LoaderCircle v-if="confirming" class="spinning" :size="16"/>{{ confirming ? '正在删除…' : '确认删除' }}</button>
      </template>
    </OverlayPanel>
    <OverlayPanel v-if="panel?.type === 'help'" title="使用帮助" @close="panel = null">
      <div class="guide">
        <h3><Layers :size="18"/>知识来源</h3><p>内置资料来自国内法规、NIST、OWASP、CISA 和 LangChain 文档。英文指南提供中文要点和原文选摘，法规可按名称与条号查询。</p>
        <h3><Workflow :size="18"/>检索与生成</h3>
        <p>系统规划检索任务，使用{{ info?.retrieval === 'bm25' ? '关键词' : '关键词与本地向量' }}查找匹配片段。证据不足时最多补查一次。点击回答中的数字查看依据。</p>
        <p>{{ modeHint }}。启用模型时，系统可用问题和公共证据生成回答。涉及个人资料的查询始终使用本地证据，法规条文直接摘引。</p>
        <h3><FileUp :size="18"/>导入与提问</h3><p>上传 PDF、TXT 或 Markdown 后可指定单份资料检索。按 Enter 发送，Shift + Enter 换行，Ctrl + K 新建对话。</p>
        <h3><LockKeyhole :size="18"/>保存与隐私</h3><p>对话与收藏保存在浏览器本地。上传资料的文本和索引保存在服务端，访问凭证是本浏览器的 Cookie。清理浏览器数据前，请先在知识库中删除不再需要的个人资料。</p>
      </div>
    </OverlayPanel>
    <Transition name="float"><div v-if="notice" class="toast" role="status">{{ notice }}</div></Transition>
  </div>
</template>
