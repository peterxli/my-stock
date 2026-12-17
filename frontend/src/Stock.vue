<script setup lang="ts">
import { ref, watchEffect } from "vue";
import { useRoute } from "vue-router";
import { use, init } from "echarts/core";
import { CandlestickChart, LineChart, BarChart } from "echarts/charts";
import {
  GridComponent,
  TooltipComponent,
  MarkAreaComponent,
  MarkLineComponent,
  LegendComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { NButton, NSelect, NTag, NEmpty } from "naive-ui";
import {
  ChartCandlestick,
  Plus,
  ShieldCheck,
  Sparkles,
  Radio,
} from "@lucide/vue";
import { api, resource, useDesk } from "./api";
import { cn, tone, signed } from "./labels";
import { chartEvents } from "./chartEvents";
import { options } from "./chart";
import State from "./State.vue";
import Summary from "./Summary.vue";
import Checks from "./Checks.vue";
import RadarStockCheckup from "./radar/RadarStockCheckup.vue";

use([
  CandlestickChart,
  LineChart,
  BarChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  MarkLineComponent,
  MarkAreaComponent,
  CanvasRenderer,
]);

const desk = useDesk();
const route = useRoute();
const bars = ref<60 | 120>(120);
const el = ref<HTMLDivElement>();

const barOptions = [
  { label: "60 日", value: 60 },
  { label: "120 日", value: 120 },
];

const {
  data: s,
  loading,
  error,
  retry,
} = resource(() =>
  api("getStockDetail", { code: String(route.params.code), bars: bars.value }),
);

watchEffect((cancel) => {
  const node = el.value;
  const stock = s.value;
  if (!node || !stock?.bars.length) return;
  const chart = init(node);
  chart.setOption(options(stock, desk.dark));
  cancel(chartEvents(node, chart));
});
</script>

<template>
  <State :loading="loading" :error="error" :retry="retry" />

  <template v-if="s">
    <section class="bento-card">
      <div class="row justify-between mb-3">
        <div class="row">
          <ChartCandlestick :size="19" class="brand-text" />
          <h2 class="m-0 text-[18px] font-bold">{{ s.name }}</h2>
          <span class="muted-text num">{{ s.code }}</span>
          <NTag size="small" :bordered="false">
            {{ cn(s.board) }} · {{ s.sectorName }}
          </NTag>
          <span class="font-bold text-[18px] num" :class="tone(s.dayChangePct)">
            {{ s.latestPrice ?? "—" }}
            <span class="text-[14px] ml-1">{{
              signed(s.dayChangePct, "%")
            }}</span>
          </span>
        </div>

        <div class="row">
          <NSelect
            v-model:value="bars"
            :options="barOptions"
            size="small"
            style="width: 100px"
            aria-label="交易日数"
          />
          <NButton size="small" type="primary" @click="desk.book(s)">
            <template #icon><Plus :size="14" /></template>
            已买入 · 5 秒记账
          </NButton>
        </div>
      </div>

      <div
        v-if="s.bars.length"
        ref="el"
        class="chart"
        aria-label="日 K、成交量与预测通道"
      ></div>
      <NEmpty v-else description="暂无日 K 数据" />

      <div class="row mt-3 pt-3 border-t border-[var(--line)] num">
        <NTag size="small" type="info" :bordered="false">
          {{
            s.kronosPoints.length
              ? "Kronos 中位虚线 · 阴影为预测区间"
              : "预测暂缺"
          }}
        </NTag>
        <span class="font-semibold">
          低吸 {{ s.buyLow ?? "—" }} ~ {{ s.buyHigh ?? "—" }}
        </span>
        <NTag size="small" type="error" :bordered="false">
          止损 {{ s.stopLossPrice ?? "—" }}
        </NTag>
        <NTag size="small" type="warning" :bordered="false">
          目标 {{ s.targetPrice ?? "—" }}
        </NTag>
        <span class="font-semibold brand-text">
          盈亏比 {{ s.rrRatio ?? "—" }}
        </span>
      </div>
    </section>

    <div class="bento-grid mt-4">
      <article class="bento-card flex flex-col gap-3">
        <div class="row">
          <ShieldCheck :size="17" class="brand-text" />
          <h3 class="m-0 text-[15px] font-bold">排雷体检</h3>
        </div>
        <Checks :rules="s.l1Checks" />
      </article>

      <article class="bento-card flex flex-col gap-3">
        <div class="row">
          <Sparkles :size="17" class="brand-text" />
          <h3 class="m-0 text-[15px] font-bold">估值与计划</h3>
        </div>
        <p class="m-0 text-[13px] leading-relaxed">{{ s.valuationSummary }}</p>
        <Summary :item="s" />
      </article>

      <article class="bento-card flex flex-col gap-3">
        <div class="row">
          <Radio :size="17" class="brand-text" />
          <h3 class="m-0 text-[15px] font-bold">公告与快讯</h3>
        </div>
        <NEmpty v-if="!s.newsList.length" description="暂无公告" size="small" />
        <div
          v-for="n in s.newsList"
          :key="n.id || n.title + n.publishedAt"
          class="bento-inner flex flex-col gap-1"
        >
          <div class="row justify-between">
            <NTag
              size="tiny"
              :bordered="false"
              :type="
                n.sentiment === 'POSITIVE'
                  ? 'error'
                  : n.sentiment === 'NEGATIVE'
                    ? 'success'
                    : 'default'
              "
            >
              {{ cn(n.sentiment) }}
            </NTag>
            <span class="muted-text num text-[11px]">{{ n.publishedAt }}</span>
          </div>
          <div class="font-semibold text-[13px]">{{ n.title }}</div>
          <div class="muted-text text-[12px]">
            一句话解读 · {{ n.plainInterpretation }}
          </div>
        </div>
      </article>
    </div>

    <!-- V2.0 非侵入联动：行业风向与暗雷体检 Bento 卡片 -->
    <RadarStockCheckup :code="String(route.params.code)" />
  </template>
</template>
