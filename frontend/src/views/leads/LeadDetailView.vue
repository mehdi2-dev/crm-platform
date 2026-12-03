<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { API } from "@/api/client";
import type { Customer, Lead, LeadHistory, Page } from "@/api/resources";
import ActivityPanel from "@/components/ActivityPanel.vue";
import ErrorBanner from "@/components/ErrorBanner.vue";
import InfoList from "@/components/InfoList.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import PageHeader from "@/components/PageHeader.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import TaskPanel from "@/components/TaskPanel.vue";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { useToastStore } from "@/stores/toast";
import { emptyToNull, formatDateTime } from "@/utils/format";
import { LEAD_SOURCE, LEAD_STATUS, STATUS_TONE } from "@/utils/labels";
import LeadFormModal from "./LeadFormModal.vue";

const route = useRoute();
const router = useRouter();
const session = useSessionStore();
const toast = useToastStore();
const { load: loadUsers, nameOf, assignable } = useUsers();

const id = computed(() => String(route.params.id));
const lead = ref<Lead | null>(null);
const history = ref<LeadHistory[]>([]);
const error = ref<unknown>(null);
const actionError = ref<unknown>(null);
const busy = ref(false);
const modal = ref<"" | "edit" | "unqualify" | "assign" | "convert" | "delete">("");
const can = (action: string) => lead.value?.allowed_actions?.includes(action) ?? false;

async function load() {
  error.value = null;
  try {
    const [l, h] = await Promise.all([
      session.http.get<Lead>(`${API}/leads/${id.value}`),
      session.http.get<LeadHistory[]>(`${API}/leads/${id.value}/history`),
    ]);
    lead.value = l;
    history.value = [...h].reverse();
  } catch (e) {
    error.value = e;
  }
}

async function run(action: () => Promise<Lead | void>, message: string) {
  busy.value = true;
  actionError.value = null;
  try {
    const result = await action();
    if (result) lead.value = result;
    modal.value = "";
    toast.show(message, "success");
    await load();
  } catch (e) {
    actionError.value = e;
  } finally {
    busy.value = false;
  }
}

const setStatus = (status: string, reason?: string) =>
  run(() => session.http.post<Lead>(`${API}/leads/${id.value}/status`, { status, reason: reason || null }),
    `Durum güncellendi: ${LEAD_STATUS[status]}`);

// --- niteliksiz ---------------------------------------------------------------------
const unqualifyReason = ref("");

// --- atama --------------------------------------------------------------------------
const assignTo = ref("");
function openAssign() {
  actionError.value = null;
  assignTo.value = lead.value?.owner_id ?? "";
  void loadUsers();
  modal.value = "assign";
}
const assign = () =>
  run(() => session.http.post<Lead>(`${API}/leads/${id.value}/assign`, { owner_id: assignTo.value }),
    "Lead devredildi; açık görevler de yeni sahibine geçti.");

// --- dönüştürme ---------------------------------------------------------------------
const convertMode = ref<"new" | "existing">("new");
const customerForm = reactive({
  type: "corporate", company_name: "", first_name: "", last_name: "", tax_office: "",
  tax_number: "", email: "", phone: "", city: "", address: "",
});
const customerQuery = ref("");
const customerOptions = ref<Customer[]>([]);
const existingCustomer = ref("");

function openConvert() {
  const l = lead.value!;
  const [first, ...rest] = l.contact_name.split(" ");
  Object.assign(customerForm, {
    type: l.company_name ? "corporate" : "individual", company_name: l.company_name ?? "",
    first_name: first ?? "", last_name: rest.join(" "), tax_office: "", tax_number: l.tax_number ?? "",
    email: l.email ?? "", phone: l.phone ?? "", city: "", address: "",
  });
  convertMode.value = "new";
  existingCustomer.value = "";
  actionError.value = null;
  modal.value = "convert";
}

async function searchCustomers() {
  const q = customerQuery.value.trim();
  if (q.length < 2) return;
  const page = await session.http.get<Page<Customer>>(`${API}/customers`, { q, page_size: 10 });
  customerOptions.value = page.items;
}

async function convert() {
  busy.value = true;
  actionError.value = null;
  try {
    const body = convertMode.value === "existing"
      ? { existing_customer_id: existingCustomer.value }
      : { customer: emptyToNull({ ...customerForm }) };
    const result = await session.http.post<{ customer_id: string }>(`${API}/leads/${id.value}/convert`, body);
    toast.show("Lead müşteriye dönüştürüldü.", "success");
    await router.push(`/customers/${result.customer_id}`);
  } catch (e) {
    actionError.value = e;
  } finally {
    busy.value = false;
  }
}

