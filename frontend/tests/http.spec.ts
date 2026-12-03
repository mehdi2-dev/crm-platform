import { describe, expect, it, vi } from "vitest";

import { ApiError, userMessage } from "@/api/errors";
import { createHttp } from "@/api/http";

function json(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

describe("http client", () => {
  it("adds bearer token and query parameters", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(200, { ok: true }));
    const http = createHttp({ getToken: () => "t1", refresh: vi.fn(), onUnauthenticated: vi.fn() }, fetchMock);
    await http.get("/api/v1/leads", { q: "ayşe", status: undefined, owner_ids: ["a", "b"] });
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/api/v1/leads?q=ay%C5%9Fe&owner_ids=a&owner_ids=b");
    expect(init.headers.Authorization).toBe("Bearer t1");
  });

  it("refreshes once on 401 and retries with the new token", async () => {
    let token = "old";
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json(401, { code: "token_expired" }))
      .mockResolvedValueOnce(json(200, { items: [] }));
    const refresh = vi.fn(async () => (token = "new"));
    const onUnauthenticated = vi.fn();
    const http = createHttp({ getToken: () => token, refresh, onUnauthenticated }, fetchMock);

    await expect(http.get("/api/v1/tasks")).resolves.toEqual({ items: [] });
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[1]![1].headers.Authorization).toBe("Bearer new");
    expect(onUnauthenticated).not.toHaveBeenCalled();
  });

  it("gives up when refresh fails and reports the session as gone", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(401, { code: "token_expired" }));
    const onUnauthenticated = vi.fn();
    const http = createHttp({ getToken: () => "x", refresh: async () => null, onUnauthenticated }, fetchMock);
    await expect(http.get("/api/v1/tasks")).rejects.toMatchObject({ status: 401, code: "token_expired" });
    expect(onUnauthenticated).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("does not retry login requests", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(401, { code: "invalid_credentials" }));
    const refresh = vi.fn();
    const http = createHttp({ getToken: () => null, refresh, onUnauthenticated: vi.fn() }, fetchMock);
    await expect(http.post("/api/v1/auth/login", {}, { skipAuthRetry: true })).rejects.toBeInstanceOf(ApiError);
    expect(refresh).not.toHaveBeenCalled();
  });

  it("parses problem+json and produces Turkish messages", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      json(429, { code: "too_many_attempts", correlation_id: "c1" }, { "retry-after": "600" }),
    );
    const http = createHttp({ getToken: () => null, refresh: vi.fn(), onUnauthenticated: vi.fn() }, fetchMock);
    const error = await http.post("/api/v1/auth/login", {}, { skipAuthRetry: true }).catch((e) => e);
    expect(error).toMatchObject({ status: 429, code: "too_many_attempts", correlationId: "c1", retryAfter: 600 });
    expect(userMessage(error)).toBe("Çok fazla başarısız deneme. 10 dakika sonra tekrar deneyin.");
    expect(userMessage(new ApiError(409, { code: "quote_locked", detail: "Teklif kilitli." }))).toBe("Teklif kilitli.");
  });
});
