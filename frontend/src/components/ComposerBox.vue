<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, useId, watch } from 'vue'
import { ArrowUp, Check, ChevronDown, Database, FileText, Paperclip, Search, Square } from '@lucide/vue'
import { matchesDocument, scopeInfo } from '../utils/library.js'

const props = defineProps({
  documents: { type: Array, required: true },
  busy: Boolean, ready: Boolean, compact: Boolean,
})
const text = defineModel({ type: String, default: '' })
const scope = defineModel('scope', { type: String, default: 'all' })
const emit = defineEmits(['send', 'upload', 'stop'])
const input = ref(null)
const picker = ref(null)
const filterInput = ref(null)
const filter = ref('')
const expanded = ref(false)
const scopeButton = ref(null)
const activeOption = ref(0)
const optionsId = useId()
const hasPrivate = computed(() => props.documents.some(d => d.private))
const choices = computed(() => {
  const common = [{ id: 'all', title: '全部知识库' }]
  common.push({ id: 'public', title: '仅内置资料' })
  if (hasPrivate.value) common.push({ id: 'personal', title: '仅我的资料' })
  return [...common, ...props.documents]
})
const current = computed(() => scopeInfo(scope.value, props.documents))
const filtered = computed(() => choices.value.filter(d => matchesDocument(d, filter.value)))
const canSend = computed(() => props.ready && current.value.available && text.value.trim().length && !props.busy)
const openAbove = ref(false)

function togglePicker() {
  expanded.value = !expanded.value
  if (!expanded.value) return
  filter.value = ''
  activeOption.value = Math.max(0, filtered.value.findIndex(doc => doc.id === scope.value))
  const bounds = picker.value.getBoundingClientRect()
  openAbove.value = bounds.top > 310 && window.innerHeight - bounds.bottom < 340
  nextTick(() => filterInput.value?.focus())
}
function choose(id) {
  scope.value = id
  expanded.value = false
  input.value?.focus({ preventScroll: true })
}
function closePicker() {
  expanded.value = false
  scopeButton.value?.focus({ preventScroll: true })
}
function pickerKey(event) {
  if (event.isComposing || event.keyCode === 229 || !filtered.value.length) return
  const last = filtered.value.length - 1
  if (event.key === 'ArrowDown') activeOption.value = (activeOption.value + 1) % (last + 1)
  else if (event.key === 'ArrowUp') activeOption.value = (activeOption.value + last) % (last + 1)
  else if (event.key === 'Enter') {
    event.preventDefault()
    choose(filtered.value[activeOption.value].id)
    return
  } else return
  event.preventDefault()
  nextTick(() => picker.value?.querySelector('.highlighted')?.scrollIntoView({ block: 'nearest' }))
}
function outside(event) {
  if (!picker.value?.contains(event.target)) expanded.value = false
}
function submit() {
  if (canSend.value) emit('send', text.value.trim())
}
function onKey(event) {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault()
    submit()
  }
}
function sizeInput() {
  if (!input.value) return
  input.value.style.height = 'auto'
  input.value.style.height = Math.min(input.value.scrollHeight, 172) + 'px'
}
watch(text, () => nextTick(sizeInput))
watch(filter, () => { activeOption.value = 0 }, { flush: 'sync' })
onMounted(() => { document.addEventListener('pointerdown', outside); sizeInput() })
onUnmounted(() => document.removeEventListener('pointerdown', outside))
defineExpose({ focus: () => input.value?.focus({ preventScroll: true }) })
</script>

<template>
  <div class="composer" :class="{ compact }">
    <textarea ref="input" v-model="text" :rows="compact ? 1 : 2" maxlength="1500"
      aria-label="输入安全问题" :placeholder="compact ? '继续提问…' : '输入你的网络安全问题…'"
      @keydown="onKey" />
    <div class="composer-tools">
      <div ref="picker" class="scope" @keydown.esc.stop="closePicker" @focusout="!picker.contains($event.relatedTarget) && (expanded = false)">
        <button ref="scopeButton" class="scope-btn" :title="current.title" aria-label="选择知识库范围" aria-haspopup="dialog"
          :aria-expanded="expanded" :disabled="busy || !ready" @click="togglePicker" @keydown.down.prevent="!expanded && togglePicker()">
          <Database :size="16"/><span>{{ current.available ? current.title : '请重新选择资料' }}</span><ChevronDown :size="15"/>
        </button>
        <div v-if="expanded" class="scope-pop" :class="{ above: openAbove }" role="dialog" aria-label="选择检索范围">
          <label class="search-field"><Search :size="15"/><input ref="filterInput" v-model="filter" placeholder="搜索资料名称或来源" aria-label="搜索资料范围"
            role="combobox" aria-expanded="true" aria-autocomplete="list" :aria-controls="optionsId"
            :aria-activedescendant="filtered.length ? optionsId + '-' + activeOption : undefined" @keydown="pickerKey"/></label>
          <div :id="optionsId" class="scope-options" role="listbox" aria-label="可选资料">
            <button v-for="(doc, index) in filtered" :id="optionsId + '-' + index" :key="doc.id" role="option" tabindex="-1"
              :aria-selected="scope === doc.id" :class="{ selected: scope === doc.id, highlighted: activeOption === index }"
              @click="choose(doc.id)">
              <component :is="doc.publisher ? FileText : Database" :size="15" />
              <span>{{ doc.title }}</span>
              <Check v-if="scope === doc.id" :size="15"/>
            </button>
            <p v-if="!filtered.length" class="muted">没有匹配的资料</p>
          </div>
        </div>
      </div>
      <button class="attach-btn" :disabled="!ready || busy" title="导入 PDF、TXT 或 Markdown" aria-label="导入资料" @click="emit('upload')">
        <Paperclip :size="16" /><span>导入资料</span>
      </button>
      <span class="grow"></span>
      <small class="compose-hint" :class="{ warning: text.length >= 1450 }">
        {{ text.length > 1250 ? text.length + ' / 1500' : 'Shift + Enter 换行' }}
      </small>
      <button v-if="busy" class="send" title="停止生成" aria-label="停止生成" @click="emit('stop')">
        <Square :size="16" fill="currentColor"/>
      </button>
      <button v-else class="send" :disabled="!canSend" aria-label="发送问题" title="发送问题 (Enter)" @click="submit">
        <ArrowUp :size="22" :stroke-width="2.4"/>
      </button>
    </div>
  </div>
</template>
