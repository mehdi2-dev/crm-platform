import { createRouter, createWebHistory, type RouteRecordRaw } from "vue-router";

import { ALL_ITEMS } from "@/navigation";
import { useSessionStore } from "@/stores/session";

declare module "vue-router" {
  interface RouteMeta {
    title?: string;
    permission?: string;
    public?: boolean;
  }
}

// Her menü öğesinin liste ekranı ve varsa detay ekranı.
const SCREENS: Record<string, { list: () => Promise<unknown>; detail?: () => Promise<unknown>; detailTitle?: string }> = {
  leads: {
    list: () => import("@/views/leads/LeadListView.vue"),
    detail: () => import("@/views/leads/LeadDetailView.vue"), detailTitle: "Lead",
  },
  customers: {
    list: () => import("@/views/customers/CustomerListView.vue"),
    detail: () => import("@/views/customers/CustomerDetailView.vue"), detailTitle: "Müşteri",
  },
  products: {
    list: () => import("@/views/products/ProductListView.vue"),
    detail: () => import("@/views/products/ProductDetailView.vue"), detailTitle: "Ürün",
  },
  quotes: {
    list: () => import("@/views/quotes/QuoteListView.vue"),
    detail: () => import("@/views/quotes/QuoteDetailView.vue"), detailTitle: "Teklif",
  },
  sales: {
    list: () => import("@/views/sales/SaleListView.vue"),
    detail: () => import("@/views/sales/SaleDetailView.vue"), detailTitle: "Satış",
  },
  tasks: { list: () => import("@/views/tasks/TaskListView.vue") },
  reports: { list: () => import("@/views/reports/ReportListView.vue") },
  users: { list: () => import("@/views/admin/UsersView.vue") },
  audit: { list: () => import("@/views/admin/AuditView.vue") },
  system: { list: () => import("@/views/admin/SystemStatusView.vue") },
};

// Teklif editörü: oluşturma ve revizyon (statik yol, `:id`'den önce eşleşir); bildirimler.
const extraRoutes: RouteRecordRaw[] = [
  {
    path: "notifications", name: "notifications",
    component: () => import("@/views/notifications/NotificationListView.vue"), meta: { title: "Bildirimler" },
  },
  {
    path: "quotes/yeni", name: "quote-new", component: () => import("@/views/quotes/QuoteEditorView.vue"),
    meta: { title: "Yeni teklif", permission: "quotes.create" },
  },
  {
    path: "quotes/:id/revize", name: "quote-revise", component: () => import("@/views/quotes/QuoteEditorView.vue"),
    meta: { title: "Teklif revizyonu", permission: "quotes.update" },
  },
];

const moduleRoutes: RouteRecordRaw[] = ALL_ITEMS.flatMap((item) => {
  const screen = SCREENS[item.name];
  const meta = { title: item.label, permission: item.permission };
  const routes: RouteRecordRaw[] = [{
    path: item.path.slice(1),
    name: item.name,
    component: screen!.list,
    meta,
  }];
  if (screen?.detail) {
    routes.push({
      path: `${item.path.slice(1)}/:id`,
      name: `${item.name}-detail`,
      component: screen.detail,
      meta: { ...meta, title: screen.detailTitle },
    });
  }
  return routes;
});

export const routes: RouteRecordRaw[] = [
  {
    path: "/giris",
    name: "login",
    component: () => import("@/views/auth/LoginView.vue"),
    meta: { title: "Giriş", public: true },
  },
  {
    path: "/",
    component: () => import("@/layouts/AppShell.vue"),
    children: [
      { path: "", name: "home", component: () => import("@/views/HomeView.vue"), meta: { title: "Ana sayfa" } },
      ...extraRoutes,
      ...moduleRoutes,
      { path: "yetkisiz", name: "forbidden", component: () => import("@/views/errors/ForbiddenView.vue"), meta: { title: "Yetkisiz" } },
      { path: ":path(.*)*", name: "not-found", component: () => import("@/views/errors/NotFoundView.vue"), meta: { title: "Sayfa bulunamadı" } },
    ],
  },
];

export function createAppRouter() {
  const router = createRouter({ history: createWebHistory(), routes });

  router.beforeEach(async (to) => {
    const session = useSessionStore();
    if (!session.restored) await session.restore();

    if (to.meta.public) {
      // Oturumu açık kullanıcı giriş sayfasına gelirse ana sayfaya döner.
      return session.isAuthenticated ? { name: "home" } : true;
    }
    if (!session.isAuthenticated) {
      return { name: "login", query: to.fullPath !== "/" ? { next: to.fullPath } : {} };
    }
    if (!session.can(to.meta.permission)) {
      return { name: "forbidden", query: { from: to.fullPath } };
    }
    return true;
  });

  router.afterEach((to) => {
    document.title = to.meta.title ? `${to.meta.title} · CRM Platformu` : "CRM Platformu";
  });

  return router;
}

/** `next` yalnızca uygulama içi bir yol olabilir (açık yönlendirme engellenir). */
export function safeNext(value: unknown): string {
  return typeof value === "string" && value.startsWith("/") && !value.startsWith("//") ? value : "/";
}
