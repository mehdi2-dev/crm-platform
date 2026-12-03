<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { API } from "@/api/client";
import type { Contact, Customer } from "@/api/resources";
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
import { CUSTOMER_TYPE } from "@/utils/labels";
import CustomerFormModal from "./CustomerFormModal.vue";

const route = useRoute();
const router = useRouter();
const session = useSessionStore();
const toast = useToastStore();
const { load: loadUsers, nameOf, assignable } = useUsers();

const id = computed(() => String(route.params.id));
const customer = ref<Customer | null>(null);
const contacts = ref<Contact[]>([]);
const error = ref<unknown>(null);
const actionError = ref<unknown>(null);
const busy = ref(false);
const modal = ref<"" | "edit" | "assign" | "delete" | "contact" | "contact-delete">("");
const can = (action: string) => customer.value?.allowed_actions?.includes(action) ?? false;

async function load() {
  error.value = null;
  try {
    const [c, list] = await Promise.all([
      session.http.get<Customer>(`${API}/customers/${id.value}`),
      session.http.get<Contact[]>(`${API}/customers/${id.value}/contacts`),
    ]);
    customer.value = c;
    contacts.value = list;
  } catch (e) {
    error.value = e;
  }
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

// --- atama ve silme -----------------------------------------------------------------
const assignTo = ref("");
function openAssign() {
  assignTo.value = customer.value?.owner_id ?? "";
  actionError.value = null;
  void loadUsers();
  modal.value = "assign";
}
const assign = () =>
  run(() => session.http.post(`${API}/customers/${id.value}/assign`, { owner_id: assignTo.value }),
    "Müşteri devredildi.");

async function remove() {
  busy.value = true;
  actionError.value = null;
  try {
    await session.http.delete(`${API}/customers/${id.value}`);
    toast.show("Müşteri silindi.", "success");
    await router.push("/customers");
  } catch (e) {
    actionError.value = e; // ör. 409 resource_in_use: teklifi olan müşteri silinemez
  } finally {
    busy.value = false;
  }
}

// --- iletişim kişileri ------------------------------------------------------------------
const contactForm = reactive({ id: "", full_name: "", title: "", email: "", phone: "", is_primary: false });
function openContact(contact?: Contact) {
  Object.assign(contactForm, contact
    ? { ...contact, title: contact.title ?? "", email: contact.email ?? "", phone: contact.phone ?? "" }
    : { id: "", full_name: "", title: "", email: "", phone: "", is_primary: contacts.value.length === 0 });
  actionError.value = null;
  modal.value = "contact";
}
function saveContact() {
  const { id: contactId, ...fields } = contactForm;
  const body = emptyToNull(fields);
  return run(() => contactId
    ? session.http.patch(`${API}/customers/${id.value}/contacts/${contactId}`, body)
    : session.http.post(`${API}/customers/${id.value}/contacts`, body), "İletişim kişisi kaydedildi.");
}
const contactToDelete = ref<Contact | null>(null);
const deleteContact = () =>
  run(() => session.http.delete(`${API}/customers/${id.value}/contacts/${contactToDelete.value!.id}`),
    "İletişim kişisi silindi.");

const info = computed(() => {
  const c = customer.value;
  if (!c) return [];
  return [
    ...(c.type === "corporate"
      ? [{ label: "Vergi dairesi", value: c.tax_office }, { label: "Vergi numarası", value: c.tax_number }]
      : [{ label: "Ad soyad", value: `${c.first_name ?? ""} ${c.last_name ?? ""}`.trim() }]),
    { label: "E-posta", value: c.email }, { label: "Telefon", value: c.phone },
    { label: "Şehir", value: c.city }, { label: "Adres", value: c.address },
    { label: "Sorumlu", value: nameOf(c.owner_id) }, { label: "Oluşturma", value: formatDateTime(c.created_at) },
  ];
});

onMounted(() => { void loadUsers(); void load(); });
watch(id, load);
</script>

<template>
  <section>
    <ErrorBanner :error="error" />
    <template v-if="customer">
      <PageHeader :title="customer.display_name">
        <template #before><RouterLink to="/customers" class="back-link">← Müşteriler</RouterLink></template>
        <button v-if="can('update')" type="button" class="btn" @click="modal = 'edit'">Düzenle</button>
        <button v-if="can('assign')" type="button" class="btn" @click="openAssign">Devret</button>
        <RouterLink v-if="can('create_quote')" :to="{ path: '/quotes/yeni', query: { customer_id: customer.id } }" class="btn btn--primary">Teklif oluştur</RouterLink>
      </PageHeader>
      <ErrorBanner v-if="!modal" :error="actionError" />

      <div class="detail-grid">
        <div class="stack">
          <section class="card">
            <div class="card__head"><h3>Bilgiler</h3><StatusBadge :label="CUSTOMER_TYPE[customer.type] ?? customer.type" /></div>
            <InfoList :items="info" />
            <p v-if="customer.source_lead_id" class="muted">
              Lead'den dönüştürüldü: <RouterLink :to="`/leads/${customer.source_lead_id}`">kaynak lead</RouterLink>
            </p>
          </section>
          <ActivityPanel :id="customer.id" parent="customers" />
        </div>
        <aside class="stack">
          <TaskPanel :customer-id="customer.id" />
          <section class="card">
            <div class="card__head">
              <h3>İletişim kişileri</h3>
              <button v-if="can('update')" type="button" class="btn btn--small" @click="openContact()">Ekle</button>
            </div>
            <p v-if="contacts.length === 0" class="muted">Kayıtlı kişi yok.</p>
            <ul class="contacts">
              <li v-for="c in contacts" :key="c.id">
                <div>
                  <strong>{{ c.full_name }}</strong>
                  <StatusBadge v-if="c.is_primary" label="Birincil" tone="success" />
                  <span class="sub">{{ c.title }}</span>
                  <span class="sub">{{ c.email }} {{ c.phone }}</span>
                </div>
                <div v-if="can('update')" class="row">
                  <button type="button" class="btn btn--small" @click="openContact(c)">Düzenle</button>
                  <button type="button" class="btn btn--small btn--danger" @click="contactToDelete = c; actionError = null; modal = 'contact-delete'">Sil</button>
                </div>
              </li>
            </ul>
          </section>
          <button v-if="can('delete')" type="button" class="btn btn--danger" @click="actionError = null; modal = 'delete'">Müşteriyi sil</button>
        </aside>
      </div>

      <CustomerFormModal :open="modal === 'edit'" :customer="customer" @close="modal = ''" @saved="() => { modal = ''; toast.show('Müşteri güncellendi.', 'success'); load(); }" />

      <ModalDialog :open="modal === 'assign'" title="Müşteriyi devret" @close="modal = ''">
        <p class="muted">Açık görevler de yeni sahibine geçer.</p>
        <label class="field"><span>Yeni sorumlu</span>
          <select v-model="assignTo" autofocus>
            <option value="" disabled>Seçin</option>
            <option v-for="u in assignable()" :key="u.id" :value="u.id">{{ u.full_name }}</option>
          </select>
        </label>
        <ErrorBanner :error="actionError" />
        <template #footer>
          <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
          <button type="button" class="btn btn--primary" :disabled="busy || !assignTo || assignTo === customer.owner_id" @click="assign">Devret</button>
        </template>
      </ModalDialog>

      <ModalDialog :open="modal === 'contact'" :title="contactForm.id ? 'İletişim kişisini düzenle' : 'İletişim kişisi ekle'" @close="modal = ''">
        <form id="contact-form" class="form-grid" @submit.prevent="saveContact">
          <label class="field field--full"><span>Ad soyad *</span><input v-model="contactForm.full_name" minlength="2" maxlength="150" required autofocus /></label>
          <label class="field"><span>Ünvan</span><input v-model="contactForm.title" maxlength="100" /></label>
          <label class="field"><span>Telefon</span><input v-model="contactForm.phone" type="tel" maxlength="32" /></label>
          <label class="field field--full"><span>E-posta</span><input v-model="contactForm.email" type="email" maxlength="254" /></label>
          <label class="checkbox field--full"><input v-model="contactForm.is_primary" type="checkbox" /> Birincil iletişim kişisi</label>
        </form>
        <ErrorBanner :error="actionError" />
        <template #footer>
          <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
          <button type="submit" form="contact-form" class="btn btn--primary" :disabled="busy">Kaydet</button>
        </template>
      </ModalDialog>

      <ModalDialog :open="modal === 'contact-delete'" title="İletişim kişisini sil" @close="modal = ''">
        <p><strong>{{ contactToDelete?.full_name }}</strong> silinecek.</p>
        <ErrorBanner :error="actionError" />
        <template #footer>
          <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
          <button type="button" class="btn btn--danger" :disabled="busy" @click="deleteContact">Sil</button>
        </template>
      </ModalDialog>

      <ModalDialog :open="modal === 'delete'" title="Müşteriyi sil" @close="modal = ''">
        <p><strong>{{ customer.display_name }}</strong> silinecek. Teklifi olan müşteri silinemez.</p>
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
.contacts { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; }
.contacts li { display: grid; gap: 8px; padding-top: 12px; border-top: 1px solid var(--line); }
.contacts li:first-child { border-top: 0; padding-top: 0; }
.contacts strong { margin-right: 6px; }
.sub { display: block; color: var(--muted); font-size: 13px; }
</style>
