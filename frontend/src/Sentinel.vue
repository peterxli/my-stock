<script setup lang="ts">
import { NTag } from "naive-ui";
import { Activity, Clock, Database, Sparkles } from "@lucide/vue";
import type { SentinelStatusDto } from "./contract";
import { cn } from "./labels";

defineProps<{ s: SentinelStatusDto }>();
</script>

<template>
  <div class="row">
    <NTag
      size="small"
      round
      :bordered="false"
      :type="s.isPaused ? 'warning' : s.marketPhase === 'TRADING' ? 'success' : 'info'"
    >
      <template #icon><Activity :size="13" /></template>
      {{ s.isPaused ? "巡检已暂停" : s.statusText || cn(s.marketPhase) }}
    </NTag>

    <span
      v-if="s.marketPhase === 'TRADING' && s.lastPollAt"
      class="muted-text inline-flex items-center gap-1 num"
    >
      <Clock :size="13" />
      上次更新 {{ s.lastPollAt.slice(11, 19) }}
    </span>
    <span
      v-else-if="s.nextSessionAt"
      class="muted-text inline-flex items-center gap-1 num"
    >
      <Clock :size="13" />
      下次启动 {{ s.nextSessionAt }}
    </span>

    <NTag
      size="small"
      round
      :bordered="false"
      :type="
        s.quoteSourceState === 'PRIMARY_THS'
          ? 'success'
          : s.quoteSourceState === 'BOTH_DOWN'
            ? 'error'
            : 'warning'
      "
    >
      <template #icon><Database :size="13" /></template>
      {{ cn(s.quoteSourceState) }}
    </NTag>

    <NTag
      size="small"
      round
      :bordered="false"
      :type="s.llmStatus === 'OK' ? 'info' : 'warning'"
    >
      <template #icon><Sparkles :size="13" /></template>
      大模型 ·
      {{
        s.llmStatus === "UNCONFIGURED"
          ? "未配置，已降级规则模板"
          : cn(s.llmStatus)
      }}
    </NTag>
  </div>
</template>
