<script setup lang="ts">
defineProps<{ title: string; subtitle?: string }>();
</script>

<template>
  <header class="page-header">
    <div class="page-header__text">
      <slot name="before" />
      <h2>{{ title }}</h2>
      <p v-if="subtitle" class="muted">{{ subtitle }}</p>
    </div>
    <div class="page-header__actions"><slot /></div>
  </header>
</template>

<style scoped>
.page-header { display: flex; flex-wrap: wrap; gap: 12px 16px; align-items: flex-end; justify-content: space-between; margin-bottom: 20px; }
.page-header__text { display: grid; gap: 2px; min-width: 0; }
h2 { margin: 0; font-size: 22px; overflow-wrap: anywhere; }
p { margin: 0; }
.page-header__actions { display: flex; flex-wrap: wrap; gap: 8px; }
</style>
