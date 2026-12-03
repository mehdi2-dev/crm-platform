<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";

import { API } from "@/api/client";
import type { Page } from "@/api/resources";
import EmptyState from "@/components/EmptyState.vue";
import ErrorBanner from "@/components/ErrorBanner.vue";
import PageHeader from "@/components/PageHeader.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { formatDateTime } from "@/utils/format";

interface AuditLog {
  id: number; actor_type: string; actor_id: string | null; actor_role: string | null; action: string;
  entity_type: string; entity_id: string; before: Record<string, unknown> | null;
  after: Record<string, unknown> | null; correlation_id: string | null; created_at: string;
}

const ENTITIES: Record<string, string> = {
  lead: "Lead", customer: "Müşteri", quote: "Teklif", sale: "Satış", product: "Ürün", category: "Kategori",
  task: "Görev", user: "Kullanıcı", team: "Ekip", role: "Rol", setting: "Ayar",
};
const session = useSessionStore();
const { load: loadUsers, nameOf } = useUsers();
const filters = reactive({ entity_type: "", action: "", created_from: "", created_to: "" });
const page = ref(1);
const data = ref<Page<AuditLog> | null>(null);
const error = ref<unknown>(null);
const expanded = ref<number | null>(null);

async function load() {
  error.value = null;
  try {
    data.value = await session.http.get<Page<AuditLog>>(`${API}/audit-logs`, {
      page: page.value, page_size: 25, entity_type: filters.entity_type || undefined,
      action: filters.action.trim() || undefined,
      created_from: filters.created_from ? new Date(`${filters.created_from}T00:00:00`).toISOString() : undefined,
      created_to: filters.created_to ? new Date(`${filters.created_to}T23:59:59`).toISOString() : undefined,
    });
  } catch (e) {
    error.value = e;
  }
}

/** Yalnızca değişen alanlar: önce → sonra. */
function changes(log: AuditLog): { key: string; before: unknown; after: unknown }[] {
  const keys = new Set([...Object.keys(log.before ?? {}), ...Object.keys(log.after ?? {})]);
  return [...keys]
    .map((key) => ({ key, before: log.before?.[key], after: log.after?.[key] }))
    .filter((c) => JSON.stringify(c.before) !== JSON.stringify(c.after));
}
const show = (v: unknown) => (v === undefined || v === null ? "–" : typeof v === "object" ? JSON.stringify(v) : String(v));
function actorLabel(log: AuditLog) {
  return log.actor_type === "system" ? "Sistem" : nameOf(log.actor_id);
}

onMounted(() => { void loadUsers(); void load(); });
</script>

<template>
  <section>
    <PageHeader title="Denetim kayıtları" subtitle="Kim, neyi, ne zaman değiştirdi; kayıtlar değiştirilemez" />
    <div class="toolbar">
      <label class="field"><span>Kayıt türü</span>
        <select v-model="filters.entity_type" @change="page = 1; load()"><option value="">Tümü</option><option v-for="(l, k) in ENTITIES" :key="k" :value="k">{{ l }}</option></select>
      </label>
      <label class="field"><span>İşlem</span><input v-model="filters.action" placeholder="ör. quote.approved" @change="page = 1; load()" /></label>
      <label class="field"><span>Başlangıç</span><input v-model="filters.created_from" type="date" @change="page = 1; load()" /></label>
      <label class="field"><span>Bitiş</span><input v-model="filters.created_to" type="date" @change="page = 1; load()" /></label>
    </div>
    <ErrorBanner :error="error" />
    <EmptyState v-if="data && data.items.length === 0" title="Kayıt yok" />
    <div v-else-if="data" class="table-wrap">
      <table class="table">
        <thead><tr><th>Zaman</th><th>Kim</th><th>İşlem</th><th>Kayıt</th><th></th></tr></thead>
        <tbody>
          <template v-for="log in data.items" :key="log.id">
            <tr>
              <td>{{ formatDateTime(log.created_at) }}</td>
              <td>{{ actorLabel(log) }}<span class="sub">{{ log.actor_role }}</span></td>
              <td><code>{{ log.action }}</code></td>
              <td>{{ ENTITIES[log.entity_type] ?? log.entity_type }}<span class="sub">{{ log.entity_id }}</span></td>
              <td><button v-if="changes(log).length" type="button" class="btn btn--small" :aria-expanded="expanded === log.id" @click="expanded = expanded === log.id ? null : log.id">{{ expanded === log.id ? "Gizle" : "Değişiklikler" }}</button></td>
            </tr>
            <tr v-if="expanded === log.id" class="diff-row">
              <td colspan="5">
                <table class="diff">
                  <thead><tr><th>Alan</th><th>Önce</th><th>Sonra</th></tr></thead>
                  <tbody>
                    <tr v-for="c in changes(log)" :key="c.key"><td><code>{{ c.key }}</code></td><td>{{ show(c.before) }}</td><td>{{ show(c.after) }}</td></tr>
                  </tbody>
                </table>
                <small v-if="log.correlation_id" class="muted">Correlation ID: {{ log.correlation_id }}</small>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
    <PaginationBar v-if="data && data.total > data.page_size" :page="data.page" :page-size="data.page_size" :total="data.total" @change="(p) => { page = p; load(); }" />
  </section>
</template>

<style scoped>
.sub { display: block; color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }
code { font-size: 12px; background: var(--chip); padding: 1px 6px; border-radius: 4px; }
.diff-row td { background: var(--bg); }
.diff { width: 100%; border-collapse: collapse; font-size: 13px; margin-bottom: 6px; }
.diff th, .diff td { text-align: left; padding: 4px 8px; border-bottom: 1px solid var(--line); overflow-wrap: anywhere; }
</style>
