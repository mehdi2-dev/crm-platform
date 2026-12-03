<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";

import { API } from "@/api/client";
import { downloadFile } from "@/api/download";
import { userMessage } from "@/api/errors";
import type { Page, UserSummary } from "@/api/resources";
import EmptyState from "@/components/EmptyState.vue";
import ErrorBanner from "@/components/ErrorBanner.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import PageHeader from "@/components/PageHeader.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { useToastStore } from "@/stores/toast";
import { formatDate, formatDateTime } from "@/utils/format";

/** Rapor talepleri (ADR-0014, Asynchronous Request-Reply): talep 202 ile kuyruğa girer,
 *  sayfa bekleyen talepleri `Retry-After` aralığıyla yoklar; ayrıca bildirim de gelir. */
interface ReportRequest {
  id: string;
  report_type: "sales" | "rep_performance";
  filters: Record<string, unknown>;
  status: "queued" | "completed" | "failed";
  requested_by: string;
  requested_at: string;
  finished_at: string | null;
  row_count: number | null;
  file_name: string | null;
  error_message: string | null;
  download_url: string | null;
}

const TYPE_LABEL = { sales: "Satış raporu", rep_performance: "Temsilci performansı" } as const;
const STATUS = {
  queued: ["Hazırlanıyor", "warning"], completed: ["Hazır", "success"], failed: ["Başarısız", "danger"],
} as const;

const session = useSessionStore();
const toast = useToastStore();
const { load: loadUsers, nameOf, users } = useUsers();
const page = ref(1);
const data = ref<Page<ReportRequest> | null>(null);
const error = ref<unknown>(null);
const modal = ref(false);
const formError = ref<unknown>(null);
const saving = ref(false);
let poll: ReturnType<typeof setTimeout> | undefined;

const today = new Date();
const iso = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
const form = reactive({
  report_type: "sales" as "sales" | "rep_performance",
  date_from: iso(new Date(today.getFullYear(), today.getMonth(), 1)),
  date_to: iso(today),
  status: "completed",
  owner_ids: [] as string[],
});
// Temsilci yalnızca kendi verisini görür (kapsam sunucuda da zorlanır); müdür ekibini, admin herkesi.
const owners = computed<UserSummary[]>(() => {
  const me = session.user;
  if (!me || me.role === "sales_rep") return [];
  return (users.value ?? []).filter((u) => u.role !== "admin" && (me.role === "admin" || u.team_id === me.team_id));
});

async function load() {
  error.value = null;
  clearTimeout(poll);
  try {
    data.value = await session.http.get<Page<ReportRequest>>(`${API}/reports`, { page: page.value, page_size: 20 });
    if (data.value.items.some((r) => r.status === "queued")) poll = setTimeout(load, 5000);
  } catch (e) {
    error.value = e;
  }
}

async function submit() {
  saving.value = true;
  formError.value = null;
  const filters: Record<string, unknown> = { date_from: form.date_from, date_to: form.date_to };
  if (form.report_type === "sales") filters.status = form.status;
  if (form.owner_ids.length) filters.owner_ids = form.owner_ids;
  try {
    // Çift tıklamada ikinci talep açılmasın diye her form gönderimine bir anahtar verilir.
    await session.http.post(`${API}/reports`, { report_type: form.report_type, filters }, {
      headers: { "Idempotency-Key": crypto.randomUUID() },
    });
    modal.value = false;
    toast.show("Rapor talebi alındı; hazır olunca bildirim gelecek.", "success");
    page.value = 1;
    await load();
  } catch (e) {
    formError.value = e;
  } finally {
    saving.value = false;
  }
}

async function download(r: ReportRequest) {
  try {
    await downloadFile(session.http, r.download_url!, r.file_name ?? "rapor.xlsx");
  } catch (e) {
    toast.show(userMessage(e), "error", 8000);
  }
}

