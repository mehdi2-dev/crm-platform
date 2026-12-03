import { defineStore } from "pinia";
import { ref } from "vue";

import { API } from "@/api/client";
import type { Page } from "@/api/types";
import { useSessionStore } from "@/stores/session";
import { useToastStore } from "@/stores/toast";

export interface AppNotification {
  id: string;
  type: string;
  title: string;
  body: string;
  entity_type: string | null;
  entity_id: string | null;
  data: Record<string, unknown>;
  read_at: string | null;
  created_at: string;
}

const CLOSE_TOKEN_EXPIRED = 4401;

/**
 * Bildirimler (ADR-0016): REST ile liste ve okunmamış sayısı, WebSocket ile anlık itme.
 * Token URL'de taşınmaz; bağlantı açılınca ilk mesajda gönderilir. Token süresi dolunca
 * sunucu 4401 ile kapatır; oturum yenilenip yeniden bağlanılır. Kopmada artan bekleme.
 */
export const useNotificationStore = defineStore("notifications", () => {
  const session = useSessionStore();
  const unread = ref(0);
  const recent = ref<AppNotification[]>([]);
  const live = ref(false);
  let socket: WebSocket | null = null;
  let retry = 0;
  let retryTimer: ReturnType<typeof setTimeout> | undefined;
  let stopped = true;

  async function refresh() {
    const [page, count] = await Promise.all([
      session.http.get<Page<AppNotification>>(`${API}/notifications`, { page_size: 10 }),
      session.http.get<{ count: number }>(`${API}/notifications/unread-count`),
    ]);
    recent.value = page.items;
    unread.value = count.count;
  }

  function receive(message: AppNotification) {
    recent.value = [message, ...recent.value.filter((n) => n.id !== message.id)].slice(0, 10);
    if (!message.read_at) unread.value += 1;
    useToastStore().show(message.title, "info", 6000);
  }

  function scheduleReconnect() {
    if (stopped) return;
    const delay = Math.min(30_000, 1000 * 2 ** retry++);
    retryTimer = setTimeout(connect, delay);
  }

  async function connect() {
    if (stopped || !session.token) return;
    const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`;
    const ws = new WebSocket(url);
    socket = ws;
    ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token: session.token }));
    ws.onmessage = (event) => {
      let data: Record<string, unknown>;
      try { data = JSON.parse(String(event.data)); } catch { return; }
      if (data.type === "auth_ok") {
        live.value = true;
        retry = 0;
        unread.value = Number(data.unread_count ?? unread.value);
      } else if (data.type === "notification" && data.data) {
        // Sunucu zarfı: {"type": "notification", "data": <bildirim>} (notification-service)
        receive(data.data as AppNotification);
      }
    };
    ws.onclose = async (event) => {
      live.value = false;
      if (socket !== ws) return;
      socket = null;
      if (event.code === CLOSE_TOKEN_EXPIRED && !stopped) {
        // Access token 15 dk'da biter; yenilenmiş token ile hemen yeniden bağlan.
        if (await session.refresh()) { void connect(); return; }
      }
      scheduleReconnect();
    };
  }

  async function start() {
    if (!stopped) return;
    stopped = false;
    try { await refresh(); } catch { /* servis kapalıysa zil boş kalır */ }
    void connect();
  }

  function stop() {
    stopped = true;
    clearTimeout(retryTimer);
    socket?.close();
    socket = null;
    unread.value = 0;
    recent.value = [];
  }

  async function markRead(n: AppNotification) {
    if (n.read_at) return;
    await session.http.post(`${API}/notifications/${n.id}/read`);
    n.read_at = new Date().toISOString();
    unread.value = Math.max(0, unread.value - 1);
  }

  async function markAllRead() {
    await session.http.post(`${API}/notifications/read-all`);
    recent.value.forEach((n) => (n.read_at ??= new Date().toISOString()));
    unread.value = 0;
  }

  return { unread, recent, live, start, stop, refresh, markRead, markAllRead };
});

/** Bildirimin bağlı olduğu kayda giden uygulama içi yol. */
export function notificationLink(n: Pick<AppNotification, "entity_type" | "entity_id">): string | null {
  if (!n.entity_id) return null;
  const paths: Record<string, string> = {
    lead: "/leads/", customer: "/customers/", quote: "/quotes/", sale: "/sales/", task: "/tasks", report: "/reports",
  };
  const base = paths[n.entity_type ?? ""];
  if (!base) return null;
  return base.endsWith("/") ? `${base}${n.entity_id}` : base;
}
