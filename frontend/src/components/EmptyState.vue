<script setup lang="ts">
defineProps<{ title: string; hint?: string }>();
</script>

<template>
  <div class="empty">
    <strong>{{ title }}</strong>
    <span v-if="hint" class="muted">{{ hint }}</span>
    <slot />
  </div>
</template>

<style scoped>
.empty { display: grid; justify-items: center; gap: 6px; padding: 40px 16px; text-align: center; border: 1px dashed var(--line); border-radius: var(--radius); }
</style>