function describe(r: ReportRequest): string {
  const f = r.filters as { date_from?: string; date_to?: string; status?: string };
  return `${formatDate(f.date_from)} – ${formatDate(f.date_to)}${f.status && f.status !== "completed" ? ` · ${f.status === "all" ? "iptaller dahil" : "yalnızca iptaller"}` : ""}`;
}

onMounted(() => { void loadUsers(); void load(); });
onBeforeUnmount(() => clearTimeout(poll));
</script>

<template>
  <section>
    <PageHeader title="Raporlar" subtitle="Excel raporları arka planda hazırlanır; hazır olunca bildirim gelir">
      <button type="button" class="btn btn--primary" @click="formError = null; modal = true">Yeni rapor</button>
    </PageHeader>
    <ErrorBanner :error="error" />
    <EmptyState v-if="data && data.items.length === 0" title="Henüz rapor talebi yok" />
    <div v-else-if="data" class="table-wrap">
      <table class="table">
        <thead><tr><th>Rapor</th><th>Dönem</th><th>Durum</th><th>Talep eden</th><th>Talep zamanı</th><th></th></tr></thead>
        <tbody>
          <tr v-for="r in data.items" :key="r.id">
            <td>{{ TYPE_LABEL[r.report_type] }}<span v-if="r.row_count !== null" class="sub">{{ r.row_count }} satır</span></td>
            <td>{{ describe(r) }}</td>
            <td>
              <StatusBadge :label="STATUS[r.status][0]" :tone="STATUS[r.status][1]" />
              <span v-if="r.error_message" class="sub">{{ r.error_message }}</span>
            </td>
            <td>{{ nameOf(r.requested_by) }}</td>
            <td>{{ formatDateTime(r.requested_at) }}</td>
            <td><button v-if="r.download_url" type="button" class="btn btn--small" @click="download(r)">Excel indir</button></td>
          </tr>
        </tbody>
      </table>
    </div>
    <PaginationBar v-if="data && data.total > data.page_size" :page="data.page" :page-size="data.page_size" :total="data.total" @change="(p) => { page = p; load(); }" />

    <ModalDialog :open="modal" title="Yeni rapor" @close="modal = false">
      <form id="report-form" class="form-grid" @submit.prevent="submit">
        <label class="field field--full"><span>Rapor türü</span>
          <select v-model="form.report_type">
            <option value="sales">Satış raporu (satış ve kalem listesi)</option>
            <option value="rep_performance">Temsilci performansı (ciro, indirim, dönüşüm)</option>
          </select>
        </label>
        <label class="field"><span>Başlangıç *</span><input v-model="form.date_from" type="date" required :max="form.date_to" /></label>
        <label class="field"><span>Bitiş *</span><input v-model="form.date_to" type="date" required :min="form.date_from" /></label>
        <label v-if="form.report_type === 'sales'" class="field field--full"><span>Satış durumu</span>
          <select v-model="form.status">
            <option value="completed">Tamamlanan satışlar</option>
            <option value="all">İptaller dahil tümü</option>
            <option value="cancelled">Yalnızca iptaller</option>
          </select>
        </label>
        <label v-if="owners.length" class="field field--full"><span>Temsilciler <small>(boşsa yetki kapsamınızdaki herkes)</small></span>
          <select v-model="form.owner_ids" multiple size="5">
            <option v-for="u in owners" :key="u.id" :value="u.id">{{ u.full_name }}</option>
          </select>
        </label>
      </form>
      <p class="muted">Tarih aralığı en fazla 366 gün olabilir. Temsilci yalnızca kendi verisinin raporunu alabilir.</p>
      <ErrorBanner :error="formError" />
      <template #footer>
        <button type="button" class="btn" @click="modal = false">Vazgeç</button>
        <button type="submit" form="report-form" class="btn btn--primary" :disabled="saving">Raporu iste</button>
      </template>
    </ModalDialog>
  </section>
</template>
