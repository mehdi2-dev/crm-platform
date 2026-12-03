<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { API } from "@/api/client";
import type { Category, Page, Product } from "@/api/resources";
import EmptyState from "@/components/EmptyState.vue";
import ErrorBanner from "@/components/ErrorBanner.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import PageHeader from "@/components/PageHeader.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useSessionStore } from "@/stores/session";
import { useToastStore } from "@/stores/toast";
import { formatMoney, formatRate } from "@/utils/format";
import { PRODUCT_TYPE } from "@/utils/labels";
import ProductFormModal from "./ProductFormModal.vue";

const session = useSessionStore();
const toast = useToastStore();
const router = useRouter();
const manage = computed(() => session.can("catalog.manage"));
const filters = reactive({ q: "", category_id: "", type: "", is_active: "true", sort: "name" });
const page = ref(1);
const data = ref<Page<Product> | null>(null);
const categories = ref<Category[]>([]);
const loading = ref(false);
const error = ref<unknown>(null);
const modal = ref<"" | "product" | "category">("");
const categoryForm = reactive({ name: "", description: "" });
const categoryError = ref<unknown>(null);
let timer: ReturnType<typeof setTimeout> | undefined;

const categoryName = (id: string) => categories.value.find((c) => c.id === id)?.name ?? "–";

async function loadCategories() {
  categories.value = await session.http.get<Category[]>(`${API}/categories`);
}

async function load() {
  loading.value = true;
  error.value = null;
  try {
    data.value = await session.http.get<Page<Product>>(`${API}/products`, {
      page: page.value, page_size: 20, sort: filters.sort,
      q: filters.q.trim().length >= 2 ? filters.q.trim() : undefined,
      category_id: filters.category_id || undefined, type: filters.type || undefined,
      is_active: manage.value ? filters.is_active || undefined : undefined,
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
function apply() { page.value = 1; void load(); }

async function saveCategory() {
  categoryError.value = null;
  try {
    await session.http.post(`${API}/categories`, { name: categoryForm.name, description: categoryForm.description || null });
    toast.show("Kategori eklendi.", "success");
    modal.value = "";
    categoryForm.name = "";
    categoryForm.description = "";
    await loadCategories();
  } catch (e) {
    categoryError.value = e;
  }
}

onMounted(async () => {
  try { await loadCategories(); } catch (e) { error.value = e; }
  await load();
});
</script>

<template>
  <section>
    <PageHeader title="Ürünler" subtitle="Endüstriyel mutfak ekipmanı kataloğu">
      <template v-if="manage">
        <button type="button" class="btn" @click="categoryError = null; modal = 'category'">Yeni kategori</button>
        <button type="button" class="btn btn--primary" :disabled="categories.length === 0" @click="modal = 'product'">Yeni ürün</button>
      </template>
    </PageHeader>
    <div class="toolbar">
      <label class="field field--search"><span>Ara</span>
        <input v-model="filters.q" type="search" placeholder="Ürün adı veya SKU" @input="debounced" />
      </label>
      <label class="field"><span>Kategori</span>
        <select v-model="filters.category_id" @change="apply">
          <option value="">Tümü</option>
          <option v-for="c in categories" :key="c.id" :value="c.id">{{ c.name }}</option>
        </select>
      </label>
      <label class="field"><span>Tür</span>
        <select v-model="filters.type" @change="apply">
          <option value="">Tümü</option>
          <option v-for="(label, key) in PRODUCT_TYPE" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label v-if="manage" class="field"><span>Durum</span>
        <select v-model="filters.is_active" @change="apply">
          <option value="true">Aktif</option><option value="false">Pasif</option><option value="">Tümü</option>
        </select>
      </label>
      <label class="field"><span>Sıralama</span>
        <select v-model="filters.sort" @change="apply">
          <option value="name">Ada göre</option><option value="unit_price">Fiyat (artan)</option><option value="-unit_price">Fiyat (azalan)</option>
        </select>
      </label>
    </div>
    <ErrorBanner :error="error" />
    <p v-if="loading && !data" class="loading">Yükleniyor…</p>
    <EmptyState v-else-if="data && data.items.length === 0" title="Ürün bulunamadı" />
    <div v-else-if="data" class="table-wrap">
      <table class="table">
        <thead><tr><th>Ürün</th><th>Kategori</th><th>Tür</th><th class="num">Birim fiyat</th><th class="num">KDV</th><th class="num">Stok</th><th v-if="manage">Durum</th></tr></thead>
        <tbody>
          <tr v-for="p in data.items" :key="p.id" class="clickable" @click="router.push(`/products/${p.id}`)">
            <td><RouterLink :to="`/products/${p.id}`" @click.stop>{{ p.name }}</RouterLink><span class="sub">{{ p.sku }}</span></td>
            <td>{{ categoryName(p.category_id) }}</td>
            <td>{{ PRODUCT_TYPE[p.type] }}</td>
            <td class="num">{{ formatMoney(p.unit_price) }}</td>
            <td class="num">{{ formatRate(p.vat_rate) }}</td>
            <td class="num">
              <template v-if="p.stock === null">–</template>
              <StatusBadge v-else-if="p.stock === 0" label="Tükendi" tone="danger" />
              <template v-else>{{ p.stock }}</template>
            </td>
            <td v-if="manage"><StatusBadge :label="p.is_active ? 'Aktif' : 'Pasif'" :tone="p.is_active ? 'success' : 'neutral'" /></td>
          </tr>
        </tbody>
      </table>
    </div>
    <PaginationBar v-if="data && data.total > data.page_size" :page="data.page" :page-size="data.page_size" :total="data.total" @change="(p) => { page = p; load(); }" />

    <ProductFormModal :open="modal === 'product'" :categories="categories" @close="modal = ''" @saved="(p) => { modal = ''; router.push(`/products/${p.id}`); }" />
    <ModalDialog :open="modal === 'category'" title="Yeni kategori" @close="modal = ''">
      <form id="category-form" class="stack" @submit.prevent="saveCategory">
        <label class="field"><span>Ad *</span><input v-model="categoryForm.name" minlength="2" maxlength="100" required autofocus /></label>
        <label class="field"><span>Açıklama</span><textarea v-model="categoryForm.description" rows="2" maxlength="1000"></textarea></label>
      </form>
      <ErrorBanner :error="categoryError" />
      <template #footer>
        <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
        <button type="submit" form="category-form" class="btn btn--primary">Kaydet</button>
      </template>
    </ModalDialog>
  </section>
</template>
