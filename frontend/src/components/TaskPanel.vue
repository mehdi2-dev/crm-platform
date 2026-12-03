<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";

import { API } from "@/api/client";
import type { Page, Task } from "@/api/resources";
import ErrorBanner from "@/components/ErrorBanner.vue";
import TaskRow from "@/components/TaskRow.vue";
import { useTaskActions } from "@/composables/useTaskActions";
import { useSessionStore } from "@/stores/session";
import TaskFormModal from "@/views/tasks/TaskFormModal.vue";

/** Lead/müşteri sayfasında kayda bağlı açık görevler. */
const props = defineProps<{ leadId?: string; customerId?: string; readonly?: boolean }>();
const session = useSessionStore();
const tasks = ref<Task[]>([]);
const error = ref<unknown>(null);
const editing = ref<Task | null>(null);
const formOpen = ref(false);
const canCreate = computed(() => !props.readonly && session.can("tasks.create"));

async function load() {
  error.value = null;
  try {
    const page = await session.http.get<Page<Task>>(`${API}/tasks`, {
      lead_id: props.leadId, customer_id: props.customerId, status: "open", page_size: 50,
    });
    tasks.value = page.items;
  } catch (e) {
    error.value = e;
  }
}
const { busy, complete, cancel } = useTaskActions(load);

function open(task: Task | null) {
  editing.value = task;
  formOpen.value = true;
}

onMounted(load);
watch(() => [props.leadId, props.customerId], load);
</script>

<template>
  <section class="card">
    <div class="card__head">
      <h3>Açık görevler</h3>
      <button v-if="canCreate" type="button" class="btn btn--small" @click="open(null)">Görev ekle</button>
    </div>
    <ErrorBanner :error="error" />
    <p v-if="!error && tasks.length === 0" class="muted">Açık görev yok.</p>
    <ul class="tasks">
      <TaskRow v-for="t in tasks" :key="t.id" :task="t" :busy="busy" @complete="complete(t)" @cancel="cancel(t)" @edit="open(t)" />
    </ul>
    <TaskFormModal :open="formOpen" :task="editing" :lead-id="leadId" :customer-id="customerId" @close="formOpen = false" @saved="() => { formOpen = false; load(); }" />
  </section>
</template>

<style scoped>
h3 { margin: 0; font-size: 16px; }
.tasks { list-style: none; margin: 0; padding: 0; }
</style>
