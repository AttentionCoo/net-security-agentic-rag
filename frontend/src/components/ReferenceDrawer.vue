<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { ArrowUpRight, BookOpen, FileCheck2 } from '@lucide/vue'
import OverlayPanel from './OverlayPanel.vue'
import { safeLink } from '../utils/library.js'

const props = defineProps({
  answer: { type: Object, required: true }, number: { type: Number, default: 1 },
})
const emit = defineEmits(['close', 'open'])
const active = ref(props.number)
const source = computed(() => props.answer.citations[active.value - 1])
const body = ref(null)
function choose(n) {
  active.value = n
  nextTick(() => { if (body.value) body.value.parentElement.scrollTop = 0 })
}
onMounted(() => choose(props.number))
</script>

<template>
  <OverlayPanel title="引用原文" drawer @close="emit('close')">
    <div ref="body" class="ref-detail">
      <div class="ref-choices">
        <button v-for="item in answer.citations" :key="item.number" :class="{ selected: active === item.number }" @click="choose(item.number)">
          引用 {{ item.number }}
        </button>
      </div>
      <div class="ref-heading">
        <small><FileCheck2 :size="15"/>{{ source.publisher }}</small>
        <h3>{{ source.title }}</h3>
        <span>{{ source.location }}</span>
      </div>
      <div v-if="source.excerpt !== source.summary" class="ref-content">
        <h4>中文要点</h4><p>{{ source.summary }}</p>
      </div>
      <div class="ref-content">
        <h4>原文摘录</h4><blockquote>{{ source.excerpt }}</blockquote>
      </div>
      <details class="checksum"><summary>来源文件 SHA-256</summary><code>{{ source.sha256 }}</code></details>
    </div>
    <template #footer>
      <button class="secondary" @click="emit('open', { id: source.doc_id, citation: source })"><BookOpen :size="16"/>库内查看</button>
      <a v-if="safeLink(source.url)" :href="safeLink(source.url)" class="primary" rel="noopener noreferrer" target="_blank">访问原文<ArrowUpRight :size="16"/></a>
    </template>
  </OverlayPanel>
</template>
