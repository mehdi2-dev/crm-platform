<script setup lang="ts">
import { computed } from "vue";

import NavIcon from "@/components/NavIcon.vue";
import { visibleNavigation } from "@/navigation";
import { ROLE_LABELS, useSessionStore } from "@/stores/session";

const session = useSessionStore();
const groups = computed(() => visibleNavigation(session.can));
const firstName = computed(() => session.user?.full_name.split(" ")[0] ?? "");
</script>

<template>
  <section class="home">
    <header>
      <h2>Merhaba {{ firstName }}</h2>
      <p class="muted">{{ session.user ? ROLE_LABELS[session.user.role] : "" }} olarak giriş yaptınız. Erişebildiğiniz bölümler:</p>
    </header>
    <div v-for="group in groups" :key="group.label" class="group">
      <h3>{{ group.label }}</h3>
      <div class="tiles">
        <RouterLink v-for="item in group.items" :key="item.name" :to="item.path" class="tile">
          <NavIcon :name="item.icon" />
          <span>{{ item.label }}</span>
        </RouterLink>
      </div>
    </div>
  </section>
</template>

<style scoped>
.home { display: grid; gap: 24px; }
h2 { margin: 0 0 4px; font-size: 22px; }
h3 { margin: 0 0 10px; font-size: 13px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); font-weight: 600; }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 12px; }
.tile { display: flex; align-items: center; gap: 10px; padding: 16px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); color: var(--fg); text-decoration: none; font-weight: 500; }
.tile:hover { border-color: var(--accent); color: var(--accent); }
</style>
