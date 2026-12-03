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

const moduleRoutes: RouteRecordRaw[] = ALL_ITEMS.map((item) => ({
  path: item.path.slice(1),
  name: item.name,
  component: () => import("@/views/placeholder/ComingSoon.vue"),
  meta: { title: item.label, permission: item.permission },
}));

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
