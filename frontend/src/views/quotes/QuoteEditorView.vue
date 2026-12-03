<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

import { API } from "@/api/client";
import type { Customer, Page, Product, Quote } from "@/api/resources";
import ErrorBanner from "@/components/ErrorBanner.vue";
import PageHeader from "@/components/PageHeader.vue";
import { useSessionStore } from "@/stores/session";
import { useToastStore } from "@/stores/toast";
import { formatMoney, formatRate } from "@/utils/format";
import { priceQuote } from "@/utils/pricing";

/** Teklif oluşturma ve revizyon (rest.md §2.6). Revizyon yeni bir versiyon açar; eski
 *  versiyon değişmez. Fiyatlar kaydetme anında üründen kopyalanır (ADR-0007). */
const route = useRoute();
const router = useRouter();
const session = useSessionStore();
const toast = useToastStore();

const quoteId = computed(() => (route.params.id ? String(route.params.id) : null));
const revising = computed(() => quoteId.value !== null);
const quote = ref<Quote | null>(null);
const products = ref<Product[]>([]);
const customerQuery = ref("");
const customerOptions = ref<Customer[]>([]);
const saving = ref(false);
const error = ref<unknown>(null);
const loadError = ref<unknown>(null);

interface EditorLine { product_id: string; quantity: number; discount_rate: string }
const defaultValidUntil = () => new Date(Date.now() + 30 * 86_400_000).toISOString().slice(0, 10);
const form = reactive({
  customer_id: String(route.query.customer_id ?? ""),
  valid_until: defaultValidUntil(),
  header_discount_rate: "0.00",
  notes: "",
  lines: [] as EditorLine[],
});

const productById = computed(() => new Map(products.value.map((p) => [p.id, p])));
const preview = computed(() =>
  priceQuote(
    form.lines.map((l) => {
      const p = productById.value.get(l.product_id);
      return { unit_price: p?.unit_price ?? "0", vat_rate: p?.vat_rate ?? "0", quantity: l.quantity, discount_rate: l.discount_rate || "0" };
    }),
    form.header_discount_rate || "0",
  ),
);
const today = new Date().toISOString().slice(0, 10);

function addLine() {
  form.lines.push({ product_id: "", quantity: 1, discount_rate: "0.00" });
}

async function searchCustomers() {
  const q = customerQuery.value.trim();
  if (q.length < 2) return;
  customerOptions.value = (await session.http.get<Page<Customer>>(`${API}/customers`, { q, page_size: 10 })).items;
}

async function init() {
  try {
    const page = await session.http.get<Page<Product>>(`${API}/products`, { page_size: 100, is_active: true });
    products.value = page.items;
    if (revising.value) {
      const q = await session.http.get<Quote>(`${API}/quotes/${quoteId.value}`);
      quote.value = q;
      const v = q.current_version!;
      Object.assign(form, {
        customer_id: q.customer_id,
        valid_until: v.valid_until < today ? defaultValidUntil() : v.valid_until,
        header_discount_rate: v.header_discount_rate, notes: v.notes ?? "",
        lines: (v.lines ?? []).map((l) => ({ product_id: l.product_id, quantity: l.quantity, discount_rate: l.discount_rate })),
      });
      // Pasife alınmış ürün listede olmasa da revizyonda adıyla görünsün.
      for (const l of v.lines ?? []) {
        if (!productById.value.has(l.product_id)) {
          products.value.push({ id: l.product_id, name: `${l.product_name} (pasif)`, sku: l.sku, unit_price: l.unit_price, vat_rate: l.vat_rate, type: l.product_type as Product["type"], category_id: "", description: null, stock: null, is_active: false, created_at: "", updated_at: "" });
        }
      }
    } else if (form.customer_id) {
      const c = await session.http.get<Customer>(`${API}/customers/${form.customer_id}`);
      customerOptions.value = [c];
    }
    if (form.lines.length === 0) addLine();
  } catch (e) {
    loadError.value = e;
  }
}

async function save() {
  saving.value = true;
  error.value = null;
  const content = {
    valid_until: form.valid_until,
    header_discount_rate: form.header_discount_rate || "0",
    notes: form.notes.trim() || null,
    lines: form.lines.filter((l) => l.product_id).map((l) => ({ ...l, discount_rate: l.discount_rate || "0" })),
  };
  try {
    const saved = revising.value
      ? await session.http.post<Quote>(`${API}/quotes/${quoteId.value}/revisions`, content)
      : await session.http.post<Quote>(`${API}/quotes`, { ...content, customer_id: form.customer_id });
    toast.show(revising.value ? `Yeni versiyon oluşturuldu (v${saved.current_version_no}).` : `${saved.quote_number} oluşturuldu.`, "success");
    await router.push(`/quotes/${saved.id}`);
  } catch (e) {
    error.value = e;
  } finally {
    saving.value = false;
  }
}

const canSave = computed(() =>
  (revising.value || form.customer_id) && form.valid_until && form.lines.some((l) => l.product_id && l.quantity > 0),
);

onMounted(init);
</script>

