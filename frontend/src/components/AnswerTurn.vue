<script setup>
import { computed, ref } from 'vue'
import { BookOpenText, Bookmark, Check, ChevronDown, ChevronRight, CircleAlert, Copy, LoaderCircle, RefreshCcw, Workflow } from '@lucide/vue'
import { copyText } from '../utils/clipboard.js'

const props = defineProps({
  turn: { type: Object, required: true }, last: Boolean, busy: Boolean, saved: Boolean,
})
const emit = defineEmits(['references', 'again', 'star', 'notice'])
const expanded = ref(false)
const copied = ref(false)
const answer = computed(() => props.turn.result)
const trace = computed(() => answer.value?.trace || props.turn.trace || [])
const citations = computed(() => answer.value?.citations || [])
const mode = computed(() => ({
  model: props.turn.localModel ? '本机模型' : '模型生成', local: '本地证据', fallback: '已回退至本地证据',
})[answer.value?.mode])
const status = computed(() => ({
  insufficient: '依据不足', partial: '部分回答', refused: '超出范围',
})[answer.value?.status])
const blocks = computed(() => (answer.value?.answer || '').split('\n\n').map(part => {
  const match = part.match(/^(.*)\s\[(\d+)\]$/s)
  if (match && citations.value[Number(match[2]) - 1]) {
    return { text: match[1], number: Number(match[2]) }
  }
  return { text: part }
}))

async function copy() {
  const sources = citations.value.map(ref =>
    '[' + ref.number + '] ' + ref.publisher + ' · ' + ref.title + ' · ' + ref.location + (ref.url ? '\n' + ref.url : ''))
  const content = [answer.value.answer, ...sources].join('\n\n')
  if (await copyText(content)) {
    copied.value = true
    setTimeout(() => { copied.value = false }, 1600)
  } else emit('notice', '无法访问剪贴板，请手动复制。')
}
</script>

<template>
  <article class="turn">
    <div class="question-line">
      <div class="question-bubble">{{ turn.question }}</div>
    </div>
    <div class="assistant-line">
      <img class="assistant-icon" width="30" height="32" alt="" src="/brand.svg" />
      <div class="assistant-content">
        <div class="assistant-title"><strong>安知助手</strong><span v-if="answer" class="mode">{{ mode }}</span>
          <span v-if="status" class="muted">{{ status }}</span>
        </div>
        <div v-if="turn.error" class="inline-error" role="alert"><CircleAlert :size="17"/>{{ turn.error }}</div>
        <div v-else class="trace" :class="{ expanded }">
          <button class="trace-head" :aria-expanded="expanded" @click="expanded = !expanded">
            <LoaderCircle v-if="turn.pending" class="spinning" :size="16"/>
            <Workflow v-else :size="16"/>
            <span v-if="turn.pending">{{ trace.at(-1)?.label || '正在规划检索' }}…</span>
            <span v-else-if="answer">检索过程<span v-if="answer.rounds"> · {{ answer.rounds }} 轮检索 · {{ citations.length }} 条引用</span></span>
            <ChevronDown :size="15" :class="{ rotate: expanded }"/>
          </button>
          <ol v-if="expanded" class="steps">
            <li v-if="turn.scopeTitle"><BookOpenText :size="13"/><div><strong>{{ turn.scopeTitle }}</strong>
              <span v-if="answer">耗时 {{ (answer.elapsed_ms / 1000).toFixed(2) }} 秒</span></div></li>
            <li v-for="(step, i) in trace" :key="i">
              <Check :size="13"/><div><strong>{{ step.label }}</strong><span>{{ step.detail }}</span></div>
            </li>
          </ol>
        </div>
        <template v-if="answer">
          <div class="answer-text" aria-live="polite">
            <p v-for="(block, i) in blocks" :key="i">{{ block.text }}<button
              v-if="block.number" class="inline-cite" :title="citations[block.number - 1].title"
              :aria-label="'查看引用 ' + block.number" @click="emit('references', answer, block.number)">{{ block.number }}</button></p>
          </div>
          <div v-if="citations.length" class="source-summary">
            <button @click="emit('references', answer, 1)">
              <BookOpenText :size="17"/>
              <b>参考资料</b>
              <span class="source-names">{{ [...new Set(citations.map(c => c.publisher))].join(' · ') }}</span>
              <span class="source-amount">{{ citations.length }} 条证据</span>
              <ChevronRight :size="15"/>
            </button>
          </div>
        </template>
        <div v-if="!turn.pending" class="turn-actions">
          <button v-if="answer" class="icon-btn" :title="copied ? '已复制' : '复制回答和引用'" aria-label="复制回答和引用" @click="copy">
            <component :is="copied ? Check : Copy" :size="16" />
          </button>
          <button v-if="answer" class="icon-btn" :class="{ marked: turn.starred }"
            :title="turn.starred ? '取消收藏' : '收藏回答'" :aria-label="turn.starred ? '取消收藏' : '收藏回答'"
            :aria-pressed="!!turn.starred" @click="emit('star', turn)">
            <Bookmark :size="16" :fill="turn.starred ? 'currentColor' : 'none'" />
          </button>
          <button v-if="last && !busy && !saved" class="retry-btn" title="重新检索当前问题" @click="emit('again', turn)">
            <RefreshCcw :size="15"/>{{ turn.error ? '重试' : '重新回答' }}
          </button>
        </div>
      </div>
    </div>
  </article>
</template>
