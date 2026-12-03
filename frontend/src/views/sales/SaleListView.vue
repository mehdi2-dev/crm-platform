<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";

import { API } from "@/api/client";
import type { Page, Sale } from "@/api/resources";
import EmptyState from "@/components/EmptyState.vue";
import ErrorBanner from "@/components/ErrorBanner.vue";
import PageHeader from "@/components/PageHeader.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useCustomerNames } from "@/composables/useCustomerNames";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { formatDateTime, formatMoney } from "@/utils/format";
import { SALE_STATUS } from "@/utils/labels";

const session = useSessionStore();
const router = useRouter();
const { load: loadUsers, nameOf } = useUsers();
const customers = useCustomerNames();
const status = ref("");
const page = ref(1);
const data = ref<Page<Sale> | null>(null);
const loading = ref(false);
const error = ref<unknown>(null);

async function load() {
  loading.value = true;
  error.value = null;
  try {
    data.value = await session.http.get<Page<Sale>>(`${API}/sales`, { page: page.value, page_size: 20, status: status.value || undefined });
    void customers.load(data.value.items.map((s) => s.customer_id));
  } catch (e) {
    error.value = e;
  } finally {
    loading.value = false;
  }
}

onMounted(() => { void loadUsers(); void load(); });
</script>

<template>
  <section>
    <PageHeader title="Satışlar" subtitle="Onaylı tekliflerden oluşan satışlar; satış teklif sayfasından başlatılır" />
    <div class="toolbar">
      <label class="field"><span>Durum</span>
        <select v-model="status" @change="page = 1; load()">
          <option value="">Tümü</option>
          <option v-for="(label, key) in SALE_STATUS" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
    </div>
    <ErrorBanner :error="error" />
    <p v-if="loading && !data" class="loading">Yükleniyor…</p>
    <EmptyState v-else-if="data && data.items.length === 0" title="Satış yok" hint="Onaylanmış bir teklifin sayfasından “Satışa dönüştür” ile satış oluşturulur." />
    <div v-else-if="data" class="table-wrap">
      <table class="table">
        <thead><tr><th>Satış</th><th>Müşteri</th><th>Durum</th><th>Sorumlu</th><th>Tarih</th><th class="num">Genel toplam</th></tr></thead>
        <tbody>
          <tr v-for="s in data.items" :key="s.id" class="clickable" @click="router.push(`/sales/${s.id}`)">
            <td><RouterLink :to="`/sales/${s.id}`" @click.stop>{{ s.sale_number }}</RouterLink></td>
            <td>{{ customers.nameOf(s.customer_id) }}</td>
            <td><StatusBadge :label="SALE_STATUS[s.status] ?? s.status" :tone="s.status === 'cancelled' ? 'danger' : 'success'" /></td>
            <td>{{ nameOf(s.owner_id) }}</td>
            <td>{{ formatDateTime(s.sold_at) }}</td>
            <td class="num">{{ formatMoney(s.grand_total) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <PaginationBar v-if="data && data.total > data.page_size" :page="data.page" :page-size="data.page_size" :total="data.total" @change="(p) => { page = p; load(); }" />
  </section>
</template>
