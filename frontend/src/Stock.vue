<script setup lang="ts">
import { computed, ref, watchEffect } from "vue";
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
import {
  NAlert,
  NButton,
  NEmpty,
  NSelect,
  NTag,
  NTooltip,
} from "naive-ui";
import {
  AlertTriangle,
  ChartCandlestick,
  FileText,
  Gavel,
  Plus,
  Radio,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Sprout,
  Zap,
} from "@lucide/vue";
import { api, resource, useDesk } from "./api";
import {
  cn,
  pickStyleLabel,
  signed,
  stageStatusLabel,
  stageStatusTagType,
  tone,
} from "./labels";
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

const archive = computed(() => s.value?.aiCommitteeArchive ?? null);

const stopTooltip = computed(
  () =>
    s.value?.stopAnchorSource ||
    "动态止损价自动取近期技术支撑位与 Kronos P20 下轨的较优锚点，并约束在 3.0%–8.0% 安全走廊内",
);

const targetTooltip = computed(
  () =>
    s.value?.targetFormulaNote ||
    "低位潜伏型以 Kronos P50 中位路径评估稳健空间；强势突破型融合 P50 与 P80 乐观上轨评估右侧爆发空间",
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
          <NTag
            v-if="s.pickStyle"
            size="small"
            round
            :bordered="false"
            :class="
              s.pickStyle === 'LURK'
                ? 'pick-tag-lurk'
                : s.pickStyle === 'BREAKOUT'
                  ? 'pick-tag-breakout'
                  : ''
            "
          >
            <template #icon>
              <Sprout v-if="s.pickStyle === 'LURK'" :size="12" />
              <Zap v-else-if="s.pickStyle === 'BREAKOUT'" :size="12" />
            </template>
            {{ pickStyleLabel(s.pickStyle) }}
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

      <div class="row mt-3 pt-3 border-t border-[var(--line)] num gap-2.5">
        <NTag size="small" type="info" :bordered="false">
          {{
            s.kronosPoints.length
              ? "Kronos 中位虚线 · 阴影为 P20–P80 预测通道"
              : "预测暂缺"
          }}
        </NTag>

        <span class="font-semibold">
          {{ s.pickStyle === "BREAKOUT" ? "突破确认区间" : "低吸区间" }}
          {{ s.buyLow ?? "—" }} ~ {{ s.buyHigh ?? "—" }}
        </span>

        <NTooltip trigger="hover">
          <template #trigger>
            <NTag size="small" type="error" :bordered="false" class="cursor-help">
              动态支撑止损 {{ s.stopLossPrice ?? "—" }}
            </NTag>
          </template>
          {{ stopTooltip }}
        </NTooltip>

        <NTooltip trigger="hover">
          <template #trigger>
            <NTag
              size="small"
              type="warning"
              :bordered="false"
              class="cursor-help"
            >
              {{
                s.pickStyle === "BREAKOUT"
                  ? "融合有效目标"
                  : "稳健有效目标"
              }}
              {{ s.targetPrice ?? "—" }}
            </NTag>
          </template>
          {{ targetTooltip }}
        </NTooltip>

        <span class="font-semibold brand-text">
          动态盈亏比 {{ s.rrRatio ?? "—" }}
        </span>
      </div>

      <div
        v-if="
          s.stopAnchorSource ||
          s.targetFormulaNote ||
          s.kronosP20 ||
          s.kronosP50 ||
          s.kronosP80 ||
          s.techSupportPrice
        "
        class="bento-inner mt-3 flex flex-col gap-1.5 text-[12px] num"
      >
        <div
          v-if="
            s.techSupportPrice || s.kronosP20 || s.kronosP50 || s.kronosP80
          "
          class="row gap-3"
        >
          <span v-if="s.techSupportPrice">
            技术支撑位 <strong>{{ s.techSupportPrice }}</strong>
          </span>
          <span v-if="s.kronosP20">
            Kronos 风险下轨 <strong>{{ s.kronosP20 }}</strong>
          </span>
          <span v-if="s.kronosP50">
            Kronos 中位目标 <strong>{{ s.kronosP50 }}</strong>
          </span>
          <span v-if="s.kronosP80">
            Kronos 乐观上轨 <strong>{{ s.kronosP80 }}</strong>
          </span>
        </div>
        <div v-if="s.stopAnchorSource" class="muted-text">
          止损锚点说明：{{ s.stopAnchorSource }}
        </div>
        <div v-if="s.targetFormulaNote" class="muted-text">
          有效目标说明：{{ s.targetFormulaNote }}
        </div>
      </div>
    </section>

    <!-- V3.0 新增只读：AI 投委会终审档案卡片 -->
    <section class="bento-card mt-4 flex flex-col gap-3 v3-ai-dossier">
      <div class="row justify-between">
        <div class="row gap-2">
          <Gavel :size="18" class="brand-text" />
          <h3 class="m-0 text-[16px] font-bold">AI 投委会终审档案</h3>
          <NTag v-if="archive" size="small" :bordered="false" class="num">
            {{ archive.tradeDate }} · 轮次 #{{ archive.runId }}
          </NTag>
        </div>

        <div v-if="archive" class="row gap-1.5">
          <NTag
            size="small"
            :bordered="false"
            :type="stageStatusTagType(archive.stageStatus)"
          >
            {{ stageStatusLabel(archive.stageStatus) }}
          </NTag>
          <NTag
            size="small"
            round
            :bordered="false"
            :class="
              archive.finalStyle === 'LURK'
                ? 'pick-tag-lurk'
                : archive.finalStyle === 'BREAKOUT'
                  ? 'pick-tag-breakout'
                  : ''
            "
          >
            终审风格：{{ pickStyleLabel(archive.finalStyle) }}
          </NTag>
          <NTag
            v-if="archive.initialStyle !== archive.finalStyle"
            size="tiny"
            :bordered="false"
          >
            初筛：{{ pickStyleLabel(archive.initialStyle) }}
          </NTag>
        </div>
      </div>

      <NEmpty
        v-if="!archive"
        size="small"
        description="该股未进入最近一轮 V3.0 宽网 35 强审评池，暂无 AI 投委会终审档案"
      />

      <template v-else>
        <NAlert v-if="archive.aiVeto" type="error">
          <div class="row gap-2">
            <ShieldAlert :size="16" class="shrink-0" />
            <span>
              AI 终审一票否决：{{ archive.aiVetoReason || archive.stageReason }}
            </span>
          </div>
        </NAlert>

        <NAlert v-if="archive.noticeMissing" type="warning" :bordered="false">
          <div class="row gap-2">
            <AlertTriangle :size="15" class="shrink-0" />
            <span>近期公告暂缺，下单前请核对</span>
          </div>
        </NAlert>

        <div class="grid grid-cols-2 md:grid-cols-4 gap-2.5 num">
          <div class="bento-inner">
            <span class="metric-label">量化赛道分</span>
            <span class="metric-value">{{ Number(archive.sTrack).toFixed(1) }}</span>
          </div>
          <div class="bento-inner">
            <span class="metric-label">Kronos 空间分</span>
            <span class="metric-value">{{ Number(archive.sKronos).toFixed(1) }}</span>
          </div>
          <div class="bento-inner">
            <span class="metric-label">AI 置信度分</span>
            <span class="metric-value">
              {{
                archive.sAi == null ? "规则降级" : Number(archive.sAi).toFixed(1)
              }}
            </span>
          </div>
          <div class="bento-inner">
            <span class="metric-label">综合终局分</span>
            <span class="metric-value brand-text">{{
              Number(archive.sFinal).toFixed(1)
            }}</span>
          </div>
        </div>

        <div class="bento-inner flex flex-col gap-2 text-[13px] leading-relaxed">
          <div>
            <span class="font-semibold brand-text mr-2">核心入选逻辑</span>
            <span>{{ archive.aiCoreLogic || "—" }}</span>
          </div>
          <div>
            <span class="font-semibold warn-text mr-2">风险与暗雷排查</span>
            <span>{{ archive.aiRiskAudit || "—" }}</span>
          </div>
          <div v-if="archive.stageReason">
            <span class="font-semibold muted-text mr-2">流转审评结论</span>
            <span>{{ archive.stageReason }}</span>
          </div>
          <div v-if="archive.preliminaryReason">
            <span class="font-semibold muted-text mr-2">AI 初审意见</span>
            <span>{{ archive.preliminaryReason }}</span>
          </div>
          <div v-if="archive.catalystSummary">
            <span class="font-semibold muted-text mr-2">关联 V2.0 催化</span>
            <span>{{ archive.catalystSummary }}</span>
          </div>
        </div>

        <div class="bento-inner flex flex-col gap-2">
          <div class="row gap-1.5">
            <FileText :size="15" class="brand-text" />
            <span class="font-semibold text-[13px]">
              近 30 天精读关键公告标题摘要
            </span>
          </div>
          <div
            v-if="!archive.noticeTitles?.length"
            class="muted-text text-[12px]"
          >
            {{
              archive.noticeMissing
                ? "近期公告暂缺，下单前请核对"
                : "近 30 天无重大异常公告"
            }}
          </div>
          <ul
            v-else
            class="m-0 pl-4 flex flex-col gap-1 text-[13px] leading-snug"
          >
            <li v-for="(title, idx) in archive.noticeTitles" :key="idx">
              {{ title }}
            </li>
          </ul>
        </div>
      </template>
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
