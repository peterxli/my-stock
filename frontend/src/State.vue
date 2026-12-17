<script setup lang="ts">
import { NAlert, NButton, NSkeleton } from "naive-ui";
import { RefreshCw } from "@lucide/vue";

defineProps<{ loading: boolean; error: string; retry: () => void }>();
</script>

<template>
  <NAlert v-if="error" type="error" role="alert" class="my-3">
    <div class="row justify-between">
      <span>{{ error }}</span>
      <NButton size="small" secondary type="error" @click="retry">
        <template #icon><RefreshCw :size="13" /></template>
        重新加载
      </NButton>
    </div>
  </NAlert>
  <div v-else-if="loading" role="status" class="bento-card my-3">
    <div class="muted-text mb-2">正在加载…</div>
    <NSkeleton text :repeat="2" />
    <NSkeleton text style="width: 65%" class="mt-2" />
  </div>
</template>
