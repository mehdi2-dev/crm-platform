<script setup lang="ts">
defineProps<{ tone?: "neutral" | "info" | "success" | "warning" | "danger"; label: string }>();
</script>

<template>
  <span class="badge" :class="`badge--${tone ?? 'neutral'}`">{{ label }}</span>
</template>

<style scoped>
.badge { display: inline-flex; align-items: center; padding: 2px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; white-space: nowrap; background: var(--chip); color: var(--muted); }
.badge--info { background: var(--info-soft); color: var(--info); }
.badge--success { background: var(--accent-soft); color: var(--accent); }
.badge--warning { background: var(--warning-soft); color: var(--warning); }
.badge--danger { background: var(--danger-soft); color: var(--danger); }
</style>
