<script setup lang="ts">
import type { DuplicateMatch } from "@/api/resources";
import { ENTITY_TYPE, MATCH_FIELD } from "@/utils/labels";

defineProps<{ matches: DuplicateMatch[] }>();

function link(m: DuplicateMatch): string | null {
  if (!m.id) return null;
  return m.entity_type === "lead" ? `/leads/${m.id}` : m.entity_type === "customer" ? `/customers/${m.id}` : null;
}
</script>

<template>
  <ul class="matches">
    <li v-for="(m, i) in matches" :key="i">
      <strong>{{ MATCH_FIELD[m.match_field] ?? m.match_field }}</strong> eşleşmesi:
      {{ ENTITY_TYPE[m.entity_type] ?? m.entity_type }}
      <template v-if="m.display_name">
        – <RouterLink v-if="link(m)" :to="link(m)!" target="_blank">{{ m.display_name }}</RouterLink>
        <span v-else>{{ m.display_name }}</span>
      </template>
      <span v-else class="muted">(yetki kapsamınız dışında)</span>
    </li>
  </ul>
</template>

<style scoped>
.matches { margin: 0; padding-left: 18px; display: grid; gap: 4px; font-size: 14px; }
</style>
