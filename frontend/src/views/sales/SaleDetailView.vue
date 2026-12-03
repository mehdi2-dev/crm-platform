<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";

import { API } from "@/api/client";
import { downloadFile } from "@/api/download";
import { userMessage } from "@/api/errors";
import type { Customer, Sale } from "@/api/resources";
import ErrorBanner from "@/components/ErrorBanner.vue";
import InfoList from "@/components/InfoList.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import PageHeader from "@/components/PageHeader.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { useToastStore } from "@/stores/toast";
import { formatDateTime, formatMoney, formatRate } from "@/utils/format";
import { SALE_STATUS } from "@/utils/labels";

const route = useRoute();
const session = useSessionStore();
const toast = useToastStore();
const { load: loadUsers, nameOf } = useUsers();
const id = computed(() => String(route.params.id));
const sale = ref<Sale | null>(null);
const customer = ref<Customer | null>(null);
const error = ref<unknown>(null);
const actionError = ref<unknown>(null);
const busy = ref(false);
const cancelling = ref(false);
const reason = ref("");

async function load() {
  error.value = null;
  try {
    sale.value = await session.http.get<Sale>(`${API}/sales/${id.value}`);
    customer.value = await session.http.get<Customer>(`${API}/customers/${sale.value.customer_id}`).catch(() => null);
  } catch (e) {
    error.value = e;
  }
}

async function cancel() {
  busy.value = true;
  actionError.value = null;
  try {
    sale.value = await session.http.post<Sale>(`${API}/sales/${id.value}/cancel`, { reason: reason.value });
    cancelling.value = false;
    toast.show("Satış iptal edildi; stok iade edildi.", "success");
  } catch (e) {
    actionError.value = e;
  } finally {
    busy.value = false;
  }
}

async function downloadPdf() {
  try {
    await downloadFile(session.http, `/files/pdf/sales/${id.value}`, `${sale.value!.sale_number}.pdf`);
  } catch (e) {
    toast.show(userMessage(e), "error", 8000);
  }
}

const info = computed(() => {
  const s = sale.value;
  if (!s) return [];
  return [
    { label: "Müşteri", value: customer.value?.display_name }, { label: "Sorumlu", value: nameOf(s.owner_id) },
    { label: "Satış tarihi", value: formatDateTime(s.sold_at) }, { label: "Efektif indirim", value: formatRate(s.effective_discount_rate) },
    ...(s.cancelled_at ? [{ label: "İptal tarihi", value: formatDateTime(s.cancelled_at) }, { label: "İptal gerekçesi", value: s.cancel_reason }] : []),
  ];
});

onMounted(() => { void loadUsers(); void load(); });
watch(id, load);
</script>

<template>
  <section>
    <ErrorBanner :error="error" />
    <template v-if="sale">
      <PageHeader :title="sale.sale_number" :subtitle="customer?.display_name">
        <template #before><RouterLink to="/sales" class="back-link">← Satışlar</RouterLink></template>
        <RouterLink :to="`/quotes/${sale.quote_id}`" class="btn">Teklifi aç</RouterLink>
        <button type="button" class="btn" @click="downloadPdf">PDF indir</button>
        <button v-if="sale.allowed_actions?.includes('cancel')" type="button" class="btn btn--danger" @click="reason = ''; actionError = null; cancelling = true">İptal et</button>
      </PageHeader>
      <section class="card">
        <div class="card__head">
          <h3>Satış bilgileri</h3>
          <StatusBadge :label="SALE_STATUS[sale.status] ?? sale.status" :tone="sale.status === 'cancelled' ? 'danger' : 'success'" />
        </div>
        <InfoList :items="info" />
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>Ürün</th><th class="num">Miktar</th><th class="num">Birim fiyat</th><th class="num">İndirim</th><th class="num">KDV hariç</th><th class="num">Toplam</th></tr></thead>
            <tbody>
              <tr v-for="l in sale.lines" :key="l.line_no">
                <td>{{ l.product_name }}<span class="sub">{{ l.sku }}</span></td>
                <td class="num">{{ l.quantity }}</td>
                <td class="num">{{ formatMoney(l.unit_price) }}</td>
                <td class="num">{{ formatRate(l.discount_rate) }}</td>
                <td class="num">{{ formatMoney(l.line_net) }}</td>
                <td class="num">{{ formatMoney(l.line_total) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <dl class="totals">
          <div><dt>KDV hariç</dt><dd>{{ formatMoney(sale.net_total) }}</dd></div>
          <div><dt>KDV</dt><dd>{{ formatMoney(sale.vat_total) }}</dd></div>
          <div class="totals__grand"><dt>Genel toplam</dt><dd>{{ formatMoney(sale.grand_total) }}</dd></div>
        </dl>
      </section>

      <ModalDialog :open="cancelling" title="Satışı iptal et" @close="cancelling = false">
        <p class="muted">Fiziksel ürünlerin stoğu iade edilir. Satıştan 30 gün sonra iptal yalnızca satış müdürü tarafından yapılabilir.</p>
        <label class="field"><span>Gerekçe *</span><textarea v-model="reason" rows="3" maxlength="2000"></textarea></label>
        <ErrorBanner :error="actionError" />
        <template #footer>
          <button type="button" class="btn" @click="cancelling = false">Vazgeç</button>
          <button type="button" class="btn btn--danger" :disabled="busy || !reason.trim()" @click="cancel">İptal et</button>
        </template>
      </ModalDialog>
    </template>
    <p v-else-if="!error" class="loading">Yükleniyor…</p>
  </section>
</template>

<style scoped>
h3 { margin: 0; font-size: 16px; }
.sub { display: block; color: var(--muted); font-size: 12px; }
.totals { display: grid; gap: 6px; margin: 0; justify-self: end; min-width: min(320px, 100%); }
.totals div { display: flex; justify-content: space-between; gap: 24px; }
.totals dt { color: var(--muted); }
.totals dd { margin: 0; font-variant-numeric: tabular-nums; }
.totals__grand { border-top: 1px solid var(--line); padding-top: 8px; font-weight: 700; }
</style>
