<script setup lang="ts">
import { computed } from "vue";

import { ApiError, userMessage } from "@/api/errors";

const props = defineProps<{ error: unknown }>();
const message = computed(() => (props.error ? userMessage(props.error) : ""));
const correlation = computed(() => (props.error instanceof ApiError ? props.error.correlationId : null));
</script>

<template>
  <div v-if="error" class="error-banner" role="alert">
    <span>{{ message }}</span>
    <small v-if="correlation" class="muted">Hata kodu: {{ correlation }}</small>
  </div>
</template>

<style scoped>
.error-banner { display: grid; gap: 2px; padding: 10px 14px; border-radius: 8px; background: var(--danger-soft); color: var(--danger); font-size: 14px; }
.error-banner small { font-size: 12px; }
</style>
