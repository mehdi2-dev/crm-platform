<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { API } from "@/api/client";
import type { Category, Page, Product, StockMovement } from "@/api/resources";
import ErrorBanner from "@/components/ErrorBanner.vue";
import InfoList from "@/components/InfoList.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import PageHeader from "@/components/PageHeader.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { useToastStore } from "@/stores/toast";
import { formatDateTime, formatMoney, formatRate } from "@/utils/format";
import { MOVEMENT_TYPE, PRODUCT_TYPE } from "@/utils/labels";
import ProductFormModal from "./ProductFormModal.vue";

const route = useRoute();
const router = useRouter();
const session = useSessionStore();
const toast = useToastStore();
const { load: loadUsers, nameOf } = useUsers();
const id = computed(() => String(route.params.id));
const product = ref<Product | null>(null);
const categories = ref<Category[]>([]);
const movements = ref<Page<StockMovement> | null>(null);
const movementPage = ref(1);
const error = ref<unknown>(null);
const actionError = ref<unknown>(null);
const busy = ref(false);
const modal = ref<"" | "edit" | "stock" | "delete">("");
const stockForm = reactive({ quantity_delta: 0, reason: "" });
const manage = computed(() => session.can("catalog.manage"));
const tracksStock = computed(() => product.value?.type === "physical");

async function load() {
  error.value = null;
  try {
    const [p, cats] = await Promise.all([
      session.http.get<Product>(`${API}/products/${id.value}`),
      session.http.get<Category[]>(`${API}/categories`),
    ]);
    product.value = p;
    categories.value = cats;
    if (p.type === "physical") await loadMovements();
  } catch (e) {
    error.value = e;
  }
}

async function loadMovements() {
  movements.value = await session.http.get<Page<StockMovement>>(
    `${API}/products/${id.value}/stock-movements`, { page: movementPage.value, page_size: 10 },
  );
}

async function run(action: () => Promise<unknown>, message: string) {
  busy.value = true;
  actionError.value = null;
  try {
    await action();
    modal.value = "";
    toast.show(message, "success");
    await load();
  } catch (e) {
    actionError.value = e;
  } finally {
    busy.value = false;
  }
}

const toggleActive = () => run(
  () => session.http.post(`${API}/products/${id.value}/${product.value!.is_active ? "deactivate" : "activate"}`),
  product.value!.is_active ? "Ürün pasife alındı; yeni tekliflerde seçilemez." : "Ürün aktifleştirildi.",
);
const adjustStock = () => run(
  () => session.http.post(`${API}/products/${id.value}/stock-adjustments`, {
    quantity_delta: Number(stockForm.quantity_delta), reason: stockForm.reason,
  }), "Stok güncellendi.",
);

async function remove() {
  busy.value = true;
  actionError.value = null;
  try {
    await session.http.delete(`${API}/products/${id.value}`);
    toast.show("Ürün silindi.", "success");
    await router.push("/products");
  } catch (e) {
    actionError.value = e; // teklifte kullanılan ürün silinemez (409 resource_in_use)
  } finally {
    busy.value = false;
  }
}

const info = computed(() => {
  const p = product.value;
  if (!p) return [];
  return [
    { label: "SKU", value: p.sku },
    { label: "Kategori", value: categories.value.find((c) => c.id === p.category_id)?.name },
    { label: "Tür", value: PRODUCT_TYPE[p.type] },
    { label: "Birim fiyat (KDV hariç)", value: formatMoney(p.unit_price) },
    { label: "KDV", value: formatRate(p.vat_rate) },
    { label: "Stok", value: p.stock === null ? "Stok takibi yok" : String(p.stock) },
    { label: "Son güncelleme", value: formatDateTime(p.updated_at) },
  ];
});

onMounted(() => { void loadUsers(); void load(); });
watch(id, load);
</script>

