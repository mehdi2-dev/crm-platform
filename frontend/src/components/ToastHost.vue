<script setup lang="ts">
import { useToastStore } from "@/stores/toast";

const toasts = useToastStore();
</script>

<template>
  <div class="toasts" role="status" aria-live="polite">
    <div v-for="toast in toasts.items" :key="toast.id" class="toast" :class="`toast--${toast.kind}`">
      <span>{{ toast.message }}</span>
      <button type="button" class="toast__close" aria-label="Kapat" @click="toasts.dismiss(toast.id)">×</button>
    </div>
  </div>
</template>

<style scoped>
.toasts { position: fixed; right: 16px; bottom: 16px; display: grid; gap: 8px; z-index: 50; max-width: min(420px, calc(100vw - 32px)); }
.toast { display: flex; gap: 12px; align-items: start; justify-content: space-between; padding: 12px 14px; border-radius: var(--radius); background: var(--surface); border: 1px solid var(--line); box-shadow: var(--shadow); font-size: 14px; }
.toast--error { border-color: var(--danger); }
.toast--success { border-color: var(--accent); }
.toast__close { background: none; border: 0; font-size: 18px; line-height: 1; color: var(--muted); cursor: pointer; padding: 0 2px; }
</style>
