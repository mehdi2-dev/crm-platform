<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";

import { API } from "@/api/client";
import type { Page, Task } from "@/api/resources";
import EmptyState from "@/components/EmptyState.vue";
import ErrorBanner from "@/components/ErrorBanner.vue";
import PageHeader from "@/components/PageHeader.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import TaskRow from "@/components/TaskRow.vue";
import { useTaskActions } from "@/composables/useTaskActions";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { TASK_PRIORITY, TASK_STATUS, TASK_TYPE } from "@/utils/labels";
import TaskFormModal from "./TaskFormModal.vue";

const session = useSessionStore();
const { load: loadUsers, assignable } = useUsers();
const filters = reactive({ mine: true, status: "open", overdue: false, type: "", priority: "", assignee: "" });
const page = ref(1);
const data = ref<Page<Task> | null>(null);
const loading = ref(false);
const error = ref<unknown>(null);
const formOpen = ref(false);
const editing = ref<Task | null>(null);

async function load() {
  loading.value = true;
  error.value = null;
  try {
    data.value = await session.http.get<Page<Task>>(`${API}/tasks`, {
      page: page.value, page_size: 20, sort: "due_at",
      assignee_id: filters.mine ? session.user?.id : filters.assignee || undefined,
      status: filters.status || undefined, overdue: filters.overdue || undefined,
      type: filters.type || undefined, priority: filters.priority || undefined,
    });
  } catch (e) {
    error.value = e;
  } finally {
    loading.value = false;
  }
}
const { busy, complete, cancel } = useTaskActions(load);
function apply() { page.value = 1; void load(); }
function open(task: Task | null) { editing.value = task; formOpen.value = true; }

onMounted(() => { void loadUsers(); void load(); });
</script>

<template>
  <section>
    <PageHeader title="Görevler" subtitle="Son tarihe göre sıralı; gecikenler işaretli">
      <button v-if="session.can('tasks.create')" type="button" class="btn btn--primary" @click="open(null)">Yeni görev</button>
    </PageHeader>
    <div class="toolbar">
      <label v-if="session.can('tasks.assign')" class="checkbox"><input v-model="filters.mine" type="checkbox" @change="apply" /> Yalnızca benim</label>
      <label v-if="session.can('tasks.assign') && !filters.mine" class="field"><span>Atanan</span>
        <select v-model="filters.assignee" @change="apply">
          <option value="">Tümü (ekip)</option>
          <option v-for="u in assignable()" :key="u.id" :value="u.id">{{ u.full_name }}</option>
        </select>
      </label>
      <label class="field"><span>Durum</span>
        <select v-model="filters.status" @change="apply">
          <option value="">Tümü</option>
          <option v-for="(l, k) in TASK_STATUS" :key="k" :value="k">{{ l }}</option>
        </select>
      </label>
      <label class="field"><span>Tür</span>
        <select v-model="filters.type" @change="apply"><option value="">Tümü</option><option v-for="(l, k) in TASK_TYPE" :key="k" :value="k">{{ l }}</option></select>
      </label>
      <label class="field"><span>Öncelik</span>
        <select v-model="filters.priority" @change="apply"><option value="">Tümü</option><option v-for="(l, k) in TASK_PRIORITY" :key="k" :value="k">{{ l }}</option></select>
      </label>
      <label class="checkbox"><input v-model="filters.overdue" type="checkbox" @change="apply" /> Yalnızca gecikmiş</label>
    </div>
    <ErrorBanner :error="error" />
    <p v-if="loading && !data" class="loading">Yükleniyor…</p>
    <EmptyState v-else-if="data && data.items.length === 0" title="Görev yok" hint="Filtreleri değiştirin veya yeni görev ekleyin." />
    <section v-else-if="data" class="card">
      <ul class="tasks">
        <TaskRow v-for="t in data.items" :key="t.id" :task="t" show-record :busy="busy" @complete="complete(t)" @cancel="cancel(t)" @edit="open(t)" />
      </ul>
    </section>
    <PaginationBar v-if="data && data.total > data.page_size" :page="data.page" :page-size="data.page_size" :total="data.total" @change="(p) => { page = p; load(); }" />
    <TaskFormModal :open="formOpen" :task="editing" @close="formOpen = false" @saved="() => { formOpen = false; load(); }" />
  </section>
</template>

<style scoped>
.tasks { list-style: none; margin: 0; padding: 0; }
</style>
