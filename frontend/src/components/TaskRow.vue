<script setup lang="ts">
import type { Task } from "@/api/resources";
import StatusBadge from "@/components/StatusBadge.vue";
import { useUsers } from "@/composables/useUsers";
import { formatDateTime } from "@/utils/format";
import { TASK_PRIORITY, TASK_STATUS, TASK_TYPE } from "@/utils/labels";

defineProps<{ task: Task; showRecord?: boolean; busy?: boolean }>();
const emit = defineEmits<{ complete: []; cancel: []; edit: [] }>();
const { nameOf } = useUsers();
const PRIORITY_TONE = { high: "danger", medium: "warning", low: "neutral" } as const;
</script>

<template>
  <li class="task" :class="{ 'task--closed': task.status !== 'open' }">
    <div class="task__main">
      <strong>{{ task.title }}</strong>
      <div class="row task__meta">
        <StatusBadge :label="TASK_TYPE[task.type] ?? task.type" />
        <StatusBadge :label="TASK_PRIORITY[task.priority] ?? task.priority" :tone="PRIORITY_TONE[task.priority]" />
        <StatusBadge v-if="task.status !== 'open'" :label="TASK_STATUS[task.status] ?? task.status" :tone="task.status === 'done' ? 'success' : 'neutral'" />
        <StatusBadge v-else-if="task.overdue" label="Gecikmiş" tone="danger" />
        <span class="muted">Son tarih: {{ formatDateTime(task.due_at) }}</span>
        <span class="muted">· {{ nameOf(task.assignee_id) }}</span>
      </div>
      <p v-if="task.description" class="muted">{{ task.description }}</p>
      <div v-if="showRecord && (task.lead_id || task.customer_id)" class="task__record">
        <RouterLink v-if="task.customer_id" :to="`/customers/${task.customer_id}`">Müşteri kartı</RouterLink>
        <RouterLink v-else-if="task.lead_id" :to="`/leads/${task.lead_id}`">Lead kartı</RouterLink>
      </div>
    </div>
    <div v-if="task.status === 'open'" class="row task__actions">
      <button type="button" class="btn btn--small" :disabled="busy" @click="emit('edit')">Düzenle</button>
      <button type="button" class="btn btn--small" :disabled="busy" @click="emit('cancel')">İptal</button>
      <button type="button" class="btn btn--small btn--primary" :disabled="busy" @click="emit('complete')">Tamamla</button>
    </div>
  </li>
</template>

<style scoped>
.task { display: flex; flex-wrap: wrap; gap: 8px 16px; justify-content: space-between; align-items: flex-start; padding: 12px 0; border-top: 1px solid var(--line); }
.task:first-child { border-top: 0; }
.task__main { display: grid; gap: 6px; min-width: 0; flex: 1 1 320px; }
.task__meta { font-size: 13px; gap: 6px; }
.task p { margin: 0; font-size: 14px; white-space: pre-line; }
.task__record { font-size: 13px; }
.task--closed strong { color: var(--muted); text-decoration: line-through; }
</style>
