<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  NAlert,
  NButton,
  NEmpty,
  NRadioButton,
  NRadioGroup,
  NTag,
} from "naive-ui";
import {
  AlertTriangle,
  ArrowRight,
  Flame,
  Globe,
  Minus,
  Play,
  RefreshCw,
  ShieldCheck,
  TrendingDown,
  TrendingUp,
} from "@lucide/vue";
import { api, Fault, poll, resource, useDesk, v3Api } from "./api";
import {
  cn,
  macroRegimeLabel,
  signed,
  strategyStyleLabel,
  strategyStyles,
  temperature,
  tempTagType,
  tone,
} from "./labels";
import type { CandidateDto, StrategyStyle } from "./contract";
import Positions from "./Positions.vue";
import Sentinel from "./Sentinel.vue";
import State from "./State.vue";
import V3PickCard from "./V3PickCard.vue";

const desk = useDesk();
const running = ref(false);
const switchingStyle = ref(false);
const watchingCode = ref<string | null>(null);

poll(5000, async () => {
  if (!running.value) return;
  try {
    const r = await api("getLatestFunnelRun");
    if (r && r.status !== "RUNNING") {
      running.value = false;
      retry();
      desk.tell("盘后选股 · " + cn(r.status));
    }
  } catch {
    running.value = false;
    desk.tell("查询选股进度失败，请前往选股页查看");
  }
});

const { data: d, loading, error, retry } = resource(() => api("getDashboard"));

watch(d, (val) => {
  if (val) desk.syncHeader(val.temperature, val.sentinel);
});

const t = computed(() => d.value?.temperature);
const red = computed(() => t.value?.level === "RED");
const macro = computed(() => d.value?.globalMacro ?? null);

const activeStyle = ref<StrategyStyle>("BALANCED");
watch(
  () => d.value?.activeStyle ?? d.value?.latestRunSummary?.activeStyle,
  (st) => {
    if (st) activeStyle.value = st;
  },
  { immediate: true },
);

const styleSwitchOptions = (
  Object.entries(strategyStyles) as [StrategyStyle, string][]
).map(([value, label]) => ({ value, label }));

const picks = computed(
  () =>
    d.value?.topCandidates.filter(
      (x) =>
        !x.removedFromToday &&
        (x.stageStatus
          ? x.stageStatus === "FINAL_SELECTED"
          : x.tier === "TOP_PICK"),
    ) ?? [],
);

const llmDegraded = computed(() =>
  Boolean(d.value?.latestRunSummary?.llmDegraded),
);

const quotaBadgeText = computed(() => {
  if (d.value?.latestRunSummary?.quotaLabel) {
    return d.value.latestRunSummary.quotaLabel;
  }
  if (!t.value) return `今日精选 ${picks.value.length} 只`;
  if (t.value.level === "RED")
    return `红灯防守 · 轻仓试错 ${picks.value.length} 只`;
  if (t.value.level === "YELLOW")
    return `黄灯震荡 · 今日精选 ${picks.value.length} 只`;
  return `绿灯进攻 · 今日精选 ${picks.value.length} 只`;
});

const redBannerText = computed(
  () =>
    d.value?.redTrialBanner ||
    `大盘处于红灯防守期：本日降档精选 ${picks.value.length} 只抗跌或强催化主板标的，单票建议仓位已自动减半，务必轻仓试错或等待企稳`,
);

watch(() => desk.revision, retry);

poll(30000, () => {
  if (
    !loading.value &&
    (!d.value ||
      d.value.sentinel.marketPhase === "TRADING" ||
      (d.value.sentinel.nextSessionAt &&
        Date.parse(d.value.sentinel.nextSessionAt) <= Date.now()))
  )
    retry();
});

function refresh() {
  desk.act(async () => {
    const r = await api("refreshQuotesNow");
    retry();
    return "已更新 " + r.updatedCount + " 只 · " + cn(r.quoteSourceState);
  });
}

function run() {
  desk.act(async () => {
    try {
      const r = await v3Api.triggerFunnelRun({
        strategyStyle: activeStyle.value,
      });
      running.value = r.status === "RUNNING";
      retry();
      return "已启动 V3.0 三阶段选股引擎，预计 3–5 分钟内完成，完成后将自动刷新页面";
    } catch (e) {
      if (e instanceof Fault && (e.code === "TASK_CONFLICT" || e.status === 409)) {
        return "当前已有选股任务正在运行，请等待本轮完成后再操作";
      }
      throw e;
    }
  });
}

async function onStyleSwitch(nextStyle: StrategyStyle) {
  if (switchingStyle.value || nextStyle === activeStyle.value) return;
  const prev = activeStyle.value;
  activeStyle.value = nextStyle;
  switchingStyle.value = true;
  try {
    await v3Api.switchStrategyStyle(nextStyle, true);
    retry();
    desk.tell(
      `已切换为「${strategyStyleLabel(nextStyle)}」模式，已基于当日 35 强候选与 AI 评分刷新精选排序与建议仓位`,
    );
  } catch (e) {
    activeStyle.value = prev;
    desk.tell((e as Error).message || "切换作战风格失败，请重试");
  } finally {
    switchingStyle.value = false;
  }
}