<template>
  <section>
    <PageHeader
      :title="revising ? `Revizyon: ${quote?.quote_number ?? ''}` : 'Yeni teklif'"
      :subtitle="revising ? 'Kaydedince yeni bir versiyon oluşur; önceki versiyon değişmez.' : 'Fiyatlar kaydetme anında üründen kopyalanır.'"
    >
      <template #before>
        <RouterLink :to="revising ? `/quotes/${quoteId}` : '/quotes'" class="back-link">← {{ revising ? "Teklife dön" : "Teklifler" }}</RouterLink>
      </template>
    </PageHeader>
    <ErrorBanner :error="loadError" />

    <form v-if="!loadError" class="stack" @submit.prevent="save">
      <section class="card">
        <div class="form-grid">
          <template v-if="!revising">
            <label class="field"><span>Müşteri ara</span>
              <input v-model="customerQuery" type="search" placeholder="En az 2 harf" @input="searchCustomers" />
            </label>
            <label class="field"><span>Müşteri *</span>
              <select v-model="form.customer_id" required>
                <option value="" disabled>Seçin</option>
                <option v-for="c in customerOptions" :key="c.id" :value="c.id">{{ c.display_name }}</option>
              </select>
            </label>
          </template>
          <label class="field"><span>Geçerlilik tarihi *</span>
            <input v-model="form.valid_until" type="date" :min="today" required />
          </label>
          <label class="field"><span>Genel indirim (%)</span>
            <input v-model="form.header_discount_rate" inputmode="decimal" placeholder="0.00" />
          </label>
          <label class="field field--full"><span>Notlar</span>
            <textarea v-model="form.notes" rows="2" maxlength="4000" placeholder="Teslimat süresi, ödeme koşulları…"></textarea>
          </label>
        </div>
      </section>

      <section class="card">
        <div class="card__head">
          <h3>Kalemler</h3>
          <button type="button" class="btn btn--small" @click="addLine">Kalem ekle</button>
        </div>
        <div class="table-wrap">
          <table class="table lines">
            <thead>
              <tr><th>Ürün</th><th class="num">Birim fiyat</th><th class="num">Miktar</th><th class="num">İndirim %</th><th class="num">KDV hariç</th><th class="num">Toplam</th><th></th></tr>
            </thead>
            <tbody>
              <tr v-for="(line, i) in form.lines" :key="i">
                <td>
                  <select v-model="line.product_id" class="input" :aria-label="`Kalem ${i + 1} ürün`">
                    <option value="" disabled>Ürün seçin</option>
                    <option v-for="p in products" :key="p.id" :value="p.id" :disabled="!p.is_active && !form.lines.some((l) => l.product_id === p.id)">
                      {{ p.name }} · {{ p.sku }}{{ p.stock === 0 ? " (stok yok)" : "" }}
                    </option>
                  </select>
                </td>
                <td class="num">{{ formatMoney(productById.get(line.product_id)?.unit_price) }}</td>
                <td class="num"><input v-model.number="line.quantity" class="input input--num" type="number" min="1" step="1" :aria-label="`Kalem ${i + 1} miktar`" /></td>
                <td class="num"><input v-model="line.discount_rate" class="input input--num" inputmode="decimal" :aria-label="`Kalem ${i + 1} indirim`" /></td>
                <td class="num">{{ formatMoney(preview.lines[i]?.net) }}</td>
                <td class="num">{{ formatMoney(preview.lines[i]?.total) }}</td>
                <td><button type="button" class="btn btn--small" :disabled="form.lines.length === 1" aria-label="Kalemi sil" @click="form.lines.splice(i, 1)">×</button></td>
              </tr>
            </tbody>
          </table>
        </div>
        <dl class="totals">
          <div><dt>Ara toplam</dt><dd>{{ formatMoney(preview.subtotal) }}</dd></div>
          <div><dt>İndirim</dt><dd>−{{ formatMoney(preview.discount_total) }} <small class="muted">(efektif {{ formatRate(preview.effective_discount_rate) }})</small></dd></div>
          <div><dt>KDV hariç</dt><dd>{{ formatMoney(preview.net_total) }}</dd></div>
          <div><dt>KDV</dt><dd>{{ formatMoney(preview.vat_total) }}</dd></div>
          <div class="totals__grand"><dt>Genel toplam</dt><dd>{{ formatMoney(preview.grand_total) }}</dd></div>
        </dl>
        <p class="muted">Tutarlar önizlemedir; kesin hesap kaydedince sunucuda yapılır. Efektif indirim onay eşiğini aşarsa teklif onaya gönderildiğinde yöneticiye gider.</p>
      </section>

      <ErrorBanner :error="error" />
      <div class="row">
        <button type="submit" class="btn btn--primary" :disabled="saving || !canSave">{{ revising ? "Yeni versiyonu kaydet" : "Teklifi kaydet" }}</button>
        <RouterLink :to="revising ? `/quotes/${quoteId}` : '/quotes'" class="btn">Vazgeç</RouterLink>
      </div>
    </form>
  </section>
</template>

<style scoped>
h3 { margin: 0; font-size: 16px; }
.lines { min-width: 760px; }
.lines td:first-child { min-width: 260px; }
.input { font: inherit; padding: 7px 10px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); color: var(--fg); width: 100%; }
.input--num { width: 96px; text-align: right; }
.totals { display: grid; gap: 6px; margin: 0; justify-self: end; min-width: min(340px, 100%); }
.totals div { display: flex; justify-content: space-between; gap: 24px; }
.totals dt { color: var(--muted); }
.totals dd { margin: 0; font-variant-numeric: tabular-nums; text-align: right; }
.totals__grand { border-top: 1px solid var(--line); padding-top: 8px; font-weight: 700; font-size: 17px; }
.totals__grand dt { color: var(--fg); }
</style>
