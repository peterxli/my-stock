<script setup lang="ts">
import { ref, watch } from "vue";
import { api, download, useDesk } from "./api";
import { listing } from "./list";
import { cn, signed, tone } from "./labels";
import Pager from "./Pager.vue";
import State from "./State.vue";
const props = defineProps<{ runId: number }>(),
  desk = useDesk();
const pnlFilter = ref<"ALL" | "PROFIT" | "LOSS">("ALL");
watch(pnlFilter, () => (page.value = 1), { flush: "sync" });
const { data, page, size, pages, loading, error, retry } = listing({}, (q) =>
  api("listBacktestTrades", {
    ...q,
    runId: props.runId,
    pnlFilter: pnlFilter.value,
  }),
);
function exportTrades() {
  desk.act(async () =>
    download(
      await api("exportBacktestTrades", {
        runId: props.runId,
        pnlFilter: pnlFilter.value,
      }),
      "回测交割",
    ),
  );
}
</script>
<template>
  <section class="panel">
    <div class="row mb-4">
      <h3>逐笔复盘</h3>
      <select aria-label="回测盈亏" v-model="pnlFilter">
        <option v-for="k in ['ALL', 'PROFIT', 'LOSS']" :value="k">
          {{ cn(k) }}
        </option></select
      ><button :disabled="desk.busy" @click="exportTrades">导出 Excel</button>
    </div>
    <State :loading :error :retry />
    <template v-if="data && !loading && !error">
      <p v-if="!data.total">该条件下暂无交易</p>
      <div
        class="line grid grid-cols-2 lg:grid-cols-5 gap-2 pb-3"
        v-for="t in data.items"
        :key="t.id"
      >
        <div>
          <b>{{ t.name }} {{ t.code }}</b
          ><small>{{ t.shares }} 股</small>
        </div>
        <div>
          买入 {{ t.buyPrice }}<small>{{ t.buyDate }}</small>
        </div>
        <div>
          卖出 {{ t.sellPrice }}<small>{{ t.sellDate }}</small>
        </div>
        <div>
          {{ cn(t.sellReason) }}<small>税费 {{ t.totalFee }}</small>
        </div>
        <div>
          净盈亏 <b :class="tone(t.netPnl)">{{ signed(t.netPnl) }}</b><small
            :class="tone(t.returnPct)"
            >{{ signed(t.returnPct, "%") }}</small
          >
        </div>
      </div>
      <Pager
        v-model:page="page"
        v-model:size="size"
        :pages
        :total="data.total"
      />
    </template>
  </section>
</template>
