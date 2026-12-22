<script setup>
import { computed, ref } from 'vue'
import { ArrowUpRight, BookOpenText, ChevronDown, Database, FileUp, LoaderCircle, MessageSquareText, Search, SearchX, Trash2, X } from '@lucide/vue'
import { matchesDocument, topic } from '../utils/library.js'

const props = defineProps({ documents: { type: Array, required: true }, ready: Boolean, loading: Boolean })
const emit = defineEmits(['open', 'upload', 'choose', 'delete'])
const filter = ref('all')
const category = ref('all')
const query = ref('')
const publisher = ref('all')
const hasFilters = computed(() => !!query.value || category.value !== 'all' || publisher.value !== 'all')
const personal = computed(() => props.documents.filter(d => d.private))
const official = computed(() => props.documents.filter(d => !d.private))
const categories = computed(() => [...new Set(official.value.map(d => d.category))])
const publishers = computed(() => [...new Set(official.value.map(d => d.publisher))])
const filters = computed(() => [
  ['all', '全部资料', props.documents.length],
  ['public', '内置资料', official.value.length],
  ['personal', '我的资料', personal.value.length],
])
const items = computed(() => props.documents.filter(doc => {
  if (filter.value === 'personal' && !doc.private || filter.value === 'public' && doc.private) return false
  if (category.value !== 'all' && doc.category !== category.value) return false
  if (publisher.value !== 'all' && doc.publisher !== publisher.value) return false
  return matchesDocument(doc, query.value)
}))
function switchFilter(id) {
  filter.value = id
  category.value = 'all'
  publisher.value = 'all'
}
function resetFilters() {
  query.value = ''
  category.value = 'all'
  publisher.value = 'all'
}
</script>

<template>
  <section class="library-page page-view">
    <div class="page-title">
      <div><h1>知识库</h1><p>浏览安全资料，或指定一份文档进行问答</p></div>
      <button class="primary" :disabled="!ready" @click="emit('upload')"><FileUp :size="17"/>导入资料</button>
    </div>
    <div class="filters">
      <div class="filter-tabs">
        <button v-for="[id, text, count] in filters" :key="id" :class="{ selected: id === filter }"
          @click="switchFilter(id)">{{ text }}<span>{{ count }}</span></button>
      </div>
      <div class="filter-inputs">
        <label class="search-field"><Search :size="16"/>
          <input v-model="query" aria-label="搜索知识库" placeholder="搜索标题、主题或来源" />
          <button v-if="query" aria-label="清空检索词" @click="query = ''"><X :size="14"/></button>
        </label>
        <label v-if="filter !== 'personal'" class="select-field">
          <select v-model="category" aria-label="按主题筛选">
            <option value="all">全部主题</option><option v-for="name in categories" :key="name">{{ name }}</option>
          </select><ChevronDown :size="14"/>
        </label>
        <label v-if="filter !== 'personal'" class="select-field">
          <select v-model="publisher" aria-label="按来源筛选">
            <option value="all">全部来源</option><option v-for="name in publishers" :key="name">{{ name }}</option>
          </select><ChevronDown :size="14"/>
        </label>
      </div>
    </div>
    <div v-if="!documents.length && (loading || !ready)" class="empty-view" role="status">
      <LoaderCircle v-if="loading" class="spinning" :size="30"/>
      <Database v-else :size="36"/>
      <h3>{{ loading ? '正在加载知识库…' : '暂时无法加载资料' }}</h3>
      <p>{{ loading ? '正在连接服务，资料准备好后会自动显示。' : '请在页面上方重新连接服务。' }}</p>
    </div>
    <template v-else>
    <div class="filter-summary">
      <span role="status">{{ hasFilters ? '找到 ' + items.length + ' 份匹配资料' : '共 ' + items.length + ' 份资料' }}</span>
      <button v-if="hasFilters" @click="resetFilters">清除筛选</button>
    </div>
    <div v-if="items.length" class="doc-list">
      <div class="doc-row list-head"><span>资料名称</span><span>来源</span><span>主题</span><span>证据片段</span><span>操作</span></div>
      <div v-for="doc in items" :key="doc.id" class="doc-row">
        <button class="doc-title" :title="doc.title" @click="emit('open', doc)">
          <i class="topic-icon" :class="topic(doc.category)[1]"><component :is="topic(doc.category)[0]" :size="18"/></i>
          <span>{{ doc.title }}<small>{{ doc.publisher }} · {{ doc.count }} 条证据</small></span>
        </button>
        <span class="column">{{ doc.publisher }}</span><span class="column">{{ doc.category }}</span>
        <span class="column">{{ doc.count }}</span>
        <div class="row-actions">
          <button class="icon-btn" title="查看资料" :aria-label="'查看' + doc.title" @click="emit('open', doc)"><BookOpenText :size="17"/></button>
          <button class="icon-btn" title="向此资料提问" :aria-label="'向' + doc.title + '提问'" @click="emit('choose', doc.id)"><MessageSquareText :size="17"/></button>
          <button v-if="doc.private" class="icon-btn danger-icon" title="移除资料" aria-label="移除资料" @click="emit('delete', doc)"><Trash2 :size="16"/></button>
        </div>
      </div>
    </div>
    <div v-else class="empty-view">
      <component :is="filter === 'personal' && !hasFilters ? Database : SearchX" :size="36" />
      <h3>{{ filter === 'personal' && !hasFilters ? '还没有导入资料' : '没有找到相关资料' }}</h3>
      <p>{{ filter === 'personal' && !hasFilters ? '支持 PDF、TXT 和 Markdown 文件。' : '试试其他关键词或筛选条件。' }}</p>
      <button v-if="hasFilters" class="secondary" @click="resetFilters">清除筛选，查看资料</button>
      <button v-else-if="filter === 'personal'" class="secondary" :disabled="!ready" @click="emit('upload')"><FileUp :size="16"/>导入第一份资料</button>
    </div>
    </template>
    <p class="library-note">内置资料提供条款全文或指南选摘。<button @click="emit('open', null)">查看数据来源<ArrowUpRight :size="13"/></button></p>
  </section>
</template>
