import { defineStore } from "pinia";
import { computed, ref } from "vue";

import { ApiError } from "@/api/errors";
import { createHttp, type Http } from "@/api/http";
import type { LoginResponse, Me, Role } from "@/api/types";

const API = "/api/v1";

export const ROLE_LABELS: Record<Role, string> = {
  admin: "Yönetici (admin)",
  manager: "Satış müdürü",
  sales_rep: "Satış temsilcisi",
};

/**
 * Oturum (ADR-0004): access token yalnızca bellekte tutulur, localStorage'a yazılmaz.
 * Sayfa yenilenince httpOnly refresh cookie ile `/auth/refresh` çağrılarak geri yüklenir.
 * Refresh token her kullanımda döner; aynı anda gelen 401'ler tek refresh isteğini paylaşır,
 * aksi halde eski cookie ikinci kez gider ve sunucu tüm oturum zincirini iptal eder.
 */
export const useSessionStore = defineStore("session", () => {
  const user = ref<Me | null>(null);
  const token = ref<string | null>(null);
  const restored = ref(false);
  let refreshing: Promise<string | null> | null = null;
  let restoring: Promise<void> | null = null;
  let onExpired: (() => void) | null = null;

  const isAuthenticated = computed(() => user.value !== null && token.value !== null);
  const permissions = computed(() => new Set(user.value?.permissions ?? []));

  function can(permission: string | undefined): boolean {
    return !permission || permissions.value.has(permission);
  }

  function apply(session: LoginResponse) {
    token.value = session.access_token;
    user.value = session.user;
  }

  function clear() {
    token.value = null;
    user.value = null;
  }

  const http: Http = createHttp({
    getToken: () => token.value,
    refresh,
    onUnauthenticated: () => {
      const wasAuthenticated = isAuthenticated.value;
      clear();
      if (wasAuthenticated) onExpired?.();
    },
  });

  async function refresh(): Promise<string | null> {
    if (!refreshing) {
      refreshing = http
        .post<LoginResponse>(`${API}/auth/refresh`, undefined, { skipAuthRetry: true })
        .then((session) => {
          apply(session);
          return session.access_token;
        })
        .catch(() => {
          clear();
          return null;
        })
        .finally(() => {
          refreshing = null;
        });
    }
    return refreshing;
  }

  /** Uygulama açılışında bir kez: cookie varsa oturumu geri getirir. */
  function restore(): Promise<void> {
    if (!restoring) {
      restoring = refresh().then(() => {
        restored.value = true;
      });
    }
    return restoring;
  }

  async function login(email: string, password: string): Promise<void> {
    const session = await http.post<LoginResponse>(
      `${API}/auth/login`,
      { email: email.trim(), password },
      { skipAuthRetry: true },
    );
    apply(session);
    restored.value = true;
  }

  async function logout(): Promise<void> {
    try {
      if (token.value) await http.post(`${API}/auth/logout`, undefined, { skipAuthRetry: true });
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
    } finally {
      clear();
    }
  }

  function onSessionExpired(callback: () => void) {
    onExpired = callback;
  }

  return {
    user, token, restored, isAuthenticated, permissions,
    can, login, logout, refresh, restore, onSessionExpired, http,
  };
});
