<script setup>
import { ref } from 'vue'
import { FileText, FileUp, LoaderCircle, LockKeyhole, X } from '@lucide/vue'
import { uploadDocument } from '../api.js'
import OverlayPanel from './OverlayPanel.vue'

defineProps({ pending: Boolean })
const emit = defineEmits(['close', 'complete'])
const picker = ref(null)
const file = ref(null)
const dragging = ref(false)
const error = ref('')
const importing = ref(false)

function select(files) {
  dragging.value = false
  if (importing.value) return
  error.value = ''
  file.value = null
  const selected = files?.[0]
  if (!selected) return
  if (files.length > 1) error.value = '一次请选择一份资料。'
  else if (!/\.(pdf|md|txt)$/i.test(selected.name)) error.value = '请选择 PDF、TXT 或 Markdown 文件。'
  else if (selected.size > 5 * 1024 * 1024 || !selected.size) error.value = '文件不能为空，且不能超过 5 MB。'
  else file.value = selected
  if (picker.value) picker.value.value = ''
}
async function submit() {
  if (importing.value || !file.value) return
  error.value = ''
  importing.value = true
  try { emit('complete', await uploadDocument(file.value)) }
  catch (err) { error.value = err.message }
  finally { importing.value = false }
}
</script>

<template>
  <OverlayPanel title="导入资料" :locked="importing" @close="emit('close')">
    <input ref="picker" type="file" accept=".pdf,.md,.txt" hidden @change="select($event.target.files)" />
    <button v-if="!file" class="drop-area" :class="{ dragging }" @click="picker.click()"
      @dragover.prevent="dragging = true" @dragleave="dragging = false" @drop.prevent="select($event.dataTransfer.files)">
      <FileUp :size="30"/><strong>点击选择或拖放文件到此处</strong>
      <span>PDF、TXT 或 Markdown · 单份不超过 5 MB</span>
    </button>
    <div v-else class="upload-name">
      <FileText :size="24"/><div>{{ file.name }}<small>{{ Math.max(1, Math.round(file.size / 1024)) }} KB</small></div>
      <button :disabled="importing" class="icon-btn" title="重新选择" aria-label="重新选择" @click="select()"><X :size="17"/></button>
    </div>
    <p class="form-info">文本文件使用 UTF-8 编码。PDF 需要可选择的文字，最多 100 页。每个浏览器可保留 12 份资料。</p>
    <p class="private-note"><LockKeyhole :size="17"/>资料保存在当前服务的独立空间，通过本浏览器的 Cookie 访问。含个人资料的检索范围仅使用本地问答。</p>
    <p v-if="error" role="alert" class="inline-error">{{ error }}</p>
    <template #footer>
      <button class="secondary" :disabled="importing" @click="emit('close')">取消</button>
      <button class="primary" :disabled="!file || importing" @click="submit">
        <LoaderCircle v-if="importing" class="spinning" :size="16"/>{{ importing ? '正在建立索引…' : '确认导入' }}
      </button>
    </template>
  </OverlayPanel>
</template>
