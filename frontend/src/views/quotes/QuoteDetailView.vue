<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { API } from "@/api/client";
import { downloadFile, fetchBlob, saveBlob } from "@/api/download";
import { ApiError, userMessage } from "@/api/errors";
import type { Customer, Quote, QuoteVersion, Sale } from "@/api/resources";
import ErrorBanner from "@/components/ErrorBanner.vue";
import InfoList from "@/components/InfoList.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import PageHeader from "@/components/PageHeader.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { useToastStore } from "@/stores/toast";
import { formatDate, formatDateTime, formatMoney, formatRate } from "@/utils/format";
import { QUOTE_STATUS, QUOTE_TONE } from "@/utils/labels";

const route = useRoute();
const router = useRouter();
const session = useSessionStore();
const toast = useToastStore();
const { load: loadUsers, nameOf } = useUsers();

const id = computed(() => String(route.params.id));
const quote = ref<Quote | null>(null);
const customer = ref<Customer | null>(null);
const versions = ref<QuoteVersion[]>([]);
const shown = ref<QuoteVersion | null>(null); // ekranda gösterilen versiyon (varsayılan: güncel)
const error = ref<unknown>(null);
const actionError = ref<unknown>(null);
const busy = ref(false);
const modal = ref<"" | "reject" | "sale">("");
const rejectReason = ref("");
const can = (a: string) => quote.value?.allowed_actions?.includes(a) ?? false;
const isCurrent = computed(() => shown.value?.version_no === quote.value?.current_version_no);

async function load() {
  error.value = null;
  try {
    const q = await session.http.get<Quote>(`${API}/quotes/${id.value}`);
    quote.value = q;
    shown.value = q.current_version ?? null;
    const [c, vs] = await Promise.all([
      session.http.get<Customer>(`${API}/customers/${q.customer_id}`).catch(() => null),
      session.http.get<QuoteVersion[]>(`${API}/quotes/${id.value}/versions`),
    ]);
    customer.value = c;
    versions.value = [...vs].sort((a, b) => b.version_no - a.version_no);
  } catch (e) {
    error.value = e;
  }
}

async function showVersion(versionNo: number) {
  if (versionNo === quote.value?.current_version_no) {
    shown.value = quote.value.current_version ?? null;
    return;
  }
  shown.value = await session.http.get<QuoteVersion>(`${API}/quotes/${id.value}/versions/${versionNo}`);
}

async function act(path: string, body: unknown, message: string) {
  busy.value = true;
  actionError.value = null;
  try {
    quote.value = await session.http.post<Quote>(`${API}/quotes/${id.value}/${path}`, body);
    modal.value = "";
    toast.show(message, "success");
    await load();
  } catch (e) {
    actionError.value = e;
  } finally {
    busy.value = false;
  }
}

async function submit() {
  await act("submit", undefined, "Teklif gönderildi.");
  const v = quote.value?.current_version;
  if (v?.status === "approved") toast.show("İndirim eşiğin altında: teklif otomatik onaylandı.", "info");
  else if (v?.status === "pending_approval") toast.show(`İndirim eşiği (${formatRate(v.discount_threshold)}) aşıldı: teklif yönetici onayına gitti.`, "info");
}

async function createSale() {
  busy.value = true;
  actionError.value = null;
  try {
    const sale = await session.http.post<Sale>(`${API}/sales`, {
      quote_id: id.value, version_no: quote.value!.current_version_no,
    });
    toast.show(`${sale.sale_number} oluşturuldu; stok düşüldü.`, "success");
    await router.push(`/sales/${sale.id}`);
  } catch (e) {
    actionError.value = e;
  } finally {
    busy.value = false;
  }
}

// --- PDF ------------------------------------------------------------------------------
const pdfBusy = ref(false);
const pdfPath = computed(() => `/files/pdf/quotes/${id.value}/versions/${shown.value?.version_no}`);

async function preview() {
  // Pencere istek öncesi açılır; aksi halde tarayıcı async sonrası açılan pencereyi engeller.
  const win = window.open("", "_blank");
  pdfBusy.value = true;
  try {
    const { blob } = await fetchBlob(session.http, "POST", `${API}/quotes/${id.value}/versions/${shown.value!.version_no}/preview`);
    if (win) {
      const url = URL.createObjectURL(blob);
      win.location.href = url;
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } else {
      // Açılır pencere engellendiyse uygulamadan çıkmadan dosya olarak indirilir.
      saveBlob(blob, `onizleme-${quote.value!.quote_number}-v${shown.value!.version_no}.pdf`);
    }
  } catch (e) {
    win?.close();
    toast.show(userMessage(e), "error", 8000);
  } finally {
    pdfBusy.value = false;
  }
}

