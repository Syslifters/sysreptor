<template>
  <v-container fluid>
    <h1>Public page of Demo Plugin</h1>
    <p>This page is accessible without authentication.</p>

    <v-form @submit.prevent="performEcho" class="mt-4">
      <s-text-field
        v-model="message"
        label="Message"
        spellcheck="false"
      />
      <s-btn-primary type="submit" text="Send" class="mt-4" />
    </v-form>

    <p v-if="response" class="mt-4">Response: {{ response }}</p>
  </v-container>
</template>

<script setup lang="ts">
const appConfig = useAppConfig();

const message = ref('Hello world');
const response = ref<string|null>(null);

async function performEcho() {
  try {
    // Public pages can only use API endpoints that do not require authentication
    const res = await $fetch<{ message: string }>(`/api/plugins/${appConfig.pluginId}/api/public/echo/`, {
      method: 'POST',
      body: {
        message: message.value,
      },
    });
    response.value = res.message;
  } catch (error: any) {
    requestErrorToast({ error });
  }
}
</script>
