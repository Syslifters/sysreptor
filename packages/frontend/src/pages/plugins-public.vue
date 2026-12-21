<template>
  <nuxt-page />
</template>

<script setup lang="ts">
definePageMeta({
  name: 'plugins-public',
  path: '/public/plugins',
  auth: false,
  layout: 'public',
});
</script>
