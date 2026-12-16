<script setup lang="ts">
defineProps<{ loading: boolean; error: string; retry: () => void }>();
</script>
<template>
  <p v-if="error" role="alert" class="danger">
    {{ error }} <button @click="retry">重新加载</button>
  </p>
  <p v-else-if="loading" role="status">正在加载…</p>
</template>
