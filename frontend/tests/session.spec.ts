import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useSessionStore } from "@/stores/session";

const ME = {
  id: "u1", email: "ayse@demo.crm.local", full_name: "Ayşe Yılmaz", role: "sales_rep",
  team_id: "t1", is_active: true, last_login_at: null, permissions: ["leads.read", "quotes.read"],
};

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

describe("session store", () => {
  beforeEach(() => setActivePinia(createPinia()));

  it("shares a single refresh request between concurrent 401s", async () => {
    // Refresh token her kullanımda döner; aynı cookie iki kez giderse oturum iptal olur.
    let refreshCalls = 0;
    const fetchMock = vi.fn(async (url: string, init: RequestInit) => {
      if (url.endsWith("/auth/refresh")) {
        refreshCalls += 1;
        await new Promise((r) => setTimeout(r, 10));
        return json(200, { access_token: "fresh", token_type: "Bearer", expires_in: 900, user: ME });
      }
      const auth = (init.headers as Record<string, string>).Authorization;
      return auth === "Bearer fresh" ? json(200, { ok: true }) : json(401, { code: "token_expired" });
    });
    vi.stubGlobal("fetch", fetchMock);
    const session = useSessionStore();
    session.token = "stale";

    const results = await Promise.all([
      session.http.get("/api/v1/leads"),
      session.http.get("/api/v1/tasks"),
      session.http.get("/api/v1/quotes"),
    ]);
    expect(results).toEqual([{ ok: true }, { ok: true }, { ok: true }]);
    expect(refreshCalls).toBe(1);
    expect(session.user?.full_name).toBe("Ayşe Yılmaz");
    vi.unstubAllGlobals();
  });

  it("restores the session from the refresh cookie and checks permissions", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(200, { access_token: "a", token_type: "Bearer", expires_in: 900, user: ME })));
    const session = useSessionStore();
    await session.restore();
    expect(session.isAuthenticated).toBe(true);
    expect(session.can("leads.read")).toBe(true);
    expect(session.can("users.manage")).toBe(false);
    expect(session.can(undefined)).toBe(true);
    vi.unstubAllGlobals();
  });

  it("stays anonymous when there is no valid refresh cookie", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(401, { code: "invalid_refresh_token" })));
    const session = useSessionStore();
    await session.restore();
    expect(session.isAuthenticated).toBe(false);
    expect(session.restored).toBe(true);
    vi.unstubAllGlobals();
  });
});
