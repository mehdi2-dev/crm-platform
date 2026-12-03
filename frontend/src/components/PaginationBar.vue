<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{ page: number; pageSize: number; total: number }>();
const emit = defineEmits<{ change: [page: number] }>();
const pages = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)));
const from = computed(() => (props.total === 0 ? 0 : (props.page - 1) * props.pageSize + 1));
const to = computed(() => Math.min(props.total, props.page * props.pageSize));
</script>

<template>
  <nav class="pagination" aria-label="Sayfalama">
    <span class="muted">{{ from }}–{{ to }} / {{ total }}</span>
    <div class="pagination__buttons">
      <button type="button" class="btn btn--small" :disabled="page <= 1" @click="emit('change', page - 1)">Önceki</button>
      <span class="pagination__page">{{ page }} / {{ pages }}</span>
      <button type="button" class="btn btn--small" :disabled="page >= pages" @click="emit('change', page + 1)">Sonraki</button>
    </div>
  </nav>
</template>

<style scoped>
.pagination { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; justify-content: space-between; padding: 12px 0 0; font-size: 14px; }
.pagination__buttons { display: flex; gap: 8px; align-items: center; }
.pagination__page { min-width: 56px; text-align: center; }
</style>
