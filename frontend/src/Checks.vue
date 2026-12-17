<script setup lang="ts">
import { NTag, NEmpty } from "naive-ui";
import { CheckCircle2, XCircle } from "@lucide/vue";
import type { L1CheckRuleItem } from "./contract";

defineProps<{ rules: L1CheckRuleItem[] }>();
</script>

<template>
  <NEmpty v-if="!rules.length" description="暂无排雷记录" size="small" />
  <div v-else class="flex flex-col gap-2">
    <div
      v-for="r in rules"
      :key="r.ruleKey"
      class="bento-inner flex items-start gap-2.5"
    >
      <NTag
        size="small"
        :type="r.passed ? 'success' : 'error'"
        :bordered="false"
        class="shrink-0"
      >
        <template #icon>
          <CheckCircle2 v-if="r.passed" :size="13" />
          <XCircle v-else :size="13" />
        </template>
        {{ r.passed ? "通过" : "剔除" }}
      </NTag>
      <div class="min-w-0">
        <span class="font-semibold text-[13px] mr-1.5">{{ r.label }}</span>
        <span class="muted-text">{{ r.detail }}</span>
      </div>
    </div>
  </div>
</template>
