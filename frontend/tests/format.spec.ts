import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it } from "vitest";

import { resetUsersCache, useUsers } from "@/composables/useUsers";
import { useSessionStore } from "@/stores/session";
import { emptyToNull, formatMoney, formatRate } from "@/utils/format";

describe("formatters", () => {
  it("formats money and rates in Turkish", () => {
    expect(formatMoney("288000.00").replace(/\s/g, " ")).toBe("₺288.000,00");
    expect(formatMoney(null)).toBe("–");
    expect(formatRate("20.00")).toBe("%20,00");
  });

  it("turns blank strings into null for API bodies", () => {
    expect(emptyToNull({ a: " ", b: "x", c: 0 })).toEqual({ a: null, b: "x", c: 0 });
  });
});

describe("useUsers", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    resetUsersCache();
  });

  it("labels the current user and unassigned records", () => {
    const session = useSessionStore();
    session.user = {
      id: "me", email: "a@x", full_name: "Ayşe Yılmaz", role: "sales_rep", team_id: "t1",
      is_active: true, last_login_at: null, permissions: [],
    };
    const { nameOf } = useUsers();
    expect(nameOf("me")).toBe("Ayşe Yılmaz (siz)");
    expect(nameOf(null)).toBe("Atanmamış");
    expect(nameOf("other")).toBe("—");
  });

  it("does not request the user list without users.read", async () => {
    const session = useSessionStore();
    session.user = {
      id: "me", email: "a@x", full_name: "Ayşe", role: "sales_rep", team_id: "t1",
      is_active: true, last_login_at: null, permissions: ["leads.read"],
    };
    const { load, users } = useUsers();
    await load();
    expect(users.value).toBeNull();
  });
});
