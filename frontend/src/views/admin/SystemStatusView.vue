<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";

import { API } from "@/api/client";
import ErrorBanner from "@/components/ErrorBanner.vue";
import PageHeader from "@/components/PageHeader.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useSessionStore } from "@/stores/session";
import { formatDateTime } from "@/utils/format";

interface Status {
  checked_at: string;
  services: { name: string; status: "up" | "down"; latency_ms?: number; error?: string }[];
  broker: { status: "up" | "down"; queues: { name: string; messages: number; consumers: number; dlq_messages: number }[] };
}

const session = useSessionStore();
const status = ref<Status | null>(null);
const error = ref<unknown>(null);
const loading = ref(false);
const onlyAttention = ref(false);
let timer: ReturnType<typeof setInterval> | undefined;

const ERRORS: Record<string, string> = { timeout: "2 sn içinde yanıt vermedi", unreachable: "Ulaşılamıyor" };
const queues = computed(() =>
  (status.value?.broker.queues ?? []).filter((q) => !onlyAttention.value || q.dlq_messages > 0 || q.consumers === 0 || q.messages > 0),
);
const totals = computed(() => {
  const q = status.value?.broker.queues ?? [];
  return { dlq: q.reduce((s, x) => s + x.dlq_messages, 0), waiting: q.reduce((s, x) => s + x.messages, 0), idle: q.filter((x) => x.consumers === 0).length };
});

async function load() {
  loading.value = true;
  error.value = null;
  try {
    status.value = await session.http.get<Status>(`${API}/admin/system-status`);
  } catch (e) {
    error.value = e;
  } finally {
    loading.value = false;
  }
}

onMounted(() => { void load(); timer = setInterval(load, 15_000); });
onBeforeUnmount(() => clearInterval(timer));
</script>

<template>
  <section>
    <PageHeader title="Sistem durumu" :subtitle="status ? `Son kontrol: ${formatDateTime(status.checked_at)} · 15 sn'de bir yenilenir` : undefined">
      <button type="button" class="btn" :disabled="loading" @click="load">Yenile</button>
    </PageHeader>
    <ErrorBanner :error="error" />
    <template v-if="status">
      <div class="services">
        <article v-for="s in status.services" :key="s.name" class="service" :class="`service--${s.status}`">
          <span class="dot" aria-hidden="true"></span>
          <div>
            <strong>{{ s.name }}</strong>
            <span class="muted">{{ s.status === "up" ? (s.latency_ms !== undefined ? `${s.latency_ms} ms` : "Çalışıyor") : ERRORS[s.error ?? ""] ?? s.error }}</span>
          </div>
        </article>
        <article class="service" :class="`service--${status.broker.status}`">
          <span class="dot" aria-hidden="true"></span>
          <div><strong>RabbitMQ</strong><span class="muted">{{ status.broker.status === "up" ? "Çalışıyor" : "Ulaşılamıyor" }}</span></div>
        </article>
      </div>

      <section class="card">
        <div class="card__head">
          <h3>Kuyruklar</h3>
          <div class="row">
            <StatusBadge :label="`${totals.waiting} bekleyen mesaj`" :tone="totals.waiting ? 'warning' : 'neutral'" />
            <StatusBadge :label="`${totals.dlq} DLQ mesajı`" :tone="totals.dlq ? 'danger' : 'neutral'" />
            <StatusBadge :label="`${totals.idle} tüketicisiz kuyruk`" :tone="totals.idle ? 'warning' : 'neutral'" />
            <label class="checkbox"><input v-model="onlyAttention" type="checkbox" /> Yalnızca dikkat gerektirenler</label>
          </div>
        </div>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>Kuyruk</th><th class="num">Bekleyen</th><th class="num">Tüketici</th><th class="num">DLQ</th></tr></thead>
            <tbody>
              <tr v-for="q in queues" :key="q.name">
                <td><code>{{ q.name }}</code></td>
                <td class="num">{{ q.messages }}</td>
                <td class="num"><StatusBadge v-if="q.consumers === 0" label="Yok" tone="warning" /><template v-else>{{ q.consumers }}</template></td>
                <td class="num"><StatusBadge v-if="q.dlq_messages" :label="String(q.dlq_messages)" tone="danger" /><template v-else>0</template></td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="muted">Tüketicisi olmayan kuyruk, o worker'ın çalışmadığını gösterir; mesajlar kaybolmaz, worker açılınca işlenir. DLQ'daki mesajlar <code>crm-dlq list &lt;kuyruk&gt;</code> ile incelenir.</p>
      </section>
    </template>
  </section>
</template>

<style scoped>
h3 { margin: 0; font-size: 16px; }
.services { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 12px; margin-bottom: 16px; }
.service { display: flex; gap: 10px; align-items: center; padding: 14px 16px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); }
.service div { display: grid; }
.service .muted { font-size: 13px; }
.dot { width: 10px; height: 10px; border-radius: 50%; background: var(--accent); flex: none; }
.service--down { border-color: var(--danger); }
.service--down .dot { background: var(--danger); }
code { font-size: 12px; background: var(--chip); padding: 1px 6px; border-radius: 4px; }
</style>
