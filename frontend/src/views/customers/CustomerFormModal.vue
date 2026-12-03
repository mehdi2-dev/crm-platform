<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";

import { API } from "@/api/client";
import { ApiError } from "@/api/errors";
import type { Customer, DuplicateMatch } from "@/api/resources";
import DuplicateMatches from "@/components/DuplicateMatches.vue";
import ErrorBanner from "@/components/ErrorBanner.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { emptyToNull } from "@/utils/format";

const props = defineProps<{ open: boolean; customer?: Customer | null }>();
const emit = defineEmits<{ close: []; saved: [customer: Customer] }>();

const session = useSessionStore();
const { assignable, load: loadUsers } = useUsers();
const editing = computed(() => Boolean(props.customer));
const form = reactive({
  type: "corporate", first_name: "", last_name: "", national_id: "", company_name: "", tax_office: "",
  tax_number: "", email: "", phone: "", address: "", city: "", owner_id: "",
});
const saving = ref(false);
const error = ref<unknown>(null);
const matches = ref<DuplicateMatch[]>([]);

watch(() => props.open, (open) => {
  if (!open) return;
  const c = props.customer;
  Object.assign(form, {
    type: c?.type ?? "corporate", first_name: c?.first_name ?? "", last_name: c?.last_name ?? "",
    national_id: "", company_name: c?.company_name ?? "", tax_office: c?.tax_office ?? "",
    tax_number: c?.tax_number ?? "", email: c?.email ?? "", phone: c?.phone ?? "",
    address: c?.address ?? "", city: c?.city ?? "", owner_id: "",
  });
  error.value = null;
  matches.value = [];
  if (session.can("customers.assign")) void loadUsers();
}, { immediate: true });

async function submit() {
  saving.value = true;
  error.value = null;
  matches.value = [];
  const body: Record<string, unknown> = emptyToNull({ ...form });
  if (form.type === "corporate") Object.assign(body, { first_name: null, last_name: null, national_id: null });
  else Object.assign(body, { company_name: null, tax_office: null });
  if (editing.value) delete body.owner_id;
  try {
    const customer = editing.value
      ? await session.http.patch<Customer>(`${API}/customers/${props.customer!.id}`, body)
      : await session.http.post<Customer>(`${API}/customers`, body);
    emit("saved", customer);
  } catch (e) {
    if (e instanceof ApiError && Array.isArray(e.body.matches)) matches.value = e.body.matches as DuplicateMatch[];
    error.value = e;
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ModalDialog :open="open" :title="editing ? 'Müşteriyi düzenle' : 'Yeni müşteri'" wide @close="emit('close')">
    <form id="customer-form" class="form-grid" @submit.prevent="submit">
      <label class="field field--full"><span>Müşteri tipi</span>
        <select v-model="form.type" autofocus><option value="corporate">Kurumsal</option><option value="individual">Bireysel</option></select>
      </label>
      <template v-if="form.type === 'corporate'">
        <label class="field field--full"><span>Firma adı *</span><input v-model="form.company_name" maxlength="200" required /></label>
        <label class="field"><span>Vergi dairesi *</span><input v-model="form.tax_office" maxlength="100" required /></label>
        <label class="field"><span>Vergi numarası *</span><input v-model="form.tax_number" maxlength="20" inputmode="numeric" required /></label>
      </template>
      <template v-else>
        <label class="field"><span>Ad *</span><input v-model="form.first_name" maxlength="100" required /></label>
        <label class="field"><span>Soyad *</span><input v-model="form.last_name" maxlength="100" required /></label>
        <label class="field"><span>TC kimlik no</span><input v-model="form.national_id" maxlength="11" inputmode="numeric" /></label>
        <label class="field"><span>Vergi numarası</span><input v-model="form.tax_number" maxlength="20" inputmode="numeric" /></label>
      </template>
      <label class="field"><span>E-posta</span><input v-model="form.email" type="email" maxlength="254" /></label>
      <label class="field"><span>Telefon</span><input v-model="form.phone" type="tel" maxlength="32" /></label>
      <label class="field"><span>Şehir</span><input v-model="form.city" maxlength="80" /></label>
      <label v-if="!editing && session.can('customers.assign')" class="field"><span>Sorumlu</span>
        <select v-model="form.owner_id">
          <option value="">Bana ata</option>
          <option v-for="u in assignable()" :key="u.id" :value="u.id">{{ u.full_name }}</option>
        </select>
      </label>
      <label class="field field--full"><span>Adres</span><textarea v-model="form.address" rows="2" maxlength="1000"></textarea></label>
    </form>
    <div v-if="matches.length" class="notice"><strong>Mükerrer kayıt</strong><DuplicateMatches :matches="matches" /></div>
    <ErrorBanner :error="error" />
    <template #footer>
      <button type="button" class="btn" @click="emit('close')">Vazgeç</button>
      <button type="submit" form="customer-form" class="btn btn--primary" :disabled="saving">Kaydet</button>
    </template>
  </ModalDialog>
</template>
