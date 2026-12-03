<script setup lang="ts">
import { ref } from "vue";
import { useRoute, useRouter } from "vue-router";

import { userMessage } from "@/api/errors";
import { safeNext } from "@/router";
import { useSessionStore } from "@/stores/session";

const session = useSessionStore();
const router = useRouter();
const route = useRoute();

const email = ref("");
const password = ref("");
const error = ref<string | null>(null);
const busy = ref(false);

async function submit() {
  if (busy.value) return;
  error.value = null;
  busy.value = true;
  try {
    await session.login(email.value, password.value);
    await router.replace(safeNext(route.query.next));
  } catch (e) {
    error.value = userMessage(e);
    password.value = "";
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="login">
    <form class="card" novalidate @submit.prevent="submit">
      <div class="head">
        <img src="/favicon.svg" alt="" width="40" height="40" />
        <div>
          <h1>CRM Platformu</h1>
          <p>Hesabınızla giriş yapın</p>
        </div>
      </div>
      <label class="field">
        <span>E-posta</span>
        <input v-model="email" type="email" autocomplete="username" required autofocus />
      </label>
      <label class="field">
        <span>Parola</span>
        <input v-model="password" type="password" autocomplete="current-password" required />
      </label>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button type="submit" class="btn btn--primary" :disabled="busy || !email || !password">
        {{ busy ? "Giriş yapılıyor…" : "Giriş yap" }}
      </button>
    </form>
  </div>
</template>

<style scoped>
.login { min-height: 100vh; display: grid; place-items: center; padding: 16px; background: var(--bg); }
.card { width: min(400px, 100%); background: var(--surface); border: 1px solid var(--line); border-radius: 12px; padding: 28px; display: grid; gap: 16px; box-shadow: var(--shadow); }
.head { display: flex; gap: 12px; align-items: center; margin-bottom: 4px; }
h1 { font-size: 20px; margin: 0; }
.head p { margin: 2px 0 0; color: var(--muted); font-size: 14px; }
.error { margin: 0; color: var(--danger); font-size: 14px; background: var(--danger-soft); padding: 10px 12px; border-radius: 8px; }
.btn { width: 100%; }
</style>
