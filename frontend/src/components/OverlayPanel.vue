<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { X } from '@lucide/vue'

defineProps({ title: { type: String, required: true }, drawer: Boolean, locked: Boolean })
const emit = defineEmits(['close'])
const dialog = ref(null)
let returnFocus
onMounted(() => {
  returnFocus = document.activeElement
  dialog.value.showModal()
})
onBeforeUnmount(() => {
  dialog.value.close()
  if (returnFocus?.isConnected) returnFocus.focus({ preventScroll: true })
})
</script>

<template>
  <dialog ref="dialog" :class="drawer ? 'drawer' : 'modal'" :aria-label="title"
    @cancel.prevent="!locked && emit('close')" @click.self="!locked && emit('close')">
    <div class="panel">
      <header class="panel-title"><h2>{{ title }}</h2>
        <button class="icon-btn" :disabled="locked" aria-label="关闭" @click="emit('close')"><X :size="20"/></button>
      </header>
      <div class="panel-body"><slot /></div>
      <footer v-if="$slots.footer" class="panel-footer"><slot name="footer"/></footer>
    </div>
  </dialog>
</template>