<template>
  <section>
    <ErrorBanner :error="error" />
    <template v-if="product">
      <PageHeader :title="product.name">
        <template #before><RouterLink to="/products" class="back-link">← Ürünler</RouterLink></template>
        <button v-if="manage" type="button" class="btn" @click="modal = 'edit'">Düzenle</button>
        <button v-if="manage" type="button" class="btn" :disabled="busy" @click="toggleActive">{{ product.is_active ? "Pasife al" : "Aktifleştir" }}</button>
        <button v-if="tracksStock && session.can('stock.adjust')" type="button" class="btn btn--primary" @click="stockForm.quantity_delta = 0; stockForm.reason = ''; actionError = null; modal = 'stock'">Stok düzelt</button>
      </PageHeader>
      <ErrorBanner v-if="!modal" :error="actionError" />
      <div class="detail-grid">
        <div class="stack">
          <section class="card">
            <div class="card__head">
              <h3>Ürün bilgileri</h3>
              <StatusBadge :label="product.is_active ? 'Aktif' : 'Pasif'" :tone="product.is_active ? 'success' : 'neutral'" />
            </div>
            <InfoList :items="info" />
            <p v-if="product.description">{{ product.description }}</p>
          </section>
          <section v-if="tracksStock" class="card">
            <h3>Stok hareketleri</h3>
            <p v-if="!movements || movements.items.length === 0" class="muted">Hareket yok.</p>
            <div v-else class="table-wrap">
              <table class="table">
                <thead><tr><th>Tarih</th><th>Hareket</th><th class="num">Miktar</th><th class="num">Sonraki stok</th><th>Açıklama</th></tr></thead>
                <tbody>
                  <tr v-for="m in movements.items" :key="m.id">
                    <td>{{ formatDateTime(m.created_at) }}<span class="sub">{{ nameOf(m.created_by) }}</span></td>
                    <td>{{ MOVEMENT_TYPE[m.movement_type] ?? m.movement_type }}</td>
                    <td class="num">{{ m.quantity_delta > 0 ? "+" : "" }}{{ m.quantity_delta }}</td>
                    <td class="num">{{ m.stock_after }}</td>
                    <td>{{ m.reason ?? "–" }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <PaginationBar v-if="movements && movements.total > movements.page_size" :page="movements.page" :page-size="movements.page_size" :total="movements.total" @change="(p) => { movementPage = p; loadMovements(); }" />
          </section>
        </div>
        <aside v-if="manage" class="stack">
          <button type="button" class="btn btn--danger" @click="actionError = null; modal = 'delete'">Ürünü sil</button>
        </aside>
      </div>

      <ProductFormModal :open="modal === 'edit'" :product="product" :categories="categories" @close="modal = ''" @saved="() => { modal = ''; toast.show('Ürün güncellendi.', 'success'); load(); }" />

      <ModalDialog :open="modal === 'stock'" title="Stok düzelt" @close="modal = ''">
        <p class="muted">Mevcut stok: <strong>{{ product.stock }}</strong>. Artış için pozitif, azalış için negatif girin.</p>
        <form id="stock-form" class="form-grid" @submit.prevent="adjustStock">
          <label class="field"><span>Miktar *</span><input v-model.number="stockForm.quantity_delta" type="number" step="1" required autofocus /></label>
          <label class="field"><span>Yeni stok</span><input :value="(product.stock ?? 0) + Number(stockForm.quantity_delta || 0)" disabled /></label>
          <label class="field field--full"><span>Gerekçe *</span><input v-model="stockForm.reason" maxlength="1000" required placeholder="Ör. sayım farkı, depo girişi" /></label>
        </form>
        <ErrorBanner :error="actionError" />
        <template #footer>
          <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
          <button type="submit" form="stock-form" class="btn btn--primary" :disabled="busy || !stockForm.quantity_delta || !stockForm.reason.trim()">Kaydet</button>
        </template>
      </ModalDialog>

      <ModalDialog :open="modal === 'delete'" title="Ürünü sil" @close="modal = ''">
        <p><strong>{{ product.name }}</strong> silinecek. Bir teklifte kullanılmış ürün silinemez; bunun yerine pasife alın.</p>
        <ErrorBanner :error="actionError" />
        <template #footer>
          <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
          <button type="button" class="btn btn--danger" :disabled="busy" @click="remove">Sil</button>
        </template>
      </ModalDialog>
    </template>
    <p v-else-if="!error" class="loading">Yükleniyor…</p>
  </section>
</template>

<style scoped>
h3 { margin: 0; font-size: 16px; }
.sub { display: block; color: var(--muted); font-size: 12px; }
</style>
