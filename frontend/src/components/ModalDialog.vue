<script setup lang="ts">
import { onMounted, ref, watch } from "vue";

const props = defineProps<{ open: boolean; title: string; wide?: boolean }>();
const emit = defineEmits<{ close: [] }>();
const dialog = ref<HTMLDialogElement | null>(null);

function sync() {
  const el = dialog.value;
  if (!el) return;
  if (props.open && !el.open) {
    el.showModal();
    // Odak kapatma düğmesinde değil, ilk form alanında başlasın.
    const target = el.querySelector<HTMLElement>("[autofocus], input:not([disabled]), select, textarea");
    target?.focus();
  }
  if (!props.open && el.open) el.close();
}
watch(() => props.open, sync);
onMounted(sync);
</script>

<template>
  <dialog ref="dialog" class="modal" :class="{ 'modal--wide': wide }" @close="emit('close')" @cancel.prevent="emit('close')">
    <div class="modal__head">
      <h3>{{ title }}</h3>
      <button type="button" class="modal__close" aria-label="Kapat" @click="emit('close')">×</button>
    </div>
    <div class="modal__body"><slot /></div>
    <div v-if="$slots.footer" class="modal__foot"><slot name="footer" /></div>
  </dialog>
</template>

<style scoped>
.modal { border: 1px solid var(--line); border-radius: 12px; padding: 0; width: min(520px, calc(100vw - 32px)); max-height: calc(100vh - 32px); background: var(--surface); color: var(--fg); box-shadow: var(--shadow); }
.modal--wide { width: min(760px, calc(100vw - 32px)); }
.modal::backdrop { background: rgb(0 0 0 / .4); }
.modal__head { display: flex; align-items: center; justify-content: space-between; padding: 16px 20px; border-bottom: 1px solid var(--line); }
.modal__head h3 { margin: 0; font-size: 17px; }
.modal__close { background: none; border: 0; font-size: 22px; line-height: 1; color: var(--muted); cursor: pointer; }
.modal__body { padding: 20px; display: grid; gap: 14px; }
.modal__foot { display: flex; justify-content: flex-end; gap: 8px; padding: 14px 20px; border-top: 1px solid var(--line); }
</style>