function bookCandidate(c: CandidateDto) {
  desk.book({
    code: c.code,
    name: c.name,
    latestClose: c.buyMid ?? c.latestClose,
    stopLossPrice: c.stopLossPrice,
    targetPrice: c.targetPrice,
    suggestedShares: c.suggestedShares,
  });
}

function addWatch(c: CandidateDto) {
  watchingCode.value = c.code;
  desk.act(async () => {
    try {
      await api("addWatchlistItem", {
        body: { code: c.code, intradayWatchEnabled: Boolean(c.boardAllowed) },
      });
      return `已将「${c.name}」加入自选观察股`;
    } finally {
      watchingCode.value = null;
    }
  });
}

function removeToday(c: CandidateDto) {
  desk.act(async () => {
    await api("toggleCandidateWatch", {
      candidateId: c.id,
      body: {
        removedFromToday: true,
        intradayWatchEnabled: false,
      },
    });
    retry();
  });
}

const tempSurfaceClass = computed(() => {
  if (t.value?.level === "GREEN") return "surface-down";
  if (t.value?.level === "RED") return "surface-up";
  return "surface-warn";
});

const macroTagType = computed(() => {
  if (macro.value?.regime === "TAILWIND") return "success";
  if (macro.value?.regime === "HEADWIND") return "error";
  return "info";
});
</script>

