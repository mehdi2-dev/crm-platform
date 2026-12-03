import { ref } from "vue";

import { API } from "@/api/client";
import type { Page, UserSummary } from "@/api/resources";
import { useSessionStore } from "@/stores/session";

const cache = ref<UserSummary[] | null>(null);
let loading: Promise<void> | null = null;

/**
 * Kullanıcı adları ve atanabilir kişiler. `users.read` yoksa (temsilci) liste alınamaz;
 * temsilci zaten yalnızca kendi kayıtlarını görür, bu yüzden "Siz" gösterilir.
 */
export function useUsers() {
  const session = useSessionStore();

  function load(): Promise<void> {
    if (cache.value || !session.can("users.read")) return Promise.resolve();
    if (!loading) {
      loading = session.http
        .get<Page<UserSummary>>(`${API}/users`, { page_size: 100, is_active: true })
        .then((page) => {
          cache.value = page.items;
        })
        .catch(() => {
          cache.value = [];
        })
        .finally(() => {
          loading = null;
        });
    }
    return loading;
  }

  function nameOf(id: string | null | undefined): string {
    if (!id) return "Atanmamış";
    if (id === session.user?.id) return `${session.user.full_name} (siz)`;
    return cache.value?.find((u) => u.id === id)?.full_name ?? "—";
  }

  /** Kayıt sahibi olabilecekler: aktif temsilci ve müdürler; müdür yalnızca kendi ekibi. */
  function assignable(): UserSummary[] {
    const me = session.user;
    return (cache.value ?? []).filter(
      (u) =>
        u.is_active &&
        u.role !== "admin" &&
        (me?.role === "admin" || u.team_id === me?.team_id),
    );
  }

  return { users: cache, load, nameOf, assignable };
}

/** Testler için önbelleği sıfırlar. */
export function resetUsersCache() {
  cache.value = null;
}
