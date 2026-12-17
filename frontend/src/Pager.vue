<script setup lang="ts">
import { computed } from "vue";
import { NPagination } from "naive-ui";

const page = defineModel<number>("page", { required: true });
const size = defineModel<50 | 200>("size", { required: true });
const props = defineProps<{ pages?: number; total?: number; visible?: number }>();

const safeTotal = computed(() => Math.max(0, Number(props.total ?? 0)));
const pageCount = computed(() =>
  Math.max(1, props.pages ?? Math.ceil(safeTotal.value / size.value)),
);
</script>

<template>
  <div class="row justify-between mt-4 pt-3 border-t border-[var(--line)] pager">
    <span v-if="visible != null" class="muted-text num">
      本页共 {{ visible }} 条<span v-if="pageCount > 1">
        · 含观察股检索总数 {{ safeTotal }}</span
      >
    </span>
    <span v-else class="muted-text num">共 {{ safeTotal }} 条</span>

    <NPagination
      v-model:page="page"
      :page-size="size"
      :item-count="safeTotal"
      :page-sizes="[50, 200]"
      show-size-picker
      show-quick-jumper
      size="small"
      @update:page-size="(v: number) => (size = v === 200 ? 200 : 50)"
    />
  </div>
</template>
