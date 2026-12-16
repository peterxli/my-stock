<script setup lang="ts">
import type { SentinelStatusDto } from "./contract";
import { cn } from "./labels";
defineProps<{ s: SentinelStatusDto }>();
</script>
<template>
  <div class="row">
    <b>{{ s.isPaused ? "巡检已暂停" : s.statusText || cn(s.marketPhase) }}</b>
    <small v-if="s.marketPhase === 'TRADING' && s.lastPollAt"
      >上次更新 {{ s.lastPollAt.slice(11, 19) }}</small
    >
    <small v-else-if="s.nextSessionAt">下次启动 {{ s.nextSessionAt }}</small>
    <span
      class="tag"
      :class="
        s.quoteSourceState === 'PRIMARY_THS'
          ? 'GREEN'
          : s.quoteSourceState === 'BOTH_DOWN'
            ? 'RED'
            : 'YELLOW'
      "
      >{{ cn(s.quoteSourceState) }}</span
    >
    <span class="tag" :class="{ YELLOW: s.llmStatus !== 'OK' }"
      >大模型 ·
      {{
        s.llmStatus === "UNCONFIGURED"
          ? "未配置，已降级规则模板"
          : cn(s.llmStatus)
      }}</span
    >
  </div>
</template>
