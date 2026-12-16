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
import { api, resource, useDesk } from "./api";
import { cn, tone, signed } from "./labels";
import { chartEvents } from "./chartEvents";
import { options } from "./chart";
import State from "./State.vue";
import Summary from "./Summary.vue";
import Checks from "./Checks.vue";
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
const desk = useDesk(),
  route = useRoute(),
  bars = ref<60 | 120>(120),
  el = ref<HTMLDivElement>();
const {
  data: s,
  loading,
  error,
  retry,
} = resource(() =>
  api("getStockDetail", { code: String(route.params.code), bars: bars.value }),
);
watchEffect((cancel) => {
  const node = el.value,
    stock = s.value;
  if (!node || !stock?.bars.length) return;
  const chart = init(node);
  chart.setOption(options(stock, desk.dark));
  cancel(chartEvents(node, chart));
});
</script>
<template>
  <State :loading :error :retry />
  <template v-if="s"
    ><section class="panel">
      <div class="row">
        <h3>{{ s.name }} {{ s.code }}</h3>
        <small>{{ cn(s.board) }} · {{ s.sectorName }}</small
        ><b :class="tone(s.dayChangePct)"
          >{{ s.latestPrice ?? "—" }} {{ signed(s.dayChangePct, "%") }}</b
        ><select class="ml-auto" aria-label="交易日数" v-model="bars">
          <option :value="60">60 日</option>
          <option :value="120">120 日</option></select
        ><button class="primary" @click="desk.book(s)">
          已买入 · 5 秒记账
        </button>
      </div>
      <div
        v-if="s.bars.length"
        ref="el"
        class="chart"
        aria-label="日 K、成交量与预测通道"
      ></div>
      <p v-else>暂无日 K 数据</p>
      <div class="row">
        <span class="tag BLUE">{{
          s.kronosPoints.length
            ? "Kronos 中位虚线 · 阴影为预测区间"
            : "预测暂缺"
        }}</span><b>低吸 {{ s.buyLow ?? "—" }}~{{ s.buyHigh ?? "—" }}</b
        ><b class="tag RED">止损 {{ s.stopLossPrice ?? "—" }}</b
        ><b class="tag ORANGE">目标 {{ s.targetPrice ?? "—" }}</b
        >盈亏比 {{ s.rrRatio ?? "—" }}
      </div>
    </section>
    <div class="cards mt-4">
      <article>
        <h3>排雷体检</h3>
        <Checks :rules="s.l1Checks" />
      </article>
      <article>
        <h3>估值与计划</h3>
        {{ s.valuationSummary }}<Summary :item="s" />
      </article>
      <article>
        <h3>公告与快讯</h3>
        <p v-if="!s.newsList.length">暂无公告</p>
        <div class="line pb-3" v-for="n in s.newsList">
          <small>{{ n.publishedAt }}</small><b
            :class="
              n.sentiment === 'POSITIVE'
                ? 'up'
                : n.sentiment === 'NEGATIVE'
                  ? 'down'
                  : 'muted'
            "
            >{{ cn(n.sentiment) }}</b
          >
          {{ n.title }}
          <p>一句话解读 · {{ n.plainInterpretation }}</p>
        </div>
      </article>
    </div></template
  >
</template>
