<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { API } from "@/api/client";
import type { Lead, Page } from "@/api/resources";
import EmptyState from "@/components/EmptyState.vue";
import ErrorBanner from "@/components/ErrorBanner.vue";
import PageHeader from "@/components/PageHeader.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { formatDate } from "@/utils/format";
import { LEAD_SOURCE, LEAD_STATUS, STATUS_TONE } from "@/utils/labels";
import LeadFormModal from "./LeadFormModal.vue";

const session = useSessionStore();
const router = useRouter();
const { load: loadUsers, nameOf } = useUsers();

const filters = reactive({ q: "", status: "new,contacted,qualified", source: "", unassigned: false });
const page = ref(1);
const data = ref<Page<Lead> | null>(null);
const loading = ref(false);
const error = ref<unknown>(null);
const creating = ref(false);
let timer: ReturnType<typeof setTimeout> | undefined;

async function load() {
  loading.value = true;
  error.value = null;
  try {
    data.value = await session.http.get<Page<Lead>>(`${API}/leads`, {
      page: page.value, page_size: 20,
      q: filters.q.trim().length >= 2 ? filters.q.trim() : undefined,
      status: filters.status || undefined, source: filters.source || undefined,
      unassigned: filters.unassigned || undefined,
    });
  } catch (e) {
    error.value = e;
  } finally {
    loading.value = false;
  }
}

function search() {
  clearTimeout(timer);
  timer = setTimeout(() => { page.value = 1; void load(); }, 300);
}

function apply() { page.value = 1; void load(); }

function created(lead: Lead) {
  creating.value = false;
  void router.push(`/leads/${lead.id}`);
}

onMounted(() => { void loadUsers(); void load(); });
</script>

<template>
  <section>
    <PageHeader title="Lead'ler" subtitle="Potansiyel müşteriler ve satış öncesi takip">
      <button v-if="session.can('leads.create')" type="button" class="btn btn--primary" @click="creating = true">Yeni lead</button>
    </PageHeader>

    <div class="toolbar">
      <label class="field field--search"><span>Ara</span>
        <input v-model="filters.q" type="search" placeholder="Ad, firma, e-posta, telefon" @input="search" />
      </label>
      <label class="field"><span>Durum</span>
        <select v-model="filters.status" @change="apply">
          <option value="new,contacted,qualified">Açık lead'ler</option>
          <option value="">Tümü</option>
          <option v-for="(label, key) in LEAD_STATUS" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label class="field"><span>Kaynak</span>
        <select v-model="filters.source" @change="apply">
          <option value="">Tümü</option>
          <option v-for="(label, key) in LEAD_SOURCE" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label v-if="session.can('leads.assign')" class="checkbox">
        <input v-model="filters.unassigned" type="checkbox" @change="apply" /> Yalnızca atanmamış
      </label>
    </div>

    <ErrorBanner :error="error" />
    <p v-if="loading && !data" class="loading">Yükleniyor…</p>
    <EmptyState v-else-if="data && data.items.length === 0" title="Lead bulunamadı" hint="Filtreleri değiştirin veya yeni bir lead ekleyin." />
    <div v-else-if="data" class="table-wrap">
      <table class="table">
        <thead>
          <tr><th>Kişi / firma</th><th>İletişim</th><th>Durum</th><th>Kaynak</th><th>Sorumlu</th><th>Oluşturma</th></tr>
        </thead>
        <tbody>
          <tr v-for="lead in data.items" :key="lead.id" class="clickable" @click="router.push(`/leads/${lead.id}`)">
            <td>
              <RouterLink :to="`/leads/${lead.id}`" @click.stop>{{ lead.contact_name }}</RouterLink>
              <span class="sub">{{ lead.company_name }}</span>
            </td>
            <td>{{ lead.email }}<span class="sub">{{ lead.phone }}</span></td>
            <td><StatusBadge :label="LEAD_STATUS[lead.status] ?? lead.status" :tone="STATUS_TONE[lead.status]" /></td>
            <td>{{ LEAD_SOURCE[lead.source] ?? lead.source }}</td>
            <td>{{ nameOf(lead.owner_id) }}</td>
            <td>{{ formatDate(lead.created_at) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <PaginationBar v-if="data && data.total > data.page_size" :page="data.page" :page-size="data.page_size" :total="data.total" @change="(p) => { page = p; load(); }" />

    <LeadFormModal :open="creating" @close="creating = false" @saved="created" />
  </section>
</template>
