<script setup lang="ts">
defineProps<{ items: { label: string; value: string | null | undefined }[] }>();
</script>

<template>
  <dl class="info">
    <div v-for="item in items" :key="item.label" class="info__row">
      <dt>{{ item.label }}</dt>
      <dd>{{ item.value || "–" }}</dd>
    </div>
  </dl>
</template>

<style scoped>
.info { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 14px 24px; margin: 0; }
.info__row { display: grid; gap: 2px; min-width: 0; }
dt { font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
dd { margin: 0; overflow-wrap: anywhere; }
</style>
