<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { API } from "@/api/client";
import type { Customer, Page } from "@/api/resources";
import EmptyState from "@/components/EmptyState.vue";
import ErrorBanner from "@/components/ErrorBanner.vue";
import PageHeader from "@/components/PageHeader.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { formatDate } from "@/utils/format";
import { CUSTOMER_TYPE } from "@/utils/labels";
import CustomerFormModal from "./CustomerFormModal.vue";

const session = useSessionStore();
const router = useRouter();
const { load: loadUsers, nameOf } = useUsers();
const filters = reactive({ q: "", type: "", city: "" });
const page = ref(1);
const data = ref<Page<Customer> | null>(null);
const loading = ref(false);
const error = ref<unknown>(null);
const creating = ref(false);
let timer: ReturnType<typeof setTimeout> | undefined;

async function load() {
  loading.value = true;
  error.value = null;
  try {
    data.value = await session.http.get<Page<Customer>>(`${API}/customers`, {
      page: page.value, page_size: 20, type: filters.type || undefined,
      q: filters.q.trim().length >= 2 ? filters.q.trim() : undefined, city: filters.city.trim() || undefined,
    });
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
    <PageHeader title="Müşteriler" subtitle="Bireysel ve kurumsal müşteriler">
      <button v-if="session.can('customers.create')" type="button" class="btn btn--primary" @click="creating = true">Yeni müşteri</button>
    </PageHeader>
    <div class="toolbar">
      <label class="field field--search"><span>Ara</span>
        <input v-model="filters.q" type="search" placeholder="Ad, firma, vergi no, e-posta" @input="debounced" />
      </label>
      <label class="field"><span>Tip</span>
        <select v-model="filters.type" @change="page = 1; load()">
          <option value="">Tümü</option>
          <option v-for="(label, key) in CUSTOMER_TYPE" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label class="field"><span>Şehir</span><input v-model="filters.city" @input="debounced" /></label>
    </div>
    <ErrorBanner :error="error" />
    <p v-if="loading && !data" class="loading">Yükleniyor…</p>
    <EmptyState v-else-if="data && data.items.length === 0" title="Müşteri bulunamadı" />
    <div v-else-if="data" class="table-wrap">
      <table class="table">
        <thead><tr><th>Müşteri</th><th>Tip</th><th>İletişim</th><th>Şehir</th><th>Sorumlu</th><th>Oluşturma</th></tr></thead>
        <tbody>
          <tr v-for="c in data.items" :key="c.id" class="clickable" @click="router.push(`/customers/${c.id}`)">
            <td>
              <RouterLink :to="`/customers/${c.id}`" @click.stop>{{ c.display_name }}</RouterLink>
              <span v-if="c.tax_number" class="sub">VKN {{ c.tax_number }}</span>
            </td>
            <td><StatusBadge :label="CUSTOMER_TYPE[c.type] ?? c.type" /></td>
            <td>{{ c.email }}<span class="sub">{{ c.phone }}</span></td>
            <td>{{ c.city ?? "–" }}</td>
            <td>{{ nameOf(c.owner_id) }}</td>
            <td>{{ formatDate(c.created_at) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <PaginationBar v-if="data && data.total > data.page_size" :page="data.page" :page-size="data.page_size" :total="data.total" @change="(p) => { page = p; load(); }" />
    <CustomerFormModal :open="creating" @close="creating = false" @saved="(c) => { creating = false; router.push(`/customers/${c.id}`); }" />
  </section>
</template>
