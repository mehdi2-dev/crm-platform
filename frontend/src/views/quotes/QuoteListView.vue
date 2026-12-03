<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { API } from "@/api/client";
import type { Page, Quote } from "@/api/resources";
import EmptyState from "@/components/EmptyState.vue";
import ErrorBanner from "@/components/ErrorBanner.vue";
import PageHeader from "@/components/PageHeader.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useCustomerNames } from "@/composables/useCustomerNames";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { formatDate } from "@/utils/format";
import { QUOTE_STATUS, QUOTE_TONE } from "@/utils/labels";

const session = useSessionStore();
const router = useRouter();
const { load: loadUsers, nameOf } = useUsers();
const customers = useCustomerNames();
const filters = reactive({ q: "", status: "draft,pending_approval,approved" });
const page = ref(1);
const data = ref<Page<Quote> | null>(null);
const loading = ref(false);
const error = ref<unknown>(null);
let timer: ReturnType<typeof setTimeout> | undefined;

async function load() {
  loading.value = true;
  error.value = null;
  try {
    data.value = await session.http.get<Page<Quote>>(`${API}/quotes`, {
      page: page.value, page_size: 20, status: filters.status || undefined,
      q: filters.q.trim().length >= 2 ? filters.q.trim() : undefined,
    });
    void customers.load(data.value.items.map((q) => q.customer_id));
  } catch (e) {
    error.value = e;
  } finally {
    loading.value = false;
  }
}

function debounced() {
  clearTimeout(timer);
  timer = setTimeout(() => { page.value = 1; void load(); }, 300);
}

onMounted(() => { void loadUsers(); void load(); });
</script>

<template>
  <section>
    <PageHeader title="Teklifler" subtitle="Versiyonlu teklifler, onay akışı ve PDF">
      <RouterLink v-if="session.can('quotes.create')" to="/quotes/yeni" class="btn btn--primary">Yeni teklif</RouterLink>
    </PageHeader>
    <div class="toolbar">
      <label class="field field--search"><span>Teklif numarası</span>
        <input v-model="filters.q" type="search" placeholder="TKF-2026-…" @input="debounced" />
      </label>
      <label class="field"><span>Durum</span>
        <select v-model="filters.status" @change="page = 1; load()">
          <option value="draft,pending_approval,approved">Açık teklifler</option>
          <option value="pending_approval">Onay bekleyenler</option>
          <option value="">Tümü</option>
          <option v-for="(label, key) in QUOTE_STATUS" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
    </div>
    <ErrorBanner :error="error" />
    <p v-if="loading && !data" class="loading">Yükleniyor…</p>
    <EmptyState v-else-if="data && data.items.length === 0" title="Teklif bulunamadı" />
    <div v-else-if="data" class="table-wrap">
      <table class="table">
        <thead><tr><th>Teklif</th><th>Müşteri</th><th>Durum</th><th>Sorumlu</th><th>Son güncelleme</th></tr></thead>
        <tbody>
          <tr v-for="q in data.items" :key="q.id" class="clickable" @click="router.push(`/quotes/${q.id}`)">
            <td><RouterLink :to="`/quotes/${q.id}`" @click.stop>{{ q.quote_number }}</RouterLink><span class="sub">v{{ q.current_version_no }}</span></td>
            <td>{{ customers.nameOf(q.customer_id) }}</td>
            <td><StatusBadge :label="QUOTE_STATUS[q.status] ?? q.status" :tone="QUOTE_TONE[q.status]" /></td>
            <td>{{ nameOf(q.owner_id) }}</td>
            <td>{{ formatDate(q.updated_at) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <PaginationBar v-if="data && data.total > data.page_size" :page="data.page" :page-size="data.page_size" :total="data.total" @change="(p) => { page = p; load(); }" />
  </section>
</template>
