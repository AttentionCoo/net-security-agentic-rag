<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { ArrowUpRight, MessageSquareText, Search, LoaderCircle } from '@lucide/vue'
import OverlayPanel from './OverlayPanel.vue'
import { fetchDocument } from '../api.js'
import { findCitation, matchesPassage, safeLink } from '../utils/library.js'

const props = defineProps({ id: { type: String, required: true }, citation: Object })
const emit = defineEmits(['close', 'choose'])
const doc = ref(null)
const error = ref('')
const filter = ref('')
const target = ref(null)
const cited = computed(() => doc.value && findCitation(doc.value, props.citation))
const visible = computed(() => (doc.value?.passages || []).filter(p => matchesPassage(p, filter.value)))
function bindTarget(element) { target.value = element }
onMounted(async () => {
  try {
    doc.value = await fetchDocument(props.id)
    await nextTick()
    target.value?.scrollIntoView({ block: 'center' })
  }
  catch (err) { error.value = err.message }
})
</script>

<template>
  <OverlayPanel title="资料详情" drawer @close="emit('close')">
    <p v-if="error" class="inline-error">{{ error }}</p>
    <div v-else-if="!doc" class="centered"><LoaderCircle class="spinning" :size="18"/>正在加载</div>
    <template v-else>
      <div class="ref-heading">
        <small>{{ doc.publisher }} · {{ doc.category }}</small><h3>{{ doc.title }}</h3>
        <span>{{ doc.count }} 条证据片段</span>
      </div>
      <label class="search-field passage-filter">
        <Search :size="16"/><input v-model="filter" placeholder="查找条号、章节或正文" aria-label="在资料中查找" />
      </label>
      <p v-if="citation && !cited" class="muted">资料已更新，未能定位历史引用。可在回答中查看原摘录。</p>
      <div v-for="(p, i) in visible" :key="p.location + i" :ref="p === cited ? bindTarget : undefined"
        class="passage" :class="{ cited: p === cited }">
        <h4>{{ p.location }}<span v-if="p === cited"> · 引用 {{ citation.number }}</span></h4><p>{{ p.text }}</p>
        <details v-if="p.text !== p.excerpt" :key="p.excerpt" :open="p === cited">
          <summary>原文摘录</summary><blockquote>{{ p.excerpt }}</blockquote>
        </details>
      </div>
      <p v-if="!visible.length" class="muted">没有匹配的内容</p>
    </template>
    <template v-if="doc" #footer>
      <a v-if="safeLink(doc.url)" :href="safeLink(doc.url)" rel="noopener noreferrer" class="secondary" target="_blank">访问原文<ArrowUpRight :size="15"/></a>
      <button class="primary" @click="emit('choose', doc.id)"><MessageSquareText :size="16"/>向此资料提问</button>
    </template>
  </OverlayPanel>
</template>