<template>
  <div class="row mb-4">
    <Sentinel v-if="d" :s="d.sentinel" />
    <div class="row desktop-push">
      <NButton size="small" :disabled="desk.busy" @click="refresh">
        <template #icon><RefreshCw :size="14" /></template>
        立即刷新行情
      </NButton>
      <NButton
        size="small"
        type="primary"
        secondary
        :loading="running"
        :disabled="desk.busy || running"
        @click="run"
      >
        <template #icon><Play :size="14" /></template>
        {{ running ? "选股运行中…" : "手动重跑盘后选股" }}
      </NButton>
    </div>
  </div>

  <State :loading="loading && !d" :error="error" :retry="retry" />

  <template v-if="d">
    <!-- V1.0 市场温度计总闸门 Bento 卡（100% 保留原有逻辑与指标） -->
    <section
      v-if="t"
      class="bento-card grid grid-cols-1 lg:grid-cols-12 gap-4 items-center"
    >
      <div
        class="lg:col-span-3 rounded-xl border p-4 light"
        :class="tempSurfaceClass"
      >
        <span class="text-[12px] font-medium block mb-1">
          市场温度 · {{ cn(t.snapshotPhase) }}
        </span>
        <div class="row">
          <ShieldCheck v-if="t.level === 'GREEN'" :size="20" />
          <Flame v-else-if="t.level === 'RED'" :size="20" />
          <AlertTriangle v-else :size="20" />
          <strong class="text-[22px] font-bold">{{
            temperature[t.level]
          }}</strong>
        </div>
      </div>

      <div class="lg:col-span-2 bento-inner">
        <span class="metric-label">建议总仓位</span>
        <span class="metric-value metric-value-lg num">
          {{
            t.level === "YELLOW"
              ? "≤" + t.suggestedPosMax + "%"
              : t.suggestedPosMin + "%~" + t.suggestedPosMax + "%"
          }}
        </span>
      </div>

      <div class="lg:col-span-7 flex flex-col gap-2">
        <div class="font-semibold text-[15px] leading-snug">
          {{ t.plainSummary }}
        </div>
        <div class="row num text-[13px]">
          <span class="muted-text">{{ t.tradeDate }}</span>
          <NTag size="small" :bordered="false" :class="tone(t.shChangePct)">
            上证 {{ signed(t.shChangePct, "%") }}
          </NTag>
          <NTag size="small" :bordered="false" :class="tone(t.hs300ChangePct)">
            沪深 300 {{ signed(t.hs300ChangePct, "%") }}
          </NTag>
          <NTag size="small" :bordered="false">
            跌停 {{ t.limitDownCount }} 家
          </NTag>
        </div>
      </div>
    </section>

    <section v-else class="bento-card muted-text">
      待同步行情 · 暂无大盘温度数据，请立即刷新行情或手动重跑盘后选股
    </section>

    <!-- V2.0 非侵入联动：单行全球隔夜风向条（不改变 V1.0 温度计判定） -->
    <section class="bento-card mt-3 !py-3 !px-4">
      <div v-if="macro" class="row justify-between">
        <div class="row text-[13px] num">
          <Globe :size="15" class="brand-text shrink-0" />
          <NTag
            size="small"
            round
            :bordered="false"
            :type="macroTagType"
          >
            <template #icon>
              <TrendingUp v-if="macro.regime === 'TAILWIND'" :size="12" />
              <TrendingDown
                v-else-if="macro.regime === 'HEADWIND'"
                :size="12"
              />
              <Minus v-else :size="12" />
            </template>
            {{ macro.regimeLabel || macroRegimeLabel(macro.regime) }}
          </NTag>

          <span>
            CNH {{ macro.cnhRate ?? "—" }}
            <span class="muted-text">
              ({{ macro.cnhDirectionLabel || cn(macro.cnhDirection) }}
              {{ signed(macro.cnhChangePct, "%") }})
            </span>
          </span>
          <span class="muted-text">·</span>
          <span>
            10Y 美债 {{ macro.tnxYield ?? "—" }}%
            <span class="muted-text">({{ signed(macro.tnxChangeBp, "bp") }})</span>
          </span>
          <span class="muted-text">·</span>
          <span :class="tone(macro.hxcChangePct)">
            金龙 {{ signed(macro.hxcChangePct, "%") }}
          </span>
          <span class="muted-text">·</span>
          <span :class="tone(macro.soxChangePct)">
            费城半导体 {{ signed(macro.soxChangePct, "%") }}
          </span>
          <span
            v-if="macro.plainSummary"
            class="muted-text hidden xl:inline truncate max-w-[340px]"
          >
            · {{ macro.plainSummary }}
          </span>
        </div>

        <RouterLink to="/radar" class="link-anchor text-[13px] shrink-0">
          进入产业风口雷达
          <ArrowRight :size="14" />
        </RouterLink>
      </div>

      <div v-else class="row justify-between text-[13px]">
        <div class="row muted-text">
          <Globe :size="15" class="brand-text" />
          <span>全球隔夜风向条：暂未采集今日外围汇率与美股科技映射</span>
        </div>
        <RouterLink to="/radar" class="link-anchor text-[13px] shrink-0">
          进入产业风口雷达
          <ArrowRight :size="14" />
        </RouterLink>
      </div>
    </section>

    <!-- V1.0 实盘持仓置顶盯盘区（100% 零回归） -->
    <Positions :items="d.positions" />

    <!-- V3.0 今日精选作战清单标题行（作战风格快捷切换 + 配额徽章 + 35 强轨迹直达） -->
    <div class="section-heading justify-between">
      <div class="row gap-2">
        <span>今日精选作战清单</span>
        <NTag size="small" type="info" :bordered="false">
          作战风格：{{ strategyStyleLabel(activeStyle) }}
        </NTag>
        <NTag
          size="small"
          :type="tempTagType(t?.level)"
          :bordered="false"
          class="num"
        >
          {{ quotaBadgeText }}
        </NTag>
      </div>

      <div class="row gap-2">
        <NRadioGroup
          :value="activeStyle"
          size="small"
          name="home-strategy-style"
          :disabled="switchingStyle || desk.busy"
          @update:value="(v: StrategyStyle) => onStyleSwitch(v)"
        >
          <NRadioButton
            v-for="opt in styleSwitchOptions"
            :key="opt.value"
            :value="opt.value"
            :label="opt.label"
          />
        </NRadioGroup>

        <RouterLink
          to="/screener?tab=widenet"
          class="link-anchor text-[13px] shrink-0"
        >
          查看 35 强审评轨迹
          <ArrowRight :size="14" />
        </RouterLink>
      </div>
    </div>

    <NAlert v-if="llmDegraded" type="warning" class="mb-3">
      自建大模型暂未连通，本轮已自动切换为「双赛道量化 + V2.0 催化 + Kronos」降级模式产出精选
    </NAlert>

    <NAlert v-if="t?.level === 'YELLOW'" type="warning" class="mb-3">
      震荡期建议控制总仓位不超 {{ t.suggestedPosMax }}%，优先遵循双风格动态支撑止损与仓位配额纪律
    </NAlert>

    <!-- V3.0 红灯防守日不再折叠为空白，直接展示醒目红色防守横幅 + 轻仓试错卡片 -->
    <NAlert v-if="red" type="error" class="mb-3 v3-red-banner">
      <div class="row gap-2">
        <Flame :size="16" class="shrink-0" />
        <span>{{ redBannerText }}</span>
      </div>
    </NAlert>

    <div v-if="!picks.length" class="bento-card">
      <NEmpty
        :description="
          d.candidateEmptyReason === 'NOT_RUN_YET'
            ? cn('NOT_RUN_YET')
            : d.topCandidates.length
              ? '已移出今日观察'
              : '全市场当前处于极端流动性枯竭或系统性风险状态，底线安全排雷后无合格可买主板标的，建议空仓观望'
        "
      />
    </div>

    <div v-else class="bento-grid">
      <V3PickCard
        v-for="c in picks"
        :key="c.id || c.code"
        :candidate="c"
        :red-mode="red"
        :llm-degraded="llmDegraded"
        :show-remove-today="true"
        :watching-busy="watchingCode === c.code"
        @book="bookCandidate"
        @watch="addWatch"
        @remove-today="removeToday"
      />
    </div>
  </template>
</template>
