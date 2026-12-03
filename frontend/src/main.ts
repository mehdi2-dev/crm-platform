import { createPinia } from "pinia";
import { createApp } from "vue";

import App from "./App.vue";
import { createAppRouter } from "./router";
import { useSessionStore } from "./stores/session";
import { useToastStore } from "./stores/toast";
import "./styles/main.css";

const app = createApp(App);
const pinia = createPinia();
app.use(pinia);
const router = createAppRouter();
app.use(router);

// Yenileme de başarısız olursa (oturum iptal/süresi dolmuş) kullanıcı giriş sayfasına döner.
useSessionStore().onSessionExpired(() => {
  useToastStore().show("Oturumunuz sona erdi, lütfen tekrar giriş yapın.", "info");
  const current = router.currentRoute.value;
  void router.replace({ name: "login", query: { next: current.fullPath } });
});

app.mount("#app");