async function remove() {
  busy.value = true;
  try {
    await session.http.delete(`${API}/leads/${id.value}`);
    toast.show("Lead silindi.", "success");
    await router.push("/leads");
  } catch (e) {
    actionError.value = e;
  } finally {
    busy.value = false;
  }
}

const info = computed(() => {
  const l = lead.value;
  if (!l) return [];
  return [
    { label: "Firma", value: l.company_name }, { label: "E-posta", value: l.email },
    { label: "Telefon", value: l.phone }, { label: "Vergi numarası", value: l.tax_number },
    { label: "Kaynak", value: LEAD_SOURCE[l.source] ?? l.source }, { label: "Sorumlu", value: nameOf(l.owner_id) },
    { label: "Oluşturma", value: formatDateTime(l.created_at) }, { label: "Son güncelleme", value: formatDateTime(l.updated_at) },
    ...(l.unqualified_reason ? [{ label: "Niteliksiz gerekçesi", value: l.unqualified_reason }] : []),
    ...(l.duplicate_override_reason ? [{ label: "Mükerrer gerekçesi", value: l.duplicate_override_reason }] : []),
  ];
});

function historyText(h: LeadHistory): string {
  if (h.kind === "status") {
    return `${LEAD_STATUS[h.from_value ?? ""] ?? "—"} → ${LEAD_STATUS[h.to_value ?? ""] ?? h.to_value}`;
  }
  return `${nameOf(h.from_value)} → ${nameOf(h.to_value)}`;
}

onMounted(() => { void loadUsers(); void load(); });
watch(id, load);
</script>

