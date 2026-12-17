<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  NAlert,
  NButton,
  NEmpty,
  NModal,
  NSelect,
  NTag,
} from "naive-ui";
import {
  Activity,
  Download,
  Info,
  RotateCcw,
  Sprout,
  Zap,
} from "@lucide/vue";
import { api, date, download, resource, useDesk, v3Api } from "./api";
import { listing } from "./list";
import {
  cn,
  paperMatchActionLabel,
  paperMatchActionTagType,
  pickStyleLabel,
  signed,
  temperature,
  tempTagType,
  tone,
} from "./labels";
import type { PaperTradeDto, StyleMetricDto } from "./contract";
import Pager from "./Pager.vue";
import Performance from "./Performance.vue";
import State from "./State.vue";

const desk = useDesk();
const resetModal = ref(false);
const styleFilter = ref<"ALL" | "LURK" | "BREAKOUT">("ALL");

const styleOptions = [
  { label: "全部风格", value: "ALL" },
  { label: "低位潜伏", value: "LURK" },
  { label: "强势突破", value: "BREAKOUT" },
];

const overview = resource(() => api("getPaperOverview"));
const account = overview.data;

const { data, page, size, pages, loading, error, retry } =
  listing<PaperTradeDto>({}, (q) =>
    api("listPaperTrades", {
      pickStyle: styleFilter.value === "ALL" ? undefined : styleFilter.value,
      page: Number(q.page),
      pageSize: Number(q.pageSize) as 50 | 200,
    }),
  );

watch(
  styleFilter,
  () => {
    page.value = 1;
    retry();
  },
  { flush: "sync" },
);

const styleCards = computed<
  { key: "LURK" | "BREAKOUT"; label: string; stat: StyleMetricDto | null }[]
>(() => [
  {
    key: "LURK",
    label: "低位潜伏",
    stat: account.value?.styleStats?.lurk ?? null,
  },
  {
    key: "BREAKOUT",
    label: "强势突破",
    stat: account.value?.styleStats?.breakout ?? null,
  },
]);

const recentLogs = computed(() => account.value?.recentMatchLogs ?? []);

function confirmReset() {
  resetModal.value = false;
  desk.act(async () => {
    account.value = await api("resetPaperAccount", {
      body: { confirmed: true },
    });
    data.value = undefined;
    page.value = 1;
    retry();
    overview.retry();
    return "模拟仓已重置为 100,000 元起点";
  });
}

function exportTrades() {
  desk.act(async () =>
    download(
      await v3Api.exportPaperTrades(
        styleFilter.value === "ALL" ? undefined : { pickStyle: styleFilter.value },
      ),
      "10万模拟仓交割单",
    ),
  );
}
</script>

