<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";

import { API } from "@/api/client";
import type { Interaction, Note, Page } from "@/api/resources";
import ErrorBanner from "@/components/ErrorBanner.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { useToastStore } from "@/stores/toast";
import { formatDateTime, toLocalInput } from "@/utils/format";
import { INTERACTION_TYPE } from "@/utils/labels";

/** Görüşme ve notlar (rest.md §2.3–2.4): lead ve müşteri sayfalarında ortak. */
const props = defineProps<{ parent: "leads" | "customers"; id: string; readonly?: boolean }>();

const session = useSessionStore();
const toast = useToastStore();
const { nameOf } = useUsers();

type Entry = { kind: "interaction"; at: string; item: Interaction } | { kind: "note"; at: string; item: Note };
const entries = ref<Entry[]>([]);
const error = ref<unknown>(null);
const canWrite = computed(() => !props.readonly && session.can("activities.write"));

const showInteraction = ref(false);
const showNote = ref(false);
const saving = ref(false);
const formError = ref<unknown>(null);
const interaction = reactive({ type: "call", occurred_at: toLocalInput(), subject: "", summary: "" });
const note = reactive({ body: "" });

async function load() {
  error.value = null;
  try {
    const base = `${API}/${props.parent}/${props.id}`;
    const [interactions, notes] = await Promise.all([
      session.http.get<Page<Interaction>>(`${base}/interactions`, { page_size: 100 }),
      session.http.get<Page<Note>>(`${base}/notes`, { page_size: 100 }),
    ]);
    entries.value = [
      ...interactions.items.map((i) => ({ kind: "interaction" as const, at: i.occurred_at, item: i })),
      ...notes.items.map((n) => ({ kind: "note" as const, at: n.created_at, item: n })),
    ].sort((a, b) => b.at.localeCompare(a.at));
  } catch (e) {
    error.value = e;
  }
}

async function saveInteraction() {
  saving.value = true;
  formError.value = null;
  try {
    await session.http.post(`${API}/${props.parent}/${props.id}/interactions`, {
      ...interaction,
      occurred_at: new Date(interaction.occurred_at).toISOString(),
    });
    showInteraction.value = false;
    Object.assign(interaction, { type: "call", occurred_at: toLocalInput(), subject: "", summary: "" });
    toast.show("Görüşme kaydedildi.", "success");
    await load();
  } catch (e) {
    formError.value = e;
  } finally {
    saving.value = false;
  }
}

async function saveNote() {
  saving.value = true;
  formError.value = null;
  try {
    await session.http.post(`${API}/${props.parent}/${props.id}/notes`, { body: note.body });
    showNote.value = false;
    note.body = "";
    await load();
  } catch (e) {
    formError.value = e;
  } finally {
    saving.value = false;
  }
}

function open(kind: "interaction" | "note") {
  formError.value = null;
  if (kind === "interaction") {
    interaction.occurred_at = toLocalInput();
    showInteraction.value = true;
  } else showNote.value = true;
}

onMounted(load);
watch(() => props.id, load);
defineExpose({ reload: load });
</script>

<template>
  <section class="card">
    <div class="card__head">
      <h3>Görüşmeler ve notlar</h3>
      <div v-if="canWrite" class="row">
        <button type="button" class="btn btn--small" @click="open('note')">Not ekle</button>
        <button type="button" class="btn btn--small btn--primary" @click="open('interaction')">Görüşme kaydet</button>
      </div>
    </div>
    <ErrorBanner :error="error" />
    <p v-if="!error && entries.length === 0" class="muted">Henüz görüşme veya not yok.</p>
    <ol class="timeline">
      <li v-for="entry in entries" :key="entry.kind + entry.item.id" class="timeline__item">
        <template v-if="entry.kind === 'interaction'">
          <div class="timeline__meta">
            <strong>{{ INTERACTION_TYPE[entry.item.type] ?? entry.item.type }} · {{ entry.item.subject }}</strong>
            <span class="muted">{{ formatDateTime(entry.item.occurred_at) }} · {{ nameOf(entry.item.created_by) }}</span>
          </div>
          <p>{{ entry.item.summary }}</p>
        </template>
        <template v-else>
          <div class="timeline__meta">
            <strong>Not</strong>
            <span class="muted">{{ formatDateTime(entry.item.created_at) }} · {{ nameOf(entry.item.created_by) }}</span>
          </div>
          <p>{{ entry.item.body }}</p>
        </template>
      </li>
    </ol>

    <ModalDialog :open="showInteraction" title="Görüşme kaydet" @close="showInteraction = false">
      <form id="interaction-form" class="form-grid" @submit.prevent="saveInteraction">
        <label class="field"><span>Tür</span>
          <select v-model="interaction.type" autofocus>
            <option v-for="(label, key) in INTERACTION_TYPE" :key="key" :value="key">{{ label }}</option>
          </select>
        </label>
        <label class="field"><span>Tarih ve saat</span>
          <input v-model="interaction.occurred_at" type="datetime-local" :max="toLocalInput()" required />
        </label>
        <label class="field field--full"><span>Konu</span>
          <input v-model="interaction.subject" minlength="2" maxlength="200" required />
        </label>
        <label class="field field--full"><span>Özet</span>
          <textarea v-model="interaction.summary" rows="4" minlength="2" required></textarea>
        </label>
      </form>
      <ErrorBanner :error="formError" />
      <template #footer>
        <button type="button" class="btn" @click="showInteraction = false">Vazgeç</button>
        <button type="submit" form="interaction-form" class="btn btn--primary" :disabled="saving">Kaydet</button>
      </template>
    </ModalDialog>

    <ModalDialog :open="showNote" title="Not ekle" @close="showNote = false">
      <form id="note-form" @submit.prevent="saveNote">
        <label class="field"><span>Not</span>
          <textarea v-model="note.body" rows="5" required autofocus></textarea>
        </label>
      </form>
      <ErrorBanner :error="formError" />
      <template #footer>
        <button type="button" class="btn" @click="showNote = false">Vazgeç</button>
        <button type="submit" form="note-form" class="btn btn--primary" :disabled="saving || !note.body.trim()">Kaydet</button>
      </template>
    </ModalDialog>
  </section>
</template>

<style scoped>
.timeline { list-style: none; margin: 0; padding: 0; display: grid; gap: 0; }
.timeline__item { padding: 12px 0; border-top: 1px solid var(--line); display: grid; gap: 4px; }
.timeline__item:first-child { border-top: 0; }
.timeline__meta { display: flex; flex-wrap: wrap; gap: 4px 12px; justify-content: space-between; font-size: 14px; }
.timeline p { margin: 0; white-space: pre-line; }
</style>