<template>
  <section>
    <ErrorBanner :error="error" />
    <template v-if="lead">
      <PageHeader :title="lead.contact_name" :subtitle="lead.company_name ?? undefined">
        <template #before><RouterLink to="/leads" class="back-link">← Lead'ler</RouterLink></template>
        <button v-if="can('update')" type="button" class="btn" @click="modal = 'edit'">Düzenle</button>
        <button v-if="can('mark_contacted')" type="button" class="btn" :disabled="busy" @click="setStatus('contacted')">İletişime geçildi</button>
        <button v-if="can('mark_qualified')" type="button" class="btn" :disabled="busy" @click="setStatus('qualified')">Nitelikli</button>
        <button v-if="can('reopen')" type="button" class="btn" :disabled="busy" @click="setStatus('contacted')">Yeniden aç</button>
        <button v-if="can('assign')" type="button" class="btn" @click="openAssign">Devret</button>
        <button v-if="can('mark_unqualified')" type="button" class="btn btn--danger" @click="unqualifyReason = ''; modal = 'unqualify'">Niteliksiz</button>
        <button v-if="can('convert')" type="button" class="btn btn--primary" @click="openConvert">Müşteriye dönüştür</button>
      </PageHeader>
      <ErrorBanner v-if="!modal" :error="actionError" />

      <div class="detail-grid">
        <div class="stack">
          <section class="card">
            <div class="card__head">
              <h3>Bilgiler</h3>
              <StatusBadge :label="LEAD_STATUS[lead.status] ?? lead.status" :tone="STATUS_TONE[lead.status]" />
            </div>
            <InfoList :items="info" />
            <p v-if="lead.converted_customer_id" class="muted">
              Bu lead müşteriye dönüştü: <RouterLink :to="`/customers/${lead.converted_customer_id}`">müşteri kartını aç</RouterLink>
            </p>
          </section>
          <ActivityPanel :id="lead.id" parent="leads" :readonly="lead.status === 'converted'" />
        </div>
        <aside class="stack">
          <TaskPanel :lead-id="lead.id" :readonly="lead.status === 'converted'" />
          <section class="card">
            <h3>Geçmiş</h3>
            <p v-if="history.length === 0" class="muted">Kayıt yok.</p>
            <ol class="history">
              <li v-for="(h, i) in history" :key="i">
                <strong>{{ h.kind === "status" ? "Durum" : "Atama" }}</strong>: {{ historyText(h) }}
                <span class="sub">{{ formatDateTime(h.at) }} · {{ nameOf(h.by) }}</span>
                <span v-if="h.reason" class="sub">“{{ h.reason }}”</span>
              </li>
            </ol>
          </section>
          <button v-if="can('delete')" type="button" class="btn btn--danger" @click="actionError = null; modal = 'delete'">Lead'i sil</button>
        </aside>
      </div>

      <LeadFormModal :open="modal === 'edit'" :lead="lead" @close="modal = ''" @saved="(l) => { modal = ''; toast.show('Lead güncellendi.', 'success'); load(); }" />

      <ModalDialog :open="modal === 'unqualify'" title="Niteliksiz olarak işaretle" @close="modal = ''">
        <label class="field"><span>Gerekçe *</span>
          <textarea v-model="unqualifyReason" autofocus rows="3" maxlength="1000" placeholder="Ör. bütçesi yok, başka tedarikçiyle çalışıyor"></textarea>
        </label>
        <ErrorBanner :error="actionError" />
        <template #footer>
          <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
          <button type="button" class="btn btn--danger" :disabled="busy || !unqualifyReason.trim()" @click="setStatus('unqualified', unqualifyReason)">Niteliksiz yap</button>
        </template>
      </ModalDialog>

      <ModalDialog :open="modal === 'assign'" title="Lead'i devret" @close="modal = ''">
        <p class="muted">Açık görevler de yeni sahibine geçer; ilk arama görevinin son tarihi yeniden hesaplanır.</p>
        <label class="field"><span>Yeni sorumlu</span>
          <select v-model="assignTo" autofocus>
            <option value="" disabled>Seçin</option>
            <option v-for="u in assignable()" :key="u.id" :value="u.id">{{ u.full_name }}</option>
          </select>
        </label>
        <ErrorBanner :error="actionError" />
        <template #footer>
          <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
          <button type="button" class="btn btn--primary" :disabled="busy || !assignTo || assignTo === lead.owner_id" @click="assign">Devret</button>
        </template>
      </ModalDialog>

      <ModalDialog :open="modal === 'convert'" title="Müşteriye dönüştür" wide @close="modal = ''">
        <div class="row">
          <label class="checkbox"><input v-model="convertMode" type="radio" value="new" /> Yeni müşteri oluştur</label>
          <label class="checkbox"><input v-model="convertMode" type="radio" value="existing" /> Mevcut müşteriye bağla</label>
        </div>
        <form v-if="convertMode === 'new'" id="convert-form" class="form-grid" @submit.prevent="convert">
          <label class="field"><span>Müşteri tipi</span>
            <select v-model="customerForm.type"><option value="corporate">Kurumsal</option><option value="individual">Bireysel</option></select>
          </label>
          <template v-if="customerForm.type === 'corporate'">
            <label class="field"><span>Firma adı *</span><input v-model="customerForm.company_name" required /></label>
            <label class="field"><span>Vergi dairesi *</span><input v-model="customerForm.tax_office" required /></label>
            <label class="field"><span>Vergi numarası *</span><input v-model="customerForm.tax_number" required inputmode="numeric" /></label>
          </template>
          <template v-else>
            <label class="field"><span>Ad *</span><input v-model="customerForm.first_name" required /></label>
            <label class="field"><span>Soyad *</span><input v-model="customerForm.last_name" required /></label>
          </template>
          <label class="field"><span>E-posta</span><input v-model="customerForm.email" type="email" /></label>
          <label class="field"><span>Telefon</span><input v-model="customerForm.phone" type="tel" /></label>
          <label class="field"><span>Şehir</span><input v-model="customerForm.city" /></label>
          <label class="field field--full"><span>Adres</span><input v-model="customerForm.address" /></label>
        </form>
        <div v-else class="stack">
          <label class="field"><span>Müşteri ara</span>
            <input v-model="customerQuery" type="search" placeholder="En az 2 harf" @input="searchCustomers" />
          </label>
          <label class="field"><span>Müşteri</span>
            <select v-model="existingCustomer">
              <option value="" disabled>Seçin</option>
              <option v-for="c in customerOptions" :key="c.id" :value="c.id">{{ c.display_name }}</option>
            </select>
          </label>
        </div>
        <p class="muted">Görüşmeler, notlar ve açık görevler müşteriye de bağlanır.</p>
        <ErrorBanner :error="actionError" />
        <template #footer>
          <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
          <button v-if="convertMode === 'new'" type="submit" form="convert-form" class="btn btn--primary" :disabled="busy">Dönüştür</button>
          <button v-else type="button" class="btn btn--primary" :disabled="busy || !existingCustomer" @click="convert">Bağla ve dönüştür</button>
        </template>
      </ModalDialog>

      <ModalDialog :open="modal === 'delete'" title="Lead'i sil" @close="modal = ''">
        <p><strong>{{ lead.contact_name }}</strong> silinecek. Kayıt arşivlenir ve listelerde görünmez.</p>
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
.history { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; font-size: 14px; }
.sub { display: block; color: var(--muted); font-size: 12px; }
h3 { margin: 0; font-size: 16px; }
</style>
