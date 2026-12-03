<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";

import { API } from "@/api/client";
import { ApiError } from "@/api/errors";
import type { DuplicateMatch, Lead } from "@/api/resources";
import DuplicateMatches from "@/components/DuplicateMatches.vue";
import ErrorBanner from "@/components/ErrorBanner.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import { useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { emptyToNull } from "@/utils/format";
import { LEAD_SOURCE } from "@/utils/labels";

/** Lead oluşturma ve düzenleme. Mükerrer kontrolü (is-kurallari §3): e-posta veya vergi no
 *  eşleşmesi engeller; yalnızca telefon eşleşmesinde yetkili kullanıcı gerekçeyle devam eder. */
const props = defineProps<{ open: boolean; lead?: Lead | null }>();
const emit = defineEmits<{ close: []; saved: [lead: Lead] }>();

const session = useSessionStore();
const { assignable, load: loadUsers } = useUsers();
const editing = computed(() => Boolean(props.lead));

const form = reactive({
  contact_name: "", company_name: "", email: "", phone: "", tax_number: "",
  source: "website", owner_id: "", duplicate_override_reason: "",
});
const saving = ref(false);
const error = ref<unknown>(null);
const matches = ref<DuplicateMatch[]>([]);
const needsReason = ref(false);
const canOverride = ref(false);

watch(
  () => props.open,
  (open) => {
    if (!open) return;
    const l = props.lead;
    Object.assign(form, {
      contact_name: l?.contact_name ?? "", company_name: l?.company_name ?? "", email: l?.email ?? "",
      phone: l?.phone ?? "", tax_number: l?.tax_number ?? "", source: l?.source ?? "website",
      owner_id: "", duplicate_override_reason: "",
    });
    error.value = null;
    matches.value = [];
    needsReason.value = false;
    if (session.can("leads.assign")) void loadUsers();
  },
  { immediate: true },
);

async function submit() {
  saving.value = true;
  error.value = null;
  const body = emptyToNull({ ...form });
  if (editing.value) delete (body as Record<string, unknown>).owner_id;
  try {
    const lead = editing.value
      ? await session.http.patch<Lead>(`${API}/leads/${props.lead!.id}`, body)
      : await session.http.post<Lead>(`${API}/leads`, body);
    emit("saved", lead);
  } catch (e) {
    if (e instanceof ApiError && (e.code === "possible_duplicate" || e.code === "duplicate_lead")) {
      matches.value = (e.body.matches as DuplicateMatch[]) ?? [];
      needsReason.value = e.code === "possible_duplicate";
      canOverride.value = Boolean(e.body.can_override);
    }
    error.value = e;
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ModalDialog :open="open" :title="editing ? 'Lead\'i düzenle' : 'Yeni lead'" wide @close="emit('close')">
    <form id="lead-form" class="form-grid" @submit.prevent="submit">
      <label class="field"><span>İletişim kişisi *</span>
        <input v-model="form.contact_name" minlength="2" maxlength="150" required autofocus />
      </label>
      <label class="field"><span>Firma</span><input v-model="form.company_name" maxlength="200" /></label>
      <label class="field"><span>E-posta</span><input v-model="form.email" type="email" maxlength="254" /></label>
      <label class="field"><span>Telefon</span><input v-model="form.phone" type="tel" maxlength="32" placeholder="+90 5xx xxx xx xx" /></label>
      <label class="field"><span>Vergi numarası</span><input v-model="form.tax_number" maxlength="20" inputmode="numeric" /></label>
      <label class="field"><span>Kaynak *</span>
        <select v-model="form.source">
          <option v-for="(label, key) in LEAD_SOURCE" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label v-if="!editing && session.can('leads.assign')" class="field field--full">
        <span>Sorumlu <small>(boş bırakılırsa size atanır)</small></span>
        <select v-model="form.owner_id">
          <option value="">Bana ata</option>
          <option v-for="u in assignable()" :key="u.id" :value="u.id">{{ u.full_name }}</option>
        </select>
      </label>
    </form>
    <div v-if="matches.length" class="notice">
      <strong>{{ needsReason ? "Aynı telefonla kayıt var" : "Mükerrer kayıt" }}</strong>
      <DuplicateMatches :matches="matches" />
      <template v-if="needsReason && canOverride">
        <label class="field"><span>Devam etmek için gerekçe</span>
          <input v-model="form.duplicate_override_reason" maxlength="1000" placeholder="Ör. aynı şirketin farklı şubesi" />
        </label>
      </template>
      <span v-else-if="needsReason">Devam etmek için yöneticinizden destek isteyin.</span>
    </div>
    <ErrorBanner v-else :error="error" />
    <template #footer>
      <button type="button" class="btn" @click="emit('close')">Vazgeç</button>
      <button type="submit" form="lead-form" class="btn btn--primary" :disabled="saving">
        {{ needsReason && canOverride ? "Gerekçeyle kaydet" : "Kaydet" }}
      </button>
    </template>
  </ModalDialog>
</template>
