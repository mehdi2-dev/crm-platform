<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";

import NavIcon from "@/components/NavIcon.vue";
import { notificationLink, useNotificationStore, type AppNotification } from "@/stores/notifications";
import { formatDateTime } from "@/utils/format";

const store = useNotificationStore();
const router = useRouter();
const open = ref(false);
const root = ref<HTMLElement | null>(null);

async function select(n: AppNotification) {
  open.value = false;
  try { await store.markRead(n); } catch { /* okundu işareti kritik değil */ }
  const link = notificationLink(n);
  if (link) await router.push(link);
}

function outside(event: MouseEvent) {
  if (open.value && root.value && !root.value.contains(event.target as Node)) open.value = false;
}
onMounted(() => document.addEventListener("click", outside));
onBeforeUnmount(() => document.removeEventListener("click", outside));
</script>

<template>
  <div ref="root" class="bell">
    <button type="button" class="icon-button" :aria-label="`Bildirimler, ${store.unread} okunmamış`" :aria-expanded="open" @click="open = !open">
      <NavIcon name="bell" />
      <span v-if="store.unread > 0" class="bell__count">{{ store.unread > 99 ? "99+" : store.unread }}</span>
    </button>
    <div v-if="open" class="bell__panel" role="dialog" aria-label="Bildirimler">
      <div class="bell__head">
        <strong>Bildirimler</strong>
        <span class="bell__live" :class="{ 'bell__live--on': store.live }" :title="store.live ? 'Anlık bağlantı açık' : 'Anlık bağlantı yok'"></span>
        <button v-if="store.unread > 0" type="button" class="link-button" @click="store.markAllRead()">Tümünü okundu say</button>
      </div>
      <p v-if="store.recent.length === 0" class="muted bell__empty">Bildirim yok.</p>
      <ul class="bell__list">
        <li v-for="n in store.recent" :key="n.id">
          <button type="button" class="bell__item" :class="{ 'bell__item--unread': !n.read_at }" @click="select(n)">
            <strong>{{ n.title }}</strong>
            <span>{{ n.body }}</span>
            <small class="muted">{{ formatDateTime(n.created_at) }}</small>
          </button>
        </li>
      </ul>
      <RouterLink to="/notifications" class="bell__all" @click="open = false">Tüm bildirimler</RouterLink>
    </div>
  </div>
</template>

<style scoped>
.bell { position: relative; }
.bell__count { position: absolute; top: -4px; right: -4px; min-width: 18px; height: 18px; padding: 0 5px; border-radius: 999px; background: var(--danger); color: #fff; font-size: 11px; font-weight: 700; display: grid; place-items: center; }
.bell__panel { position: absolute; right: 0; top: calc(100% + 8px); width: min(380px, calc(100vw - 24px)); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); box-shadow: var(--shadow); z-index: 40; display: grid; }
.bell__head { display: flex; align-items: center; gap: 8px; padding: 12px 14px; border-bottom: 1px solid var(--line); }
.bell__head strong { flex: 1; }
.bell__live { width: 8px; height: 8px; border-radius: 50%; background: var(--line); }
.bell__live--on { background: var(--accent); }
.link-button { background: none; border: 0; color: var(--accent); font: inherit; font-size: 13px; cursor: pointer; padding: 0; }
.bell__empty { margin: 0; padding: 16px 14px; }
.bell__list { list-style: none; margin: 0; padding: 0; max-height: 360px; overflow-y: auto; }
.bell__item { width: 100%; text-align: left; display: grid; gap: 2px; padding: 10px 14px; border: 0; border-bottom: 1px solid var(--line); background: none; color: var(--fg); font: inherit; font-size: 14px; cursor: pointer; }
.bell__item:hover { background: var(--bg); }
.bell__item--unread { background: var(--accent-soft); }
.bell__item span { color: var(--muted); overflow-wrap: anywhere; }
.bell__all { padding: 10px 14px; text-align: center; font-size: 14px; text-decoration: none; }
</style>
