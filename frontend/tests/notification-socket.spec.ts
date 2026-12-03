import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useNotificationStore } from "@/stores/notifications";
import { useSessionStore } from "@/stores/session";

class FakeSocket {
  static last: FakeSocket;
  sent: string[] = [];
  onopen?: () => void;
  onmessage?: (e: { data: string }) => void;
  onclose?: (e: { code: number }) => void;
  constructor(public url: string) { FakeSocket.last = this; }
  send(data: string) { this.sent.push(data); }
  close() {}
}

function json(body: unknown) {
  return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
}

describe("notification socket", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("authenticates in the first message and unwraps pushed notifications", async () => {
    setActivePinia(createPinia());
    vi.stubGlobal("WebSocket", FakeSocket);
    vi.stubGlobal("fetch", vi.fn(async (url: string) =>
      json(url.includes("unread-count") ? { count: 2 } : { items: [], page: 1, page_size: 10, total: 0 })));
    const session = useSessionStore();
    session.token = "t1";
    const store = useNotificationStore();
    await store.start();
    await Promise.resolve();

    const ws = FakeSocket.last;
    expect(ws.url).toMatch(/\/ws$/); // token URL'de taşınmaz
    ws.onopen?.();
    expect(JSON.parse(ws.sent[0]!)).toEqual({ type: "auth", token: "t1" });
    ws.onmessage?.({ data: JSON.stringify({ type: "auth_ok", unread_count: 2 }) });
    expect(store.live).toBe(true);
    ws.onmessage?.({ data: JSON.stringify({ type: "ping" }) });
    ws.onmessage?.({ data: JSON.stringify({ type: "notification", data: {
      id: "n1", type: "quote_approval_requested", title: "Onay bekleyen teklif", body: "TKF-1",
      entity_type: "quote", entity_id: "q1", data: {}, read_at: null, created_at: "2026-12-03T10:00:00Z",
    } }) });
    expect(store.unread).toBe(3);
    expect(store.recent[0]?.title).toBe("Onay bekleyen teklif");
    store.stop();
  });
});
