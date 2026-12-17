<script setup lang="ts">
import { NTag } from "naive-ui";
import { Sparkles } from "@lucide/vue";
import type { CandidateDto, StockDetailDto } from "./contract";
import { cn } from "./labels";

defineProps<{ item: CandidateDto | StockDetailDto }>();
</script>

<template>
  <div class="bento-inner flex flex-col gap-1.5 text-[13px]">
    <div>
      <span class="muted-text font-semibold mr-2">关注</span>
      <span>{{ item.plainWhyFocus }}</span>
    </div>
    <div>
      <span class="muted-text font-semibold mr-2">风险</span>
      <span>{{ item.plainRiskTips }}</span>
    </div>
    <div>
      <span class="muted-text font-semibold mr-2">计划</span>
      <span>{{ item.plainTomorrowPlan }}</span>
    </div>
    <div class="pt-1">
      <NTag
        size="tiny"
        :bordered="false"
        :type="item.summarySource === 'LLM' ? 'info' : 'warning'"
      >
        <template #icon><Sparkles :size="11" /></template>
        {{ cn(item.summarySource) }}
      </NTag>
    </div>
  </div>
</template>