async function downloadPdf() {
  pdfBusy.value = true;
  try {
    await downloadFile(session.http, pdfPath.value, `${quote.value!.quote_number}-v${shown.value!.version_no}.pdf`);
  } catch (e) {
    const hint = e instanceof ApiError && e.status === 404 ? " İsterseniz önizlemeyi açabilirsiniz." : "";
    toast.show(userMessage(e) + hint, "error", 8000);
  } finally {
    pdfBusy.value = false;
  }
}

const info = computed(() => {
  const q = quote.value, v = shown.value;
  if (!q || !v) return [];
  return [
    { label: "Müşteri", value: customer.value?.display_name },
    { label: "Sorumlu", value: nameOf(q.owner_id) },
    { label: "Geçerlilik", value: formatDate(v.valid_until) },
    { label: "Genel indirim", value: formatRate(v.header_discount_rate) },
    { label: "Efektif indirim", value: formatRate(v.effective_discount_rate) },
    { label: "Versiyon tarihi", value: formatDateTime(v.created_at) },
  ];
});

onMounted(() => { void loadUsers(); void load(); });
watch(id, load);
</script>

<template>
  <section>
    <ErrorBanner :error="error" />
    <template v-if="quote && shown">
      <PageHeader :title="quote.quote_number" :subtitle="customer?.display_name">
        <template #before><RouterLink to="/quotes" class="back-link">← Teklifler</RouterLink></template>
        <button type="button" class="btn" :disabled="pdfBusy" @click="preview">Önizleme</button>
        <button type="button" class="btn" :disabled="pdfBusy" @click="downloadPdf">PDF indir</button>
        <template v-if="isCurrent">
          <RouterLink v-if="can('revise')" :to="`/quotes/${quote.id}/revize`" class="btn">Revize et</RouterLink>
          <button v-if="can('submit')" type="button" class="btn btn--primary" :disabled="busy" @click="submit">Onaya gönder</button>
          <button v-if="can('reject')" type="button" class="btn btn--danger" @click="rejectReason = ''; actionError = null; modal = 'reject'">Reddet</button>
          <button v-if="can('approve')" type="button" class="btn btn--primary" :disabled="busy" @click="act('approve', undefined, 'Teklif onaylandı.')">Onayla</button>
          <button v-if="can('create_sale')" type="button" class="btn btn--primary" @click="actionError = null; modal = 'sale'">Satışa dönüştür</button>
        </template>
      </PageHeader>
      <ErrorBanner v-if="!modal" :error="actionError" />
      <div v-if="!isCurrent" class="notice">
        v{{ shown.version_no }} görüntüleniyor (eski versiyon, değiştirilemez).
        <button type="button" class="btn btn--small" @click="showVersion(quote.current_version_no)">Güncel versiyona dön</button>
      </div>
      <div v-if="shown.status === 'pending_approval' && !can('approve') && quote.owner_id === session.user?.id" class="notice">
        İndirim eşiği ({{ formatRate(shown.discount_threshold) }}) aşıldığı için teklif yönetici onayı bekliyor.
      </div>

      <div class="detail-grid">
        <div class="stack">
          <section class="card">
            <div class="card__head">
              <h3>v{{ shown.version_no }}</h3>
              <StatusBadge :label="QUOTE_STATUS[shown.status] ?? shown.status" :tone="QUOTE_TONE[shown.status]" />
            </div>
            <InfoList :items="info" />
            <p v-if="shown.decided_at" class="decision" :class="shown.status === 'rejected' ? 'decision--rejected' : ''">
              {{ shown.status === "rejected" ? "Reddeden" : "Onaylayan" }}: {{ shown.decided_by ? nameOf(shown.decided_by) : "Otomatik onay (eşik altı)" }}
              · {{ formatDateTime(shown.decided_at) }}
              <template v-if="shown.decision_reason"><br />Gerekçe: “{{ shown.decision_reason }}”</template>
            </p>
            <p v-if="shown.notes" class="muted">{{ shown.notes }}</p>
          </section>

          <section class="card">
            <h3>Kalemler</h3>
            <div class="table-wrap">
              <table class="table">
                <thead><tr><th>Ürün</th><th class="num">Miktar</th><th class="num">Birim fiyat</th><th class="num">İndirim</th><th class="num">KDV hariç</th><th class="num">KDV</th><th class="num">Toplam</th></tr></thead>
                <tbody>
                  <tr v-for="l in shown.lines" :key="l.line_no">
                    <td>{{ l.product_name }}<span class="sub">{{ l.sku }} · {{ l.category_name }}</span></td>
                    <td class="num">{{ l.quantity }}</td>
                    <td class="num">{{ formatMoney(l.unit_price) }}</td>
                    <td class="num">{{ formatRate(l.discount_rate) }}</td>
                    <td class="num">{{ formatMoney(l.line_net) }}</td>
                    <td class="num">{{ formatMoney(l.line_vat) }}</td>
                    <td class="num">{{ formatMoney(l.line_total) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <dl class="totals">
              <div><dt>Ara toplam</dt><dd>{{ formatMoney(shown.subtotal) }}</dd></div>
              <div><dt>İndirim</dt><dd>−{{ formatMoney(shown.discount_total) }}</dd></div>
              <div><dt>KDV hariç</dt><dd>{{ formatMoney(shown.net_total) }}</dd></div>
              <div><dt>KDV</dt><dd>{{ formatMoney(shown.vat_total) }}</dd></div>
              <div class="totals__grand"><dt>Genel toplam</dt><dd>{{ formatMoney(shown.grand_total) }}</dd></div>
            </dl>
          </section>
        </div>
        <aside class="stack">
          <section class="card">
            <h3>Versiyonlar</h3>
            <ol class="versions">
              <li v-for="v in versions" :key="v.version_no">
                <button type="button" class="version" :class="{ 'version--active': v.version_no === shown.version_no }" @click="showVersion(v.version_no)">
                  <strong>v{{ v.version_no }}</strong>
                  <StatusBadge :label="QUOTE_STATUS[v.status] ?? v.status" :tone="QUOTE_TONE[v.status]" />
                  <span class="sub">{{ formatDateTime(v.created_at) }} · {{ formatMoney(v.grand_total) }}</span>
                </button>
              </li>
            </ol>
          </section>
        </aside>
      </div>

      <ModalDialog :open="modal === 'reject'" title="Teklifi reddet" @close="modal = ''">
        <label class="field"><span>Gerekçe *</span>
          <textarea v-model="rejectReason" rows="3" maxlength="2000" placeholder="Temsilciye iletilecek; ör. indirim en fazla %12 olabilir"></textarea>
        </label>
        <ErrorBanner :error="actionError" />
        <template #footer>
          <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
          <button type="button" class="btn btn--danger" :disabled="busy || !rejectReason.trim()" @click="act('reject', { reason: rejectReason }, 'Teklif reddedildi; temsilciye bildirildi.')">Reddet</button>
        </template>
      </ModalDialog>

      <ModalDialog :open="modal === 'sale'" title="Satışa dönüştür" @close="modal = ''">
        <p><strong>{{ quote.quote_number }} v{{ shown.version_no }}</strong> satışa dönüştürülecek: {{ formatMoney(shown.grand_total) }}.</p>
        <p class="muted">Fiziksel ürünlerin stoğu düşülür. Stok yetmezse satış oluşmaz ve hiçbir stok değişmez.</p>
        <ErrorBanner :error="actionError" />
        <template #footer>
          <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
          <button type="button" class="btn btn--primary" :disabled="busy" @click="createSale">Satışı oluştur</button>
        </template>
      </ModalDialog>
    </template>
    <p v-else-if="!error" class="loading">Yükleniyor…</p>
  </section>
</template>

<style scoped>
h3 { margin: 0; font-size: 16px; }
.sub { display: block; color: var(--muted); font-size: 12px; }
.decision { margin: 0; padding: 10px 12px; border-radius: 8px; background: var(--accent-soft); font-size: 14px; }
.decision--rejected { background: var(--danger-soft); }
.totals { display: grid; gap: 6px; margin: 0; justify-self: end; min-width: min(320px, 100%); }
.totals div { display: flex; justify-content: space-between; gap: 24px; }
.totals dt { color: var(--muted); }
.totals dd { margin: 0; font-variant-numeric: tabular-nums; }
.totals__grand { border-top: 1px solid var(--line); padding-top: 8px; font-weight: 700; }
.versions { list-style: none; margin: 0; padding: 0; display: grid; gap: 6px; }
.version { width: 100%; text-align: left; display: grid; grid-template-columns: auto 1fr; gap: 4px 8px; align-items: center; padding: 8px 10px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); color: var(--fg); font: inherit; cursor: pointer; }
.version .sub { grid-column: 1 / -1; }
.version--active { border-color: var(--accent); background: var(--accent-soft); }
.notice { margin-bottom: 12px; }
</style>
