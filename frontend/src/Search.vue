<script setup lang="ts">
import { ref, watch } from "vue";
import { api } from "./api";
import type { StockSearchItemDto } from "./contract";
import { cn } from "./labels";
const emit = defineEmits<{ pick: [StockSearchItemDto]; typing: [] }>();
const q = ref(""),
  rows = ref<StockSearchItemDto[]>([]),
  msg = ref("");
function select(item?: StockSearchItemDto) {
  if (!item) return;
  emit("pick", item);
  q.value = "";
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
        rows.value = r;
        msg.value = r.length ? "" : "未找到股票";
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
  <div>
    <input
      aria-label="股票联想"
      placeholder="代码 / 名称 / 拼音首字母"
      v-model="q"
      @input="emit('typing')"
      @keydown.enter.prevent="select(rows[0])"
    /><small>{{ msg }}</small>
    <div class="results">
      <button type="button" v-for="s in rows" :key="s.code" @click="select(s)">
        {{ s.name }} {{ s.code }} · {{ cn(s.board) }}
      </button>
    </div>
  </div>
</template>
