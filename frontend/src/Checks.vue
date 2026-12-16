<script setup lang="ts">
import type { L1CheckRuleItem } from "./contract";
defineProps<{ rules: L1CheckRuleItem[] }>();
</script>
<template>
  <p v-if="!rules.length">暂无排雷记录</p>
  <p v-for="r in rules" :key="r.ruleKey">
    <span :class="['tag', r.passed ? 'GREEN' : 'RED']">{{
      r.passed ? "通过" : "剔除"
    }}</span>
    <b>{{ r.label }}</b> {{ r.detail }}
  </p>
</template>
