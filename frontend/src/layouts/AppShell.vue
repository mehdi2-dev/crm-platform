<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import NavIcon from "@/components/NavIcon.vue";
import NotificationBell from "@/components/NotificationBell.vue";
import { visibleNavigation } from "@/navigation";
import { useNotificationStore } from "@/stores/notifications";
import { ROLE_LABELS, useSessionStore } from "@/stores/session";

const session = useSessionStore();
const router = useRouter();
const route = useRoute();
const menuOpen = ref(false);

const groups = computed(() => visibleNavigation(session.can));
const initials = computed(() =>
  (session.user?.full_name ?? "")
    .split(" ")
    .map((p) => p[0])
    .slice(0, 2)
    .join("")
    .toLocaleUpperCase("tr-TR"),
);

watch(() => route.fullPath, () => (menuOpen.value = false));

// Kabuk açıkken (oturum varken) bildirim bağlantısı açık tutulur.
const notifications = useNotificationStore();
onMounted(() => void notifications.start());
onBeforeUnmount(() => notifications.stop());

async function logout() {
  notifications.stop();
  await session.logout();
  await router.replace({ name: "login" });
}
</script>

<template>
  <div class="shell" :class="{ 'shell--open': menuOpen }">
    <aside class="sidebar" aria-label="Ana menü">
      <RouterLink to="/" class="brand">
        <img src="/favicon.svg" alt="" width="28" height="28" />
        <span>CRM Platformu</span>
      </RouterLink>
      <nav>
        <RouterLink to="/" class="nav-link" exact-active-class="nav-link--active">
          <NavIcon name="home" /> Ana sayfa
        </RouterLink>
        <div v-for="group in groups" :key="group.label" class="nav-group">
          <p class="nav-group__label">{{ group.label }}</p>
          <RouterLink v-for="item in group.items" :key="item.name" :to="item.path" class="nav-link" active-class="nav-link--active">
            <NavIcon :name="item.icon" /> {{ item.label }}
          </RouterLink>
        </div>
      </nav>
    </aside>
    <div class="backdrop" @click="menuOpen = false"></div>

    <div class="main">
      <header class="topbar">
        <button type="button" class="icon-button menu-toggle" aria-label="Menüyü aç" @click="menuOpen = !menuOpen">
          <NavIcon name="menu" />
        </button>
        <h1 class="topbar__title">{{ route.meta.title }}</h1>
        <div class="user">
          <NotificationBell />
          <span class="avatar" aria-hidden="true">{{ initials }}</span>
          <span class="user__text">
            <strong>{{ session.user?.full_name }}</strong>
            <small>{{ session.user ? ROLE_LABELS[session.user.role] : "" }}</small>
          </span>
          <button type="button" class="icon-button" title="Çıkış yap" aria-label="Çıkış yap" @click="logout">
            <NavIcon name="logout" />
          </button>
        </div>
      </header>
      <main class="content">
        <RouterView />
      </main>
    </div>
  </div>
</template>

<style scoped>
.shell { display: grid; grid-template-columns: 248px 1fr; min-height: 100vh; }
.sidebar { background: var(--sidebar); color: var(--sidebar-fg); padding: 16px 12px; display: flex; flex-direction: column; gap: 16px; position: sticky; top: 0; height: 100vh; overflow-y: auto; }
.brand { display: flex; align-items: center; gap: 10px; padding: 6px 8px 10px; color: inherit; text-decoration: none; font-weight: 600; font-size: 15px; }
.nav-group { margin-top: 14px; display: grid; gap: 2px; }
.nav-group__label { font-size: 11px; text-transform: uppercase; letter-spacing: .08em; color: var(--sidebar-muted); margin: 0 8px 4px; }
.nav-link { display: flex; align-items: center; gap: 10px; padding: 8px 10px; border-radius: 8px; color: var(--sidebar-fg); text-decoration: none; font-size: 14px; }
.nav-link:hover { background: var(--sidebar-hover); }
.nav-link--active { background: var(--sidebar-active); color: #fff; }
.main { display: flex; flex-direction: column; min-width: 0; }
.topbar { display: flex; align-items: center; gap: 12px; padding: 12px 24px; border-bottom: 1px solid var(--line); background: var(--surface); position: sticky; top: 0; z-index: 10; }
.topbar__title { font-size: 18px; margin: 0; flex: 1; font-weight: 600; }
.user { display: flex; align-items: center; gap: 10px; }
.user__text { display: grid; line-height: 1.2; text-align: right; }
.user__text small { color: var(--muted); font-size: 12px; }
.avatar { width: 34px; height: 34px; border-radius: 50%; display: grid; place-items: center; background: var(--accent-soft); color: var(--accent); font-weight: 600; font-size: 13px; }
.icon-button { display: grid; place-items: center; width: 36px; height: 36px; border-radius: 8px; border: 1px solid var(--line); background: var(--surface); color: var(--fg); cursor: pointer; }
.icon-button:hover { background: var(--bg); }
.content { padding: 24px; max-width: 1200px; width: 100%; }
.menu-toggle, .backdrop { display: none; }

@media (max-width: 860px) {
  .shell { grid-template-columns: 1fr; }
  .sidebar { position: fixed; inset: 0 auto 0 0; width: 264px; z-index: 30; transform: translateX(-100%); transition: transform .2s ease; }
  .shell--open .sidebar { transform: none; }
  .shell--open .backdrop { display: block; position: fixed; inset: 0; background: rgb(0 0 0 / .35); z-index: 20; }
  .menu-toggle { display: grid; }
  .topbar { padding: 10px 16px; }
  .user__text { display: none; }
  .content { padding: 16px; }
}
</style>
