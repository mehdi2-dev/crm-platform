<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";

import { API } from "@/api/client";
import type { Page, UserSummary } from "@/api/resources";
import ErrorBanner from "@/components/ErrorBanner.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import PageHeader from "@/components/PageHeader.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { resetUsersCache } from "@/composables/useUsers";
import { ROLE_LABELS, useSessionStore } from "@/stores/session";
import { useToastStore } from "@/stores/toast";
import { formatDateTime } from "@/utils/format";

interface User extends UserSummary { last_login_at: string | null; created_at: string }
interface Team { id: string; name: string; manager_id: string | null; created_at: string }

const session = useSessionStore();
const toast = useToastStore();
const manageUsers = computed(() => session.can("users.manage"));
const manageTeams = computed(() => session.can("teams.manage"));
const tab = ref<"users" | "teams">("users");
const filters = reactive({ q: "", role: "", team_id: "", is_active: "true" });
const page = ref(1);
const users = ref<Page<User> | null>(null);
const teams = ref<Team[]>([]);
const allUsers = ref<User[]>([]);
const error = ref<unknown>(null);
const actionError = ref<unknown>(null);
const busy = ref(false);
const modal = ref<"" | "user" | "team" | "team-delete">("");
let timer: ReturnType<typeof setTimeout> | undefined;

const teamName = (id: string | null) => (id ? teams.value.find((t) => t.id === id)?.name ?? "—" : "Ekipsiz");
const userName = (id: string | null) => (id ? allUsers.value.find((u) => u.id === id)?.full_name ?? "—" : "Atanmamış");

async function loadUsers() {
  error.value = null;
  try {
    users.value = await session.http.get<Page<User>>(`${API}/users`, {
      page: page.value, page_size: 20, role: filters.role || undefined, team_id: filters.team_id || undefined,
      is_active: filters.is_active || undefined, q: filters.q.trim().length >= 2 ? filters.q.trim() : undefined,
    });
  } catch (e) {
    error.value = e;
  }
}

async function loadTeams() {
  const [t, u] = await Promise.all([
    session.http.get<Page<Team>>(`${API}/teams`, { page_size: 100 }),
    session.http.get<Page<User>>(`${API}/users`, { page_size: 100 }),
  ]);
  teams.value = t.items;
  allUsers.value = u.items;
}

function debounced() {
  clearTimeout(timer);
  timer = setTimeout(() => { page.value = 1; void loadUsers(); }, 300);
}

async function run(action: () => Promise<unknown>, message: string) {
  busy.value = true;
  actionError.value = null;
  try {
    await action();
    modal.value = "";
    toast.show(message, "success");
    resetUsersCache(); // diğer ekranlardaki ad önbelleği güncellensin
    await Promise.all([loadUsers(), loadTeams()]);
  } catch (e) {
    actionError.value = e;
    if (!modal.value) toast.show("İşlem yapılamadı.", "error");
  } finally {
    busy.value = false;
  }
}

// --- kullanıcı formu ------------------------------------------------------------------
const userForm = reactive({ id: "", full_name: "", email: "", password: "", role: "sales_rep", team_id: "" });
function openUser(u?: User) {
  Object.assign(userForm, u
    ? { id: u.id, full_name: u.full_name, email: u.email, password: "", role: u.role, team_id: u.team_id ?? "" }
    : { id: "", full_name: "", email: "", password: "", role: "sales_rep", team_id: "" });
  actionError.value = null;
  modal.value = "user";
}
function saveUser() {
  const team_id = userForm.team_id || null;
  return run(() => userForm.id
    ? session.http.patch(`${API}/users/${userForm.id}`, { full_name: userForm.full_name, role: userForm.role, team_id })
    : session.http.post(`${API}/users`, { full_name: userForm.full_name, email: userForm.email, password: userForm.password, role: userForm.role, team_id }),
  userForm.id ? "Kullanıcı güncellendi. Ekip değiştiyse açık kayıtları da yeni ekibe taşındı." : "Kullanıcı oluşturuldu.");
}
const toggleActive = (u: User) => run(
  () => session.http.post(`${API}/users/${u.id}/${u.is_active ? "deactivate" : "activate"}`),
  u.is_active ? `${u.full_name} pasife alındı; oturumları hemen geçersiz oldu.` : `${u.full_name} aktifleştirildi.`,
);