<template>
  <State
    :loading="overview.loading.value"
    :error="overview.error.value"
    :retry="overview.retry"
  />

  <template v-if="account">
    <!-- V3.0 温和重置引导条 -->
    <NAlert
      v-if="account.showV3ResetHint"
      type="info"
      class="mb-4 v3-paper-reset-hint"
    >
      <div class="row justify-between gap-2">
        <div class="row gap-2">
          <Info :size="15" class="shrink-0" />
          <span>
            10 万模拟仓已升级由 V3.0 双风格选股引擎驱动，既有模拟持仓平滑保留；如需开启纯净 V3.0 验钞周期，可按需点击右侧「一键重置 10 万起点」。
          </span>
        </div>
        <NButton
          size="tiny"
          type="primary"
          secondary
          @click="resetModal = true"
        >
          一键重置 10 万起点
        </NButton>
      </div>
    </NAlert>

    <section class="bento-card">
      <div class="row justify-between mb-4">
        <h3 class="m-0 text-[16px] font-bold">收益对照</h3>
        <NButton
          size="small"
          type="error"
          secondary
          :disabled="desk.busy || overview.loading.value"
          @click="resetModal = true"
        >
          <template #icon><RotateCcw :size="13" /></template>
          一键重置 10 万起点
        </NButton>
      </div>
      <Performance :data="account" />

      <!-- V3.0 新增：分风格实战战绩对照双小卡 -->
      <div class="mt-5 pt-4 border-t border-[var(--line)]">
        <h4 class="m-0 mb-3 text-[14px] font-bold">分风格实战战绩对照</h4>
        <div class="bento-grid-2">
          <article
            v-for="card in styleCards"
            :key="card.key"
            class="bento-inner flex flex-col gap-2.5 v3-style-stat-card"
          >
            <div class="row justify-between">
              <NTag
                size="small"
                round
                :bordered="false"
                :class="
                  card.key === 'LURK' ? 'pick-tag-lurk' : 'pick-tag-breakout'
                "
              >
                <template #icon>
                  <Sprout v-if="card.key === 'LURK'" :size="12" />
                  <Zap v-else :size="12" />
                </template>
                {{ card.label }}
              </NTag>
              <span class="muted-text text-[12px] num">
                总成交 {{ card.stat?.totalTrades ?? 0 }} 笔 · 已平仓
                {{ card.stat?.closedTrades ?? 0 }} 笔
              </span>
            </div>

            <div
              v-if="!card.stat || card.stat.closedTrades === 0"
              class="muted-text text-[12px] leading-relaxed"
            >
              「{{ card.label }}」风格暂未产生已平仓交割记录，待自动撮合平仓后自动统计胜率与盈亏比
            </div>

            <div v-else class="grid grid-cols-2 sm:grid-cols-4 gap-2 num">
              <div>
                <span class="metric-label">胜率</span>
                <span class="font-bold text-[15px]">
                  {{
                    card.stat.winRatePct != null
                      ? card.stat.winRatePct + "%"
                      : "—"
                  }}
                </span>
              </div>
              <div>
                <span class="metric-label">盈亏比</span>
                <span class="font-bold text-[15px]">
                  {{ card.stat.profitLossRatio ?? "—" }}
                </span>
              </div>
              <div>
                <span class="metric-label">平均收益</span>
                <span
                  class="font-bold text-[15px]"
                  :class="tone(card.stat.avgReturnPct)"
                >
                  {{ signed(card.stat.avgReturnPct, "%") }}
                </span>
              </div>
              <div>
                <span class="metric-label">累计净盈亏</span>
                <span
                  class="font-bold text-[15px]"
                  :class="tone(card.stat.netPnl)"
                >
                  {{ signed(card.stat.netPnl) }}
                </span>
              </div>
            </div>
          </article>
        </div>
      </div>
    </section>

    <h2 class="section-heading">
      <span>模拟持仓</span>
      <NTag size="small" round :bordered="false" class="num">{{
        account.positions.length
      }}</NTag>
    </h2>

    <div v-if="!account.positions.length" class="bento-card">
      <NEmpty
        :description="
          account.totalClosedTrades
            ? '当前空仓'
            : '10万模拟仓正在等待首个符合 V3.0 双风格买点与温度计纪律的交易信号自动建仓'
        "
      />
    </div>

    <div v-else class="flex flex-col gap-3">
      <article
        v-for="p in account.positions"
        :key="p.code"
        class="bento-card flex flex-col gap-3"
      >
        <div class="row">
          <RouterLink :to="'/stock/' + p.code" class="link-anchor">
            {{ p.name }}
            <span class="num muted-text font-normal">{{ p.code }}</span>
          </RouterLink>
          <NTag
            v-if="p.pickStyle"
            size="tiny"
            round
            :bordered="false"
            :class="
              p.pickStyle === 'LURK'
                ? 'pick-tag-lurk'
                : p.pickStyle === 'BREAKOUT'
                  ? 'pick-tag-breakout'
                  : ''
            "
          >
            {{ pickStyleLabel(p.pickStyle) }}
          </NTag>
          <NTag
            v-if="p.entryTempLevel"
            size="tiny"
            :bordered="false"
            :type="tempTagType(p.entryTempLevel)"
          >
            入选灯色：{{ temperature[p.entryTempLevel] }}
          </NTag>
          <span class="font-bold num">{{ p.totalShares }} 股</span>
          <NTag size="small" :bordered="false" class="num">
            {{ p.buyDate }} 买入 · T+1{{
              p.buyDate === date() ? " 今日冻结" : ""
            }}
          </NTag>
          <NTag
            v-if="p.pendingLimitDownSell"
            size="small"
            type="warning"
            :bordered="false"
          >
            跌停待卖
          </NTag>
        </div>

        <div class="grid grid-cols-2 md:grid-cols-6 gap-2.5 num">
          <div
            v-for="(value, key) in {
              含税成本: p.avgCostInclFee,
              最新价: p.latestPrice,
              浮盈亏: signed(p.unrealizedPnlPct, '%'),
              动态止损价: p.stopLossPrice,
              目标价: p.targetProfitPrice,
              移动止盈线: p.trailingActivated ? p.trailingStopPrice : '未激活',
            }"
            :key="key"
            class="bento-inner"
          >
            <span class="metric-label">{{ key }}</span>
            <span
              class="font-bold text-[15px]"
              :class="key === '浮盈亏' ? tone(p.unrealizedPnlPct) : ''"
            >
              {{ value ?? "—" }}
            </span>
          </div>
        </div>
      </article>
    </div>

    <!-- V3.0 近期撮合与跳空放弃日志区 -->
    <h2 class="section-heading">
      <Activity :size="17" class="brand-text" />
      <span>近期撮合与跳空放弃日志</span>
      <NTag size="small" round :bordered="false" class="num">{{
        recentLogs.length
      }}</NTag>
    </h2>

    <section class="bento-card v3-paper-match-logs">
      <NEmpty
        v-if="!recentLogs.length"
        size="small"
        description="暂无近期自动撮合或跳空放弃日志"
      />
      <div v-else class="flex flex-col gap-2">
        <div
          v-for="log in recentLogs"
          :key="log.id"
          class="bento-inner grid grid-cols-1 lg:grid-cols-12 gap-2 items-center text-[13px] num"
        >
          <div class="lg:col-span-3 row gap-1.5">
            <span class="font-semibold">{{ log.name }}</span>
            <span class="muted-text">{{ log.code }}</span>
            <NTag
              size="tiny"
              round
              :bordered="false"
              :class="
                log.pickStyle === 'LURK' ? 'pick-tag-lurk' : 'pick-tag-breakout'
              "
            >
              {{ pickStyleLabel(log.pickStyle) }}
            </NTag>
          </div>
          <div class="lg:col-span-2">
            <NTag
              size="small"
              :bordered="false"
              :type="paperMatchActionTagType(log.action)"
            >
              {{ paperMatchActionLabel(log.action) }}
            </NTag>
          </div>
          <div class="lg:col-span-3 muted-text text-[12px]">
            <span>{{ log.tradeDate }}</span>
            <span v-if="log.openPrice"> · 开盘 {{ log.openPrice }}</span>
            <span v-if="log.limitPrice"> / 上限 {{ log.limitPrice }}</span>
            <span v-if="log.gapPct" class="up font-semibold">
              （跳空 {{ signed(log.gapPct, "%") }}）
            </span>
          </div>
          <div class="lg:col-span-4 text-[12px]">
            {{ log.reason }}
          </div>
        </div>
      </div>
    </section>
  </template>

  <h2 class="section-heading">自动交割</h2>
  <section class="bento-card">
    <div class="row justify-between mb-3">
      <div class="row gap-2">
        <span class="muted-text text-[12px]">按选股风格筛选</span>
        <NSelect
          v-model:value="styleFilter"
          :options="styleOptions"
          size="small"
          style="width: 135px"
          aria-label="模拟交割风格筛选"
        />
      </div>
      <NButton size="small" :disabled="desk.busy" @click="exportTrades">
        <template #icon><Download :size="13" /></template>
        导出 Excel
      </NButton>
    </div>

    <State :loading="loading" :error="error" :retry="retry" />
    <template v-if="data && !error && !loading">
      <NEmpty v-if="!data.total" description="暂无自动交割" />
      <div v-else class="flex flex-col gap-2.5">
        <div
          v-for="t in data.items"
          :key="t.id"
          class="bento-inner grid gap-2 grid-cols-2 lg:grid-cols-6 num"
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
            <div class="font-medium">
              {{ cn(t.side) }} · {{ cn(t.triggerReason) }}
            </div>
            <div class="muted-text">
              {{ t.tradeDate }} · {{ cn(t.matchMode) }}
            </div>
          </div>
          <div>
            <div>成交 {{ t.price }}</div>
            <div class="muted-text">{{ t.shares }} 股</div>
          </div>
          <div>
            <div>动态止损 {{ t.stopLossPrice ?? "—" }}</div>
            <div class="muted-text">税费 {{ t.totalFee }}</div>
          </div>
          <div>
            <div>金额 {{ t.grossAmount }}</div>
          </div>
          <div>
            <div>
              净盈亏
              <span class="font-bold" :class="tone(t.realizedNetPnl)">{{
                signed(t.realizedNetPnl)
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

  <NModal
    :show="resetModal"
    preset="dialog"
    type="warning"
    title="重置 10 万系统模拟仓"
    positive-text="确认重置"
    negative-text="取消"
    @positive-click="confirmReset"
    @negative-click="resetModal = false"
    @close="resetModal = false"
  >
    <p class="m-0 leading-relaxed">
      确定重置「10 万系统模拟仓」？将清空旧模拟历史并以 100,000 元重新开启 V3.0 验钞周期，不影响实盘账本。
    </p>
  </NModal>
</template>
