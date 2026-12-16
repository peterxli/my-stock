<script setup lang="ts">
import type { CandidateDto, StockDetailDto } from "./contract";
import { cn } from "./labels";
defineProps<{ item: CandidateDto | StockDetailDto }>();
</script>
<template>
  <div class="summary">
    <p><b>关注</b>{{ item.plainWhyFocus }}</p>
    <p><b>风险</b>{{ item.plainRiskTips }}</p>
    <p><b>计划</b>{{ item.plainTomorrowPlan }}</p>
    <small>{{ cn(item.summarySource) }}</small>
  </div>
</template>
