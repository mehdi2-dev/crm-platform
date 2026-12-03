<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";

import { API } from "@/api/client";
import type { Category, Product } from "@/api/resources";
import ErrorBanner from "@/components/ErrorBanner.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import { useSessionStore } from "@/stores/session";
import { emptyToNull } from "@/utils/format";

const props = defineProps<{ open: boolean; product?: Product | null; categories: Category[] }>();
const emit = defineEmits<{ close: []; saved: [product: Product] }>();
const session = useSessionStore();
const editing = computed(() => Boolean(props.product));
const form = reactive({
  category_id: "", sku: "", name: "", description: "", type: "physical",
  unit_price: "", vat_rate: "20.00", stock: 0,
});
const saving = ref(false);
const error = ref<unknown>(null);

watch(() => props.open, (open) => {
  if (!open) return;
  const p = props.product;
  Object.assign(form, {
    category_id: p?.category_id ?? props.categories[0]?.id ?? "", sku: p?.sku ?? "", name: p?.name ?? "",
    description: p?.description ?? "", type: p?.type ?? "physical", unit_price: p?.unit_price ?? "",
    vat_rate: p?.vat_rate ?? "20.00", stock: p?.stock ?? 0,
  });
  error.value = null;
}, { immediate: true });

async function submit() {
  saving.value = true;
  error.value = null;
  try {
    const product = editing.value
      ? await session.http.patch<Product>(`${API}/products/${props.product!.id}`, emptyToNull({
          category_id: form.category_id, name: form.name, description: form.description,
          unit_price: form.unit_price, vat_rate: form.vat_rate,
        }))
      : await session.http.post<Product>(`${API}/products`, emptyToNull({
          ...form, stock: form.type === "physical" ? Number(form.stock) : null,
        }));
    emit("saved", product);
  } catch (e) {
    error.value = e;
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ModalDialog :open="open" :title="editing ? 'Ürünü düzenle' : 'Yeni ürün'" wide @close="emit('close')">
    <form id="product-form" class="form-grid" @submit.prevent="submit">
      <label class="field"><span>SKU *</span>
        <input v-model="form.sku" minlength="2" maxlength="40" required :disabled="editing" placeholder="FRN-KNV-10" />
      </label>
      <label class="field"><span>Kategori *</span>
        <select v-model="form.category_id" required>
          <option v-for="c in categories" :key="c.id" :value="c.id">{{ c.name }}</option>
        </select>
      </label>
      <label class="field field--full"><span>Ürün adı *</span><input v-model="form.name" minlength="2" maxlength="200" required autofocus /></label>
      <label class="field"><span>Tür</span>
        <select v-model="form.type" :disabled="editing">
          <option value="physical">Fiziksel ürün (stoklu)</option>
          <option value="service">Hizmet (stoksuz)</option>
        </select>
      </label>
      <label v-if="!editing && form.type === 'physical'" class="field"><span>Açılış stoğu</span>
        <input v-model.number="form.stock" type="number" min="0" step="1" />
      </label>
      <label class="field"><span>Birim fiyat (TL, KDV hariç) *</span>
        <input v-model="form.unit_price" inputmode="decimal" pattern="\d+(\.\d{1,2})?" required placeholder="150000.00" />
      </label>
      <label class="field"><span>KDV oranı (%) *</span>
        <select v-model="form.vat_rate"><option value="0.00">%0</option><option value="1.00">%1</option><option value="10.00">%10</option><option value="20.00">%20</option></select>
      </label>
      <label class="field field--full"><span>Açıklama</span><textarea v-model="form.description" rows="3" maxlength="2000"></textarea></label>
    </form>
    <p v-if="editing" class="muted">Fiyat değişikliği mevcut teklifleri etkilemez; teklifler kendi fiyat kopyasını taşır.</p>
    <ErrorBanner :error="error" />
    <template #footer>
      <button type="button" class="btn" @click="emit('close')">Vazgeç</button>
      <button type="submit" form="product-form" class="btn btn--primary" :disabled="saving">Kaydet</button>
    </template>
  </ModalDialog>
</template>
