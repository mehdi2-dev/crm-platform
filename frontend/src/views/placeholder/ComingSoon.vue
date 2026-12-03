<script setup lang="ts">
import { useRoute } from "vue-router";

const route = useRoute();
</script>

<template>
  <section class="state">
    <h2>{{ route.meta.title }}</h2>
    <p class="muted">Bu ekran bir sonraki adımda eklenecek.</p>
  </section>
</template>
