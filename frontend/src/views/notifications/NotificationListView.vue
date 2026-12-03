<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";

import { API } from "@/api/client";
import type { Page } from "@/api/types";
import EmptyState from "@/components/EmptyState.vue";
import ErrorBanner from "@/components/ErrorBanner.vue";
import PageHeader from "@/components/PageHeader.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import { notificationLink, useNotificationStore, type AppNotification } from "@/stores/notifications";
import { useSessionStore } from "@/stores/session";
import { formatDateTime } from "@/utils/format";

const session = useSessionStore();
const store = useNotificationStore();
const router = useRouter();
const unreadOnly = ref(false);
const page = ref(1);
const data = ref<Page<AppNotification> | null>(null);
const error = ref<unknown>(null);

async function load() {
  error.value = null;
  try {
    data.value = await session.http.get<Page<AppNotification>>(`${API}/notifications`, {
      page: page.value, page_size: 20, unread_only: unreadOnly.value || undefined,
    });
  } catch (e) {
    error.value = e;
  }
}

async function open(n: AppNotification) {
  await store.markRead(n);
  const link = notificationLink(n);
  if (link) await router.push(link);
}

async function readAll() {
  await store.markAllRead();
  await load();
}

onMounted(load);
</script>

<template>
  <section>
    <PageHeader title="Bildirimler">
      <button type="button" class="btn" :disabled="store.unread === 0" @click="readAll">Tümünü okundu say</button>
    </PageHeader>
    <div class="toolbar">
      <label class="checkbox"><input v-model="unreadOnly" type="checkbox" @change="page = 1; load()" /> Yalnızca okunmamış</label>
    </div>
    <ErrorBanner :error="error" />
    <EmptyState v-if="data && data.items.length === 0" title="Bildirim yok" />
    <section v-else-if="data" class="card">
      <ul class="list">
        <li v-for="n in data.items" :key="n.id">
          <button type="button" class="item" :class="{ 'item--unread': !n.read_at }" @click="open(n)">
            <strong>{{ n.title }}</strong>
            <span class="muted">{{ n.body }}</span>
            <small class="muted">{{ formatDateTime(n.created_at) }}</small>
          </button>
        </li>
      </ul>
    </section>
    <PaginationBar v-if="data && data.total > data.page_size" :page="data.page" :page-size="data.page_size" :total="data.total" @change="(p) => { page = p; load(); }" />
  </section>
</template>

<style scoped>
.list { list-style: none; margin: 0; padding: 0; }
.item { width: 100%; text-align: left; display: grid; gap: 2px; padding: 12px 8px; border: 0; border-top: 1px solid var(--line); background: none; color: var(--fg); font: inherit; cursor: pointer; border-radius: 6px; }
.list li:first-child .item { border-top: 0; }
.item:hover { background: var(--bg); }
.item--unread { background: var(--accent-soft); }
</style>
