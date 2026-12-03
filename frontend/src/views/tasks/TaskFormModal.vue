<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";

import { API } from "@/api/client";
import type { Task } from "@/api/resources";
import ErrorBanner from "@/components/ErrorBanner.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { toLocalInput } from "@/utils/format";
import { TASK_PRIORITY, TASK_TYPE } from "@/utils/labels";

/** Görev oluşturma/düzenleme. Temsilci yalnızca kendine, müdür ekibine atar; ilişkili kayıt
 *  varsa atanan kişi kaydın sahibi veya ekip yöneticisi olmalıdır (is-kurallari §7). */
const props = defineProps<{ open: boolean; task?: Task | null; leadId?: string; customerId?: string }>();
const emit = defineEmits<{ close: []; saved: [task: Task] }>();
const session = useSessionStore();
const { assignable, load: loadUsers } = useUsers();
const editing = computed(() => Boolean(props.task));

function tomorrowAt18(): string {
  const d = new Date(Date.now() + 86_400_000);
  d.setHours(18, 0, 0, 0);
  return toLocalInput(d);
}

const form = reactive({ title: "", description: "", type: "call", priority: "medium", due_at: tomorrowAt18(), assignee_id: "" });
const saving = ref(false);
const error = ref<unknown>(null);

watch(() => props.open, (open) => {
  if (!open) return;
  const t = props.task;
  Object.assign(form, {
    title: t?.title ?? "", description: t?.description ?? "", type: t?.type ?? "call",
    priority: t?.priority ?? "medium", due_at: t ? toLocalInput(new Date(t.due_at)) : tomorrowAt18(), assignee_id: "",
  });
  error.value = null;
  if (session.can("tasks.assign")) void loadUsers();
}, { immediate: true });

async function submit() {
  saving.value = true;
  error.value = null;
  const body = {
    title: form.title, description: form.description.trim() || null, type: form.type,
    priority: form.priority, due_at: new Date(form.due_at).toISOString(),
  };
  try {
    const task = editing.value
      ? await session.http.patch<Task>(`${API}/tasks/${props.task!.id}`, body)
      : await session.http.post<Task>(`${API}/tasks`, {
          ...body, assignee_id: form.assignee_id || null,
          lead_id: props.leadId ?? null, customer_id: props.customerId ?? null,
        });
    emit("saved", task);
  } catch (e) {
    error.value = e;
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ModalDialog :open="open" :title="editing ? 'Görevi düzenle' : 'Yeni görev'" @close="emit('close')">
    <form id="task-form" class="form-grid" @submit.prevent="submit">
      <label class="field field--full"><span>Başlık *</span><input v-model="form.title" minlength="2" maxlength="200" required autofocus /></label>
      <label class="field"><span>Tür</span>
        <select v-model="form.type"><option v-for="(l, k) in TASK_TYPE" :key="k" :value="k">{{ l }}</option></select>
      </label>
      <label class="field"><span>Öncelik</span>
        <select v-model="form.priority"><option v-for="(l, k) in TASK_PRIORITY" :key="k" :value="k">{{ l }}</option></select>
      </label>
      <label class="field"><span>Son tarih *</span><input v-model="form.due_at" type="datetime-local" required /></label>
      <label v-if="!editing && session.can('tasks.assign')" class="field"><span>Atanan</span>
        <select v-model="form.assignee_id">
          <option value="">Bana</option>
          <option v-for="u in assignable()" :key="u.id" :value="u.id">{{ u.full_name }}</option>
        </select>
      </label>
      <label class="field field--full"><span>Açıklama</span><textarea v-model="form.description" rows="3" maxlength="4000"></textarea></label>
    </form>
    <ErrorBanner :error="error" />
    <template #footer>
      <button type="button" class="btn" @click="emit('close')">Vazgeç</button>
      <button type="submit" form="task-form" class="btn btn--primary" :disabled="saving">Kaydet</button>
    </template>
  </ModalDialog>
</template>
