import { ApiError, NetworkError } from "./errors";

export type Query = Record<string, string | number | boolean | null | undefined | string[]>;

export interface RequestOptions {
  query?: Query;
  body?: unknown;
  headers?: Record<string, string>;
  /** Yanıtı JSON yerine `Response` olarak döndür (dosya indirme). */
  raw?: boolean;
  /** 401'de token yenileyip tekrar denemeyi kapatır (giriş/refresh istekleri). */
  skipAuthRetry?: boolean;
}

export interface HttpHooks {
  /** Geçerli access token (yalnızca bellekte tutulur). */
  getToken(): string | null;
  /** Token'ı yeniler; başarısızsa null. Aynı anda gelen 401'ler tek isteği paylaşmalı. */
  refresh(): Promise<string | null>;
  /** Oturum geri getirilemedi: giriş sayfasına yönlendirme. */
  onUnauthenticated(): void;
}

function buildUrl(path: string, query?: Query): string {
  if (!query) return path;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === null || value === undefined || value === "") continue;
    if (Array.isArray(value)) value.forEach((v) => params.append(key, v));
    else params.append(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

async function parseError(response: Response): Promise<ApiError> {
  let body: Record<string, unknown> = {};
  try {
    body = (await response.json()) as Record<string, unknown>;
  } catch {
    /* gövdesiz hata */
  }
  return new ApiError(response.status, body, response.headers);
}

export function createHttp(hooks: HttpHooks, fetchImpl: typeof fetch = (...a) => fetch(...a)) {
  async function send(method: string, path: string, options: RequestOptions, retried: boolean) {
    const headers: Record<string, string> = { Accept: "application/json", ...options.headers };
    const token = hooks.getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    let body: BodyInit | undefined;
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(options.body);
    }
    let response: Response;
    try {
      response = await fetchImpl(buildUrl(path, options.query), {
        method,
        headers,
        body,
        credentials: "same-origin",
      });
    } catch {
      throw new NetworkError();
    }

    if (response.status === 401 && !options.skipAuthRetry) {
      // Access token 15 dk geçerli; süresi dolduysa refresh cookie ile bir kez yenilenir.
      if (!retried && (await hooks.refresh())) return send(method, path, options, true);
      hooks.onUnauthenticated();
    }
    if (!response.ok) throw await parseError(response);
    if (options.raw) return response;
    if (response.status === 204) return undefined;
    const type = response.headers.get("content-type") ?? "";
    return type.includes("json") ? response.json() : response.text();
  }

  return {
    request<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
      return send(method, path, options, false) as Promise<T>;
    },
    get<T>(path: string, query?: Query) {
      return this.request<T>("GET", path, { query });
    },
    post<T>(path: string, body?: unknown, options: RequestOptions = {}) {
      return this.request<T>("POST", path, { ...options, body });
    },
    patch<T>(path: string, body?: unknown) {
      return this.request<T>("PATCH", path, { body });
    },
    put<T>(path: string, body?: unknown) {
      return this.request<T>("PUT", path, { body });
    },
    delete<T>(path: string) {
      return this.request<T>("DELETE", path);
    },
  };
}

export type Http = ReturnType<typeof createHttp>;
