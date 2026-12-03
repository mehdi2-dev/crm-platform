import { reactive } from "vue";

import { API } from "@/api/client";
import type { Customer } from "@/api/resources";
import { useSessionStore } from "@/stores/session";

const names = reactive(new Map<string, string>());
const pending = new Set<string>();

/** Teklif/satış listelerinde müşteri adları; her müşteri bir kez okunur ve saklanır. */
export function useCustomerNames() {
  const session = useSessionStore();

  async function load(ids: string[]) {
    const missing = [...new Set(ids)].filter((id) => !names.has(id) && !pending.has(id));
    missing.forEach((id) => pending.add(id));
    await Promise.all(missing.map(async (id) => {
      try {
        const c = await session.http.get<Customer>(`${API}/customers/${id}`);
        names.set(id, c.display_name);
      } catch {
        names.set(id, "—");
      } finally {
        pending.delete(id);
      }
    }));
  }

  const nameOf = (id: string) => names.get(id) ?? "…";
  return { load, nameOf };
}
