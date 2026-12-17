<script setup lang="ts">
import { ref, watch } from "vue";
import { NInput, NButton, NTag } from "naive-ui";
import { Search as SearchIcon } from "@lucide/vue";
import { api } from "./api";
import type { StockSearchItemDto } from "./contract";
import { cn } from "./labels";

const emit = defineEmits<{ pick: [StockSearchItemDto]; typing: [] }>();
const q = ref("");
const rows = ref<StockSearchItemDto[]>([]);
const msg = ref("");

function select(item?: StockSearchItemDto) {
  if (!item) return;
  emit("pick", item);
  q.value = "";
  rows.value = [];
  msg.value = "";
}

function onInput(val: string) {
  q.value = val;
  emit("typing");
}

watch(q, (v, _, cancel) => {
  rows.value = [];
  msg.value = "";
  if (!v.trim()) return;
  let active = true;
  msg.value = "查询中…";
  const timer = setTimeout(async () => {
    try {
      const r = await api("searchStocks", { q: v.trim() });
      if (active) {
        rows.value = Array.isArray(r) ? r : (r as unknown as { items?: StockSearchItemDto[] })?.items ?? [];
        msg.value = rows.value.length ? "" : "未找到股票";
      }
    } catch {
      if (active) msg.value = "检索失败，请重新输入";
    }
  }, 220);
  cancel(() => {
    active = false;
    clearTimeout(timer);
  });
});
</script>

<template>
  <div class="search-box">
    <NInput
      :value="q"
      placeholder="代码 / 名称 / 拼音首字母"
      clearable
      :input-props="{ 'aria-label': '股票联想' }"
      @update:value="onInput"
      @keydown.enter.prevent="select(rows[0])"
    >
      <template #prefix>
        <SearchIcon :size="15" class="muted-text" />
      </template>
    </NInput>
    <div v-if="msg" class="muted-text mt-1">{{ msg }}</div>
    <div v-if="rows.length" class="results mt-2 flex flex-col gap-1 max-h-44 overflow-auto">
      <NButton
        v-for="s in rows"
        :key="s.code"
        size="small"
        quaternary
        class="!justify-start text-left"
        @click="select(s)"
      >
        <span class="font-semibold">{{ s.name }}</span>
        <span class="muted-text num ml-1">{{ s.code }}</span>
        <NTag size="tiny" class="ml-2" :bordered="false">{{ cn(s.board) }}</NTag>
      </NButton>
    </div>
  </div>
</template>
