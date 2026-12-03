/** Menü: her öğe bir izne bağlıdır; kullanıcının izni yoksa görünmez (rest.md, is-kurallari §1). */
export interface NavItem {
  name: string;
  label: string;
  path: string;
  permission?: string;
  icon: string;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

export const NAVIGATION: NavGroup[] = [
  {
    label: "Satış",
    items: [
      { name: "leads", label: "Lead'ler", path: "/leads", permission: "leads.read", icon: "funnel" },
      { name: "customers", label: "Müşteriler", path: "/customers", permission: "customers.read", icon: "building" },
      { name: "quotes", label: "Teklifler", path: "/quotes", permission: "quotes.read", icon: "document" },
      { name: "sales", label: "Satışlar", path: "/sales", permission: "sales.read", icon: "receipt" },
      { name: "tasks", label: "Görevler", path: "/tasks", permission: "tasks.read", icon: "check" },
    ],
  },
  {
    label: "Katalog ve raporlar",
    items: [
      { name: "products", label: "Ürünler", path: "/products", permission: "catalog.read", icon: "box" },
      { name: "reports", label: "Raporlar", path: "/reports", permission: "reports.request", icon: "chart" },
    ],
  },
  {
    label: "Yönetim",
    items: [
      { name: "users", label: "Kullanıcılar ve ekipler", path: "/admin/users", permission: "users.read", icon: "users" },
      { name: "audit", label: "Denetim kayıtları", path: "/admin/audit", permission: "audit.read", icon: "shield" },
      { name: "system", label: "Sistem durumu", path: "/admin/system", permission: "settings.manage", icon: "pulse" },
    ],
  },
];

export const ALL_ITEMS: NavItem[] = NAVIGATION.flatMap((g) => g.items);

export function visibleNavigation(can: (permission?: string) => boolean): NavGroup[] {
  return NAVIGATION.map((g) => ({ ...g, items: g.items.filter((i) => can(i.permission)) })).filter(
    (g) => g.items.length > 0,
  );
}
