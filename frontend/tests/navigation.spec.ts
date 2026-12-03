import { describe, expect, it } from "vitest";

import { visibleNavigation } from "@/navigation";
import { safeNext } from "@/router";

const names = (permissions: string[]) =>
  visibleNavigation((p) => !p || permissions.includes(p)).flatMap((g) => g.items.map((i) => i.name));

describe("role based menu", () => {
  it("shows only what the permissions allow", () => {
    const rep = ["leads.read", "customers.read", "quotes.read", "sales.read", "tasks.read", "catalog.read", "reports.request"];
    expect(names(rep)).toEqual(["leads", "customers", "quotes", "sales", "tasks", "products", "reports"]);
    expect(names([...rep, "users.read", "audit.read"])).toContain("audit");
    expect(names([...rep, "settings.manage"])).toContain("system");
    expect(names([])).toEqual([]);
  });

  it("only allows in-app redirects after login", () => {
    expect(safeNext("/quotes/1")).toBe("/quotes/1");
    expect(safeNext("//evil.example")).toBe("/");
    expect(safeNext("https://evil.example")).toBe("/");
    expect(safeNext(undefined)).toBe("/");
  });
});

describe("routes", () => {
  it("every menu item has a screen", async () => {
    const { routes } = await import("@/router");
    const { ALL_ITEMS } = await import("@/navigation");
    const shell = routes.find((r) => r.path === "/")!;
    const names = (shell.children ?? []).map((r) => r.name);
    for (const item of ALL_ITEMS) expect(names).toContain(item.name);
  });
});
