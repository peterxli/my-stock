<script setup lang="ts">
import { ref, watch } from "vue";
import { NButton, NEmpty, NSelect, NTag } from "naive-ui";
import { Download } from "@lucide/vue";
import { api, download, useDesk } from "./api";
import { listing } from "./list";
import {
  cn,
  pickStyleLabel,
  signed,
  temperature,
  tempTagType,
  tone,
} from "./labels";
import type { BacktestTradeDto } from "./contract";
import Pager from "./Pager.vue";
import State from "./State.vue";

const props = defineProps<{ runId: number }>();
const desk = useDesk();
const pnlFilter = ref<"ALL" | "PROFIT" | "LOSS">("ALL");

const pnlOptions = [
  { label: cn("ALL"), value: "ALL" },
  { label: cn("PROFIT"), value: "PROFIT" },
  { label: cn("LOSS"), value: "LOSS" },
];

watch(pnlFilter, () => (page.value = 1), { flush: "sync" });

const { data, page, size, pages, loading, error, retry } =
  listing<BacktestTradeDto>({}, (q) =>
    api("listBacktestTrades", {
      page: Number(q.page),
      pageSize: Number(q.pageSize) as 50 | 200,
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
  <section class="bento-card">
    <div class="row justify-between mb-4">
      <div class="row">
        <h3 class="m-0 text-[16px] font-bold">逐笔复盘</h3>
        <NSelect
          v-model:value="pnlFilter"
          :options="pnlOptions"
          size="small"
          style="width: 115px"
          aria-label="回测盈亏"
        />
      </div>
      <NButton size="small" :disabled="desk.busy" @click="exportTrades">
        <template #icon><Download :size="13" /></template>
        导出 Excel
      </NButton>
    </div>

    <State :loading="loading" :error="error" :retry="retry" />

    <template v-if="data && !loading && !error">
      <NEmpty v-if="!data.total" description="该条件下暂无交易" size="small" />
      <div v-else class="flex flex-col gap-2.5">
        <div
          v-for="t in data.items"
          :key="t.id"
          class="bento-inner grid grid-cols-2 lg:grid-cols-6 gap-2 num"
        >
          <div>
            <div class="font-bold">{{ t.name }} {{ t.code }}</div>
            <div class="row gap-1 mt-0.5">
              <NTag
                v-if="t.pickStyle"
                size="tiny"
                round
                :bordered="false"
                :class="
                  t.pickStyle === 'LURK'
                    ? 'pick-tag-lurk'
                    : t.pickStyle === 'BREAKOUT'
                      ? 'pick-tag-breakout'
                      : ''
                "
              >
                {{ pickStyleLabel(t.pickStyle) }}
              </NTag>
              <NTag
                v-if="t.entryTempLevel"
                size="tiny"
                :bordered="false"
                :type="tempTagType(t.entryTempLevel)"
              >
                {{ temperature[t.entryTempLevel] }}
              </NTag>
            </div>
          </div>
          <div>
            <div>买入 {{ t.buyPrice }}</div>
            <div class="muted-text">{{ t.buyDate }} · {{ t.shares }} 股</div>
          </div>
          <div>
            <div>卖出 {{ t.sellPrice }}</div>
            <div class="muted-text">{{ t.sellDate }}</div>
          </div>
          <div>
            <div>动态止损 {{ t.stopLossPrice ?? "—" }}</div>
            <div class="muted-text">税费 {{ t.totalFee }}</div>
          </div>
          <div>
            <div>{{ cn(t.sellReason) }}</div>
          </div>
          <div>
            <div>
              净盈亏
              <span class="font-bold" :class="tone(t.netPnl)">{{
                signed(t.netPnl)
              }}</span>
            </div>
            <div class="muted-text" :class="tone(t.returnPct)">
              {{ signed(t.returnPct, "%") }}
            </div>
          </div>
        </div>
      </div>

      <Pager
        v-model:page="page"
        v-model:size="size"
        :pages="pages"
        :total="data.total"
      />
    </template>
  </section>
</template>
