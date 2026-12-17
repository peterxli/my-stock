<script setup lang="ts">
import { chartEvents } from "./chartEvents";
import { computed, ref, watchEffect } from "vue";
import { init, use } from "echarts/core";
import { LineChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  TooltipComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { NEmpty } from "naive-ui";
import { useDesk } from "./api";
import { tone } from "./labels";
import { performanceOptions, type PerformanceData } from "./performance";

use([
  LineChart,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  CanvasRenderer,
]);

const props = defineProps<{ data: PerformanceData }>();
const desk = useDesk();
const el = ref<HTMLDivElement>();

const metrics = computed(() => {
  const d = props.data;
  return [
    ...("totalAssets" in d
      ? [{ label: "总资产（元）", value: d.totalAssets }]
      : []),
    {
      label: "累计收益率",
      value: d.totalReturnPct,
      pct: true,
      color: tone(d.totalReturnPct),
    },
    ...("equityCurve" in d
      ? [
          {
            label: "年化收益率",
            value: d.annualReturnPct,
            pct: true,
            color: tone(d.annualReturnPct),
          },
        ]
      : []),
    { label: "胜率", value: d.winRatePct, pct: true },
    { label: "盈亏比", value: d.profitLossRatio },
    { label: "最大回撤", value: d.maxDrawdownPct, pct: true },
    "totalClosedTrades" in d
      ? { label: "平仓数", value: d.totalClosedTrades }
      : { label: "总交易笔数", value: d.totalTrades },
  ];
});

watchEffect(
  (cancel) => {
    if (!el.value) return;
    const chart = init(el.value);
    chart.setOption(performanceOptions(props.data, desk.dark));
    cancel(chartEvents(el.value, chart));
  },
  { flush: "post" },
);
</script>

<template>
  <div class="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6 mb-5 num">
    <div v-for="m in metrics" :key="m.label" class="bento-inner">
      <span class="metric-label">{{ m.label }}</span>
      <span
        class="metric-value"
        :class="m.color === 'muted' ? '' : m.color"
      >
        {{ m.value == null ? "—" : m.value + (m.pct ? "%" : "") }}
      </span>
    </div>
  </div>

  <div
    v-if="'navCurve' in data ? data.navCurve.length : data.equityCurve.length"
    ref="el"
    :style="{ height: 'navCurve' in data ? '290px' : '410px', width: '100%' }"
    role="img"
    :aria-label="
      'navCurve' in data
        ? '模拟仓、实盘与沪深300累计收益率'
        : '策略与沪深300净值及回撤'
    "
  ></div>
  <NEmpty v-else description="暂无曲线数据" size="small" />
</template>