// --- ekip formu -----------------------------------------------------------------------
const teamForm = reactive({ id: "", name: "", manager_id: "" });
const managers = computed(() => allUsers.value.filter((u) => u.role === "manager" && u.is_active));
function openTeam(t?: Team) {
  Object.assign(teamForm, t ? { id: t.id, name: t.name, manager_id: t.manager_id ?? "" } : { id: "", name: "", manager_id: "" });
  actionError.value = null;
  modal.value = "team";
}
function saveTeam() {
  const body = { name: teamForm.name, manager_id: teamForm.manager_id || null };
  return run(() => teamForm.id ? session.http.patch(`${API}/teams/${teamForm.id}`, body) : session.http.post(`${API}/teams`, body),
    teamForm.id ? "Ekip güncellendi." : "Ekip oluşturuldu.");
}
const teamToDelete = ref<Team | null>(null);
const deleteTeam = () => run(() => session.http.delete(`${API}/teams/${teamToDelete.value!.id}`), "Ekip silindi.");

onMounted(async () => {
  try { await loadTeams(); } catch (e) { error.value = e; }
  await loadUsers();
});
</script>

<template>
  <section>
    <PageHeader title="Kullanıcılar ve ekipler" :subtitle="manageUsers ? undefined : 'Ekibinizdeki kullanıcılar (salt okunur)'">
      <button v-if="tab === 'users' && manageUsers" type="button" class="btn btn--primary" @click="openUser()">Yeni kullanıcı</button>
      <button v-if="tab === 'teams' && manageTeams" type="button" class="btn btn--primary" @click="openTeam()">Yeni ekip</button>
    </PageHeader>
    <div class="tabs" role="tablist">
      <button type="button" role="tab" :aria-selected="tab === 'users'" :class="{ active: tab === 'users' }" @click="tab = 'users'">Kullanıcılar</button>
      <button type="button" role="tab" :aria-selected="tab === 'teams'" :class="{ active: tab === 'teams' }" @click="tab = 'teams'">Ekipler</button>
    </div>
    <ErrorBanner :error="error" />
    <ErrorBanner v-if="!modal" :error="actionError" />

    <template v-if="tab === 'users'">
      <div class="toolbar">
        <label class="field field--search"><span>Ara</span><input v-model="filters.q" type="search" placeholder="Ad veya e-posta" @input="debounced" /></label>
        <label class="field"><span>Rol</span>
          <select v-model="filters.role" @change="page = 1; loadUsers()"><option value="">Tümü</option><option v-for="(l, k) in ROLE_LABELS" :key="k" :value="k">{{ l }}</option></select>
        </label>
        <label class="field"><span>Ekip</span>
          <select v-model="filters.team_id" @change="page = 1; loadUsers()"><option value="">Tümü</option><option v-for="t in teams" :key="t.id" :value="t.id">{{ t.name }}</option></select>
        </label>
        <label class="field"><span>Durum</span>
          <select v-model="filters.is_active" @change="page = 1; loadUsers()"><option value="true">Aktif</option><option value="false">Pasif</option><option value="">Tümü</option></select>
        </label>
      </div>
      <div v-if="users" class="table-wrap">
        <table class="table">
          <thead><tr><th>Kullanıcı</th><th>Rol</th><th>Ekip</th><th>Durum</th><th>Son giriş</th><th v-if="manageUsers"></th></tr></thead>
          <tbody>
            <tr v-for="u in users.items" :key="u.id">
              <td>{{ u.full_name }}<span class="sub">{{ u.email }}</span></td>
              <td>{{ ROLE_LABELS[u.role as keyof typeof ROLE_LABELS] ?? u.role }}</td>
              <td>{{ teamName(u.team_id) }}</td>
              <td><StatusBadge :label="u.is_active ? 'Aktif' : 'Pasif'" :tone="u.is_active ? 'success' : 'neutral'" /></td>
              <td>{{ formatDateTime(u.last_login_at) }}</td>
              <td v-if="manageUsers">
                <div v-if="u.id !== session.user?.id" class="row">
                  <button type="button" class="btn btn--small" @click="openUser(u)">Düzenle</button>
                  <button type="button" class="btn btn--small" :class="{ 'btn--danger': u.is_active }" :disabled="busy" @click="toggleActive(u)">{{ u.is_active ? "Pasife al" : "Aktifleştir" }}</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <PaginationBar v-if="users && users.total > users.page_size" :page="users.page" :page-size="users.page_size" :total="users.total" @change="(p) => { page = p; loadUsers(); }" />
    </template>

    <div v-else class="table-wrap">
      <table class="table">
        <thead><tr><th>Ekip</th><th>Yönetici</th><th class="num">Üye</th><th v-if="manageTeams"></th></tr></thead>
        <tbody>
          <tr v-for="t in teams" :key="t.id">
            <td>{{ t.name }}</td>
            <td>{{ userName(t.manager_id) }}</td>
            <td class="num">{{ allUsers.filter((u) => u.team_id === t.id && u.is_active).length }}</td>
            <td v-if="manageTeams">
              <div class="row">
                <button type="button" class="btn btn--small" @click="openTeam(t)">Düzenle</button>
                <button type="button" class="btn btn--small btn--danger" @click="teamToDelete = t; actionError = null; modal = 'team-delete'">Sil</button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <ModalDialog :open="modal === 'user'" :title="userForm.id ? 'Kullanıcıyı düzenle' : 'Yeni kullanıcı'" @close="modal = ''">
      <form id="user-form" class="form-grid" @submit.prevent="saveUser">
        <label class="field field--full"><span>Ad soyad *</span><input v-model="userForm.full_name" minlength="2" maxlength="150" required autofocus /></label>
        <template v-if="!userForm.id">
          <label class="field"><span>E-posta *</span><input v-model="userForm.email" type="email" required autocomplete="off" /></label>
          <label class="field"><span>Geçici parola *</span><input v-model="userForm.password" type="password" required autocomplete="new-password" minlength="10" /></label>
        </template>
        <label class="field"><span>Rol</span>
          <select v-model="userForm.role"><option v-for="(l, k) in ROLE_LABELS" :key="k" :value="k">{{ l }}</option></select>
        </label>
        <label class="field"><span>Ekip</span>
          <select v-model="userForm.team_id"><option value="">Ekipsiz</option><option v-for="t in teams" :key="t.id" :value="t.id">{{ t.name }}</option></select>
        </label>
      </form>
      <p v-if="userForm.id" class="muted">Ekip değişirse kullanıcının açık lead, müşteri, teklif ve görevleri de yeni ekibe taşınır.</p>
      <ErrorBanner :error="actionError" />
      <template #footer>
        <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
        <button type="submit" form="user-form" class="btn btn--primary" :disabled="busy">Kaydet</button>
      </template>
    </ModalDialog>

    <ModalDialog :open="modal === 'team'" :title="teamForm.id ? 'Ekibi düzenle' : 'Yeni ekip'" @close="modal = ''">
      <form id="team-form" class="stack" @submit.prevent="saveTeam">
        <label class="field"><span>Ekip adı *</span><input v-model="teamForm.name" maxlength="100" required autofocus /></label>
        <label class="field"><span>Yönetici</span>
          <select v-model="teamForm.manager_id"><option value="">Atanmamış</option><option v-for="m in managers" :key="m.id" :value="m.id">{{ m.full_name }}</option></select>
        </label>
      </form>
      <ErrorBanner :error="actionError" />
      <template #footer>
        <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
        <button type="submit" form="team-form" class="btn btn--primary" :disabled="busy">Kaydet</button>
      </template>
    </ModalDialog>

    <ModalDialog :open="modal === 'team-delete'" title="Ekibi sil" @close="modal = ''">
      <p><strong>{{ teamToDelete?.name }}</strong> silinecek. Üyesi olan ekip silinemez.</p>
      <ErrorBanner :error="actionError" />
      <template #footer>
        <button type="button" class="btn" @click="modal = ''">Vazgeç</button>
        <button type="button" class="btn btn--danger" :disabled="busy" @click="deleteTeam">Sil</button>
      </template>
    </ModalDialog>
  </section>
</template>

<style scoped>
.tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--line); margin-bottom: 16px; }
.tabs button { background: none; border: 0; border-bottom: 2px solid transparent; padding: 8px 14px; font: inherit; color: var(--muted); cursor: pointer; }
.tabs button.active { color: var(--accent); border-bottom-color: var(--accent); font-weight: 600; }
.sub { display: block; color: var(--muted); font-size: 12px; }
</style>
