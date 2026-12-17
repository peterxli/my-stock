<script setup lang="ts">
import { computed, h, inject, ref, resolveComponent, watch } from "vue";
import { routerKey, useRoute } from "vue-router";
import {
  NAlert,
  NButton,
  NCheckbox,
  NDataTable,
  NEmpty,
  NInput,
  NRadioButton,
  NRadioGroup,
  NSelect,
  NTabPane,
  NTabs,
  NTag,
  type DataTableColumns,
} from "naive-ui";
import {
  AlertTriangle,
  ArrowRight,
  BookmarkPlus,
  Cpu,
  Download,
  Flame,
  Layers,
  Play,
  Plus,
  RotateCcw,
  Search as SearchIcon,
  ShieldCheck,
  Sparkles,
  Sprout,
  Zap,
} from "@lucide/vue";
import {
  api,
  download,
  Fault,
  poll,
  resource,
  useDesk,
  v3Api,
} from "./api";
import {
  cn,
  crowdingTagType,
  formatBoardsBadge,
  formatRunDuration,
  pickStyleLabel,
  pickStyles,
  stageStatusLabel,
  stageStatusTagType,
  strategyStyleLabel,
  strategyStyles,
  v3StageStatuses,
} from "./labels";
import { listing } from "./list";
import Checks from "./Checks.vue";
import Filter from "./Filter.vue";
import Pager from "./Pager.vue";
import State from "./State.vue";
import V3PickCard from "./V3PickCard.vue";
import Watch from "./Watch.vue";
import type {
  CandidateDto,
  L1CheckDetailDto,
  StrategyStyle,
} from "./contract";

const desk = useDesk();
const route = useRoute();
const router = inject(routerKey, null);

const {
  data: runData,
  loading: runLoading,
  error: runError,
  retry: retryRun,
} = resource(() => api("getLatestFunnelRun"));

const { data: v3Settings } = resource(() => v3Api.getSettings());

const initialTab = (): "picks" | "widenet" | "watch" => {
  const qTab = String(route?.query?.tab ?? "");
  if (qTab === "widenet" || qTab === "watch" || qTab === "picks") return qTab;
  return "picks";
};
const activeTab = ref<"picks" | "widenet" | "watch">(initialTab());

watch(
  () => route?.query?.tab,
  (val) => {
    const t = String(val ?? "");
    if (t === "picks" || t === "widenet" || t === "watch") {
      activeTab.value = t;
    }
  },
);

const activeStyle = ref<StrategyStyle>("BALANCED");
watch(
  () => runData.value?.activeStyle ?? v3Settings.value?.strategyStyle,
  (style) => {
    if (style) activeStyle.value = style;
  },
  { immediate: true },
);

const switchingStyle = ref(false);
const picksOverride = ref<CandidateDto[] | null>(null);
const watchingCode = ref<string | null>(null);
const activeFunnelStep = ref<number>(5);

// 排雷单票查询工具
const checkCode = ref("");
const checkInputRef = ref<{ focus?: () => void }>();
const checkResult = ref<L1CheckDetailDto>();

// 页签 1：今日每日精选（AI 终审榜单）
const picksRes = resource(() =>
  api("listScreenerCandidates", {
    stageStatuses: "FINAL_SELECTED",
    page: 1,
    pageSize: 50,
  }),
);

// 页签 2：宽网 35 强与 AI 审评轨迹
const wideNet = listing<CandidateDto>(
  {
    keyword: "",
    stageStatuses: "",
    pickStyles: "",
    catalystOnly: "",
  },
  ({ catalystOnly, ...q }) =>
    api("listScreenerCandidates", {
      ...q,
      catalystOnly: catalystOnly === "1",
      wideNetOnly: true,
      page: Number(q.page),
      pageSize: Number(q.pageSize) as 50 | 200,
    }),
);

const {
  data: wideData,
  query: wideQuery,
  page,
  size,
  pages,
  search,
  reset,
  headers,
  draft,
  conflict,
} = wideNet;

const finalPicks = computed(() => {
  const raw = picksOverride.value ?? picksRes.data.value?.items ?? [];
  const filtered = raw.filter((c) =>
    c.stageStatus
      ? c.stageStatus === "FINAL_SELECTED"
      : c.tier === "TOP_PICK",
  );
  return [...filtered].sort(
    (a, b) =>
      (b.sFinal ?? -1) - (a.sFinal ?? -1) ||
      (b.sTrack ?? -1) - (a.sTrack ?? -1) ||
      Number(b.rrRatio ?? -1) - Number(a.rrRatio ?? -1),
  );
});

const isRedMarket = computed(
  () =>
    desk.headerTemperature?.level === "RED" ||
    finalPicks.value.some((c) => c.redTrialMode),
);

const isLlmDegraded = computed(() => Boolean(runData.value?.llmDegraded));

const runDuration = computed(() =>
  formatRunDuration(runData.value?.startedAt, runData.value?.finishedAt),
);

const boardsBadgeText = computed(() =>
  formatBoardsBadge(runData.value?.activeBoards),
);

const funnelSteps = computed(() => {
  const r = runData.value;
  if (!r) return [];
  const n0 = r.n0Universe ?? 0;
  const n1 = r.n1BoardSafe ?? r.n1AfterL1 ?? 0;
  const n2 = r.n2WideNet ?? r.n2AfterL2 ?? 0;
  const n3 = r.n3Preliminary ?? r.n3AfterKronos ?? 0;
  const n4 = r.n4FinalSelected ?? r.n4FinalTop ?? 0;
  const pct = (part: number, whole: number) =>
    whole > 0 ? `保留 ${((part / whole) * 100).toFixed(1)}%` : "待同步";
  return [
    {
      step: 1,
      title: "1. 全市场股票池",
      count: n0,
      sub: "全部 A 股行情底座",
      clickable: false,
    },
    {
      step: 2,
      title: "2. 主板安全排雷",
      count: n1,
      sub: pct(n1, n0),
      clickable: true,
    },
    {
      step: 3,
      title: "3. 双赛道宽网候选",
      count: n2,
      sub: `目标 ${v3Settings.value?.wideNetSize ?? 35} 只`,
      clickable: true,
    },
    {
      step: 4,
      title: "4. AI 初审入围",
      count: n3,
      sub: "目标 10~12 只",
      clickable: true,
    },
    {
      step: 5,
      title: "5. AI 终审每日精选",
      count: n4,
      sub: "100% 已开权限可买",
      clickable: true,
    },
  ];
});

const stageSortOrder: Record<string, number> = {
  FINAL_SELECTED: 0,
  SECTOR_CAP_REPLACED: 1,
  FINAL_ELIMINATED: 2,
  VETOED: 3,
  PRELIMINARY_ELIMINATED: 4,
  LOW_RR: 5,
  WATCHLIST_ONLY: 6,
};

const wideNetRows = computed(() =>
  [...(wideData.value?.items ?? [])].sort((a, b) => {
    const oa = stageSortOrder[a.stageStatus ?? ""] ?? 9;
    const ob = stageSortOrder[b.stageStatus ?? ""] ?? 9;
    if (oa !== ob) return oa - ob;
    const sfDiff = (b.sFinal ?? -1) - (a.sFinal ?? -1);
    if (sfDiff !== 0) return sfDiff;
    const stDiff = (b.sTrack ?? -1) - (a.sTrack ?? -1);
    if (stDiff !== 0) return stDiff;
    return Number(b.rrRatio ?? -1) - Number(a.rrRatio ?? -1);
  }),
);

const headerFilters = computed(() => ({
  sectors: Object.fromEntries(
    (wideData.value?.availableSectors ?? []).map((s) => [s, s]),
  ),
  pickStyles,
  stageStatuses: v3StageStatuses,
}));

const styleSwitchOptions = (
  Object.entries(strategyStyles) as [StrategyStyle, string][]
).map(([value, label]) => ({ value, label }));

const stageStatusOptions = Object.entries(v3StageStatuses).map(
  ([value, label]) => ({ value, label }),
);

const pickStyleOptions = Object.entries(pickStyles).map(([value, label]) => ({
  value,
  label,
}));

function onFunnelStepClick(step: number) {
  activeFunnelStep.value = step;
  if (step === 5) {
    activeTab.value = "picks";
    return;
  }
  if (step === 4) {
    activeTab.value = "widenet";
    draft.value.stageStatuses =
      "FINAL_SELECTED,FINAL_ELIMINATED,VETOED,SECTOR_CAP_REPLACED";
    headers.value.stageStatuses = [];
    search();
    return;
  }
  if (step === 3) {
    activeTab.value = "widenet";
    draft.value.stageStatuses = "";
    headers.value.stageStatuses = [];
    search();
    return;
  }
  if (step === 2) {
    activeTab.value = "widenet";
    checkInputRef.value?.focus?.();
  }
}

async function onStyleSwitch(nextStyle: StrategyStyle) {
  if (switchingStyle.value || nextStyle === activeStyle.value) return;
  const prev = activeStyle.value;
  activeStyle.value = nextStyle;
  switchingStyle.value = true;
  try {
    const res = await v3Api.switchStrategyStyle(nextStyle, true);
    if (res.run) runData.value = res.run;
    picksOverride.value = res.topCandidates ?? [];
    wideNet.retry();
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

function triggerRun() {
  desk.act(async () => {
    try {
      const r = await v3Api.triggerFunnelRun({
        strategyStyle: activeStyle.value,
      });
      runData.value = r;
      picksOverride.value = null;
      picksRes.retry();
      wideNet.retry();
      return "已启动 V3.0 三阶段选股引擎，预计 3–5 分钟内完成，完成后将自动刷新页面";
    } catch (e) {
      if (e instanceof Fault && (e.code === "TASK_CONFLICT" || e.status === 409)) {
        return "当前已有选股任务正在运行，请等待本轮完成后再操作";
      }
      throw e;
    }
  });
}

poll(5000, () => {
  if (!runLoading.value && runData.value?.status === "RUNNING") {
    retryRun();
    picksOverride.value = null;
    picksRes.retry();
    wideNet.retry();
  }
});

function goSettings() {
  router?.push("/settings");
}

function inspectL1() {
  if (!/^\d{6}$/.test(checkCode.value.trim())) {
    desk.tell("请输入 6 位股票代码");
    return;
  }
  checkResult.value = undefined;
  desk.act(async () => {
    checkResult.value = await api("getStockL1Check", {
      code: checkCode.value.trim(),
    });
    return "已查询 " + checkResult.value.name + " 的安全排雷明细";
  });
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

function exportWideNet() {
  const { catalystOnly, ...q } = wideQuery.value;
  desk.act(async () =>
    download(
      await api("exportScreenerCandidates", {
        ...q,
        catalystOnly: catalystOnly === "1",
        wideNetOnly: true,
      }),
      "宽网35强审评轨迹",
    ),
  );
}

function reasonText(c: CandidateDto): string {
  if (c.aiVeto || c.stageStatus === "VETOED") {
    const detail = c.aiVetoReason || c.stageReason || "触发公告语义暗雷";
    return detail.startsWith("AI 终审一票否决")
      ? detail
      : `AI 终审一票否决：${detail}`;
  }
  if (c.stageStatus === "SECTOR_CAP_REPLACED") {
    return (
      c.stageReason ||
      "同板块已有 2 只更高分标的入选，按行业集中度风控自动递补下一板块标的"
    );
  }
  return (
    c.stageReason ||
    c.aiCoreLogic ||
    c.preliminaryReason ||
    c.plainWhyFocus ||
    "—"
  );
}

const columns = computed<DataTableColumns<CandidateDto>>(() => [
  {
    title: "股票代码与名称",
    key: "name",
    width: 165,
    fixed: "left",
    render: (c) =>
      h("div", { class: "flex flex-col gap-0.5" }, [
        h(
          resolveComponent("RouterLink"),
          { to: "/stock/" + c.code, class: "link-anchor font-semibold" },
          { default: () => c.name },
        ),
        h("span", { class: "muted-text num text-[11px]" }, c.code),
      ]),
  },
  {
    title: () =>
      h(Filter, {
        title: "初始赛道风格",
        options: headerFilters.value.pickStyles,
        modelValue: headers.value.pickStyles,
        "onUpdate:modelValue": (v: string[] | undefined) =>
          (headers.value.pickStyles = v ?? []),
        onApply: search,
      }),
    key: "initialStyle",
    width: 148,
    render: (c) => {
      const style = c.initialStyle ?? c.pickStyle ?? "WATCHING";
      const cls =
        style === "LURK"
          ? "pick-tag-lurk"
          : style === "BREAKOUT"
            ? "pick-tag-breakout"
            : "";
      return h(
        NTag,
        { size: "tiny", round: true, bordered: false, class: cls },
        {
          icon: () =>
            style === "LURK"
              ? h(Sprout, { size: 11 })
              : style === "BREAKOUT"
                ? h(Zap, { size: 11 })
                : null,
          default: () => pickStyleLabel(style),
        },
      );
    },
  },
  {
    title: () =>
      h(Filter, {
        title: "所属板块与拥挤度",
        options: headerFilters.value.sectors,
        modelValue: headers.value.sectors,
        "onUpdate:modelValue": (v: string[] | undefined) =>
          (headers.value.sectors = v ?? []),
        onApply: search,
      }),
    key: "sectorName",
    width: 175,
    render: (c) =>
      h("div", { class: "flex flex-col gap-1" }, [
        h("span", { class: "text-[13px] font-medium" }, c.sectorName || "—"),
        c.sectorCrowdingStage
          ? h(
              NTag,
              {
                size: "tiny",
                bordered: false,
                type: crowdingTagType(c.sectorCrowdingStage),
              },
              { default: () => cn(c.sectorCrowdingStage) },
            )
          : null,
      ]),
  },
  {
    title: () =>
      h(Filter, {
        title: "最终流转状态",
        options: headerFilters.value.stageStatuses,
        modelValue: headers.value.stageStatuses,
        "onUpdate:modelValue": (v: string[] | undefined) =>
          (headers.value.stageStatuses = v ?? []),
        onApply: search,
      }),
    key: "stageStatus",
    width: 150,
    render: (c) =>
      h(
        NTag,
        {
          size: "small",
          bordered: false,
          type: stageStatusTagType(c.stageStatus),
        },
        { default: () => stageStatusLabel(c.stageStatus) },
      ),
  },
  {
    title: "量化赛道分",
    key: "sTrack",
    width: 96,
    align: "right",
    render: (c) =>
      h(
        "span",
        { class: "num font-semibold" },
        c.sTrack != null ? Number(c.sTrack).toFixed(1) : "—",
      ),
  },
  {
    title: "动态止损价",
    key: "stopLossPrice",
    width: 122,
    align: "right",
    render: (c) =>
      h("div", { class: "num flex flex-col items-end" }, [
        h("span", { class: "font-semibold" }, c.stopLossPrice ?? "—"),
        c.stopLossPct
          ? h(
              "span",
              { class: "down text-[11px]" },
              `-${Math.abs(Number(c.stopLossPct)).toFixed(2)}%`,
            )
          : null,
      ]),
  },
  {
    title: "动态盈亏比",
    key: "rrRatio",
    width: 96,
    align: "right",
    render: (c) =>
      h("span", { class: "num font-semibold brand-text" }, c.rrRatio ?? "—"),
  },
  {
    title: "Kronos 空间分",
    key: "sKronos",
    width: 126,
    align: "right",
    render: (c) =>
      c.kronosStatus === "UNAVAILABLE"
        ? h(
            NTag,
            { size: "tiny", type: "warning", bordered: false },
            { default: () => "Kronos 暂缺·技术估算" },
          )
        : h(
            "span",
            { class: "num" },
            c.sKronos != null ? Number(c.sKronos).toFixed(1) : "—",
          ),
  },
  {
    title: "AI 置信度分",
    key: "sAi",
    width: 102,
    align: "right",
    render: (c) =>
      c.sAi == null
        ? h(
            NTag,
            { size: "tiny", type: "warning", bordered: false },
            { default: () => "规则降级" },
          )
        : h("span", { class: "num" }, Number(c.sAi).toFixed(1)),
  },
  {
    title: "综合终局分",
    key: "sFinal",
    width: 100,
    align: "right",
    render: (c) =>
      h(
        "span",
        { class: "num font-bold brand-text" },
        c.sFinal != null ? Number(c.sFinal).toFixed(1) : "—",
      ),
  },
  {
    title: "AI 初审/终审核心理由",
    key: "stageReason",
    minWidth: 240,
    render: (c) =>
      h(
        "div",
        {
          class: [
            "text-[12px] leading-snug",
            c.aiVeto || c.stageStatus === "VETOED" ? "up font-semibold" : "",
          ],
        },
        reasonText(c),
      ),
  },
  {
    title: "操作",
    key: "actions",
    width: 230,
    fixed: "right",
    render: (c) =>
      h("div", { class: "row gap-1" }, [
        h(
          resolveComponent("RouterLink"),
          { to: "/stock/" + c.code, class: "link-anchor text-[12px]" },
          { default: () => "查看详情" },
        ),
        h(
          NButton,
          {
            size: "tiny",
            type: "primary",
            secondary: true,
            onClick: () => bookCandidate(c),
          },
          { default: () => "5 秒记实盘" },
        ),
        h(
          NButton,
          {
            size: "tiny",
            secondary: true,
            onClick: () => addWatch(c),
          },
          { default: () => "加入自选" },
        ),
      ]),
  },
]);
</script>

<template>
  <!-- 顶部 5 步透明漏斗与风格控制栏 -->
  <section class="bento-card mb-4">
    <div class="row justify-between mb-3">
      <div class="row">
        <Layers :size="18" class="brand-text" />
        <h3 class="m-0 text-[16px] font-bold">
          V3.0 五步透明漏斗与两级 AI 投委会
        </h3>
        <NTag v-if="runData" size="small" :bordered="false" class="num">
          {{ runData.tradeDate }} · {{ cn(runData.status) }}
        </NTag>
      </div>
    </div>

    <State :loading="runLoading" :error="runError" :retry="retryRun" />

    <!-- 风格与控制信息条 -->
    <div class="bento-inner row justify-between gap-3 mb-3">
      <div class="row gap-2">
        <span class="text-[12px] font-semibold muted-text">作战风格</span>
        <NRadioGroup
          :value="activeStyle"
          size="small"
          name="screener-strategy-style"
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
      </div>

      <NButton
        size="small"
        secondary
        type="info"
        class="v3-boards-btn"
        @click="goSettings"
      >
        <template #icon><ShieldCheck :size="14" /></template>
        {{ boardsBadgeText }}
      </NButton>

      <div class="row gap-2">
        <NTag
          v-if="runData && isLlmDegraded"
          size="small"
          type="warning"
          :bordered="false"
        >
          <template #icon><AlertTriangle :size="13" /></template>
          量化+Kronos 降级模式 · 大模型暂未连通
        </NTag>
        <NTag
          v-else-if="runData"
          size="small"
          type="info"
          :bordered="false"
          class="num"
        >
          <template #icon><Cpu :size="13" /></template>
          本轮 {{ runData.llmCallsUsed ?? 0 }} 次 AI 调用{{
            runDuration ? " · 耗时 " + runDuration : ""
          }}
        </NTag>

        <NButton
          size="small"
          type="primary"
          secondary
          :loading="runData?.status === 'RUNNING'"
          :disabled="desk.busy || runData?.status === 'RUNNING'"
          @click="triggerRun"
        >
          <template #icon><Play :size="14" /></template>
          手动重跑选股
        </NButton>
      </div>
    </div>

    <p v-if="runData === null" class="muted-text my-2">尚未运行盘后选股</p>

    <!-- 5 步横向透明漏斗条 -->
    <div
      v-if="runData"
      class="grid grid-cols-2 lg:grid-cols-5 gap-2.5 my-2 v3-funnel-bar"
    >
      <div
        v-for="(item, idx) in funnelSteps"
        :key="item.step"
        class="flex items-center gap-1.5 min-w-0"
      >
        <NButton
          class="v3-funnel-step"
          :secondary="activeFunnelStep !== item.step"
          :type="activeFunnelStep === item.step ? 'primary' : 'default'"
          :disabled="!item.clickable"
          @click="item.clickable && onFunnelStepClick(item.step)"
        >
          <span class="text-[12px] font-medium leading-tight">
            {{ item.title }}
          </span>
          <span class="metric-value num text-[20px] leading-tight">
            {{ item.count }}
          </span>
          <span class="muted-text text-[11px] num">{{ item.sub }}</span>
        </NButton>
        <ArrowRight
          v-if="idx < funnelSteps.length - 1"
          :size="15"
          class="muted-text hidden lg:block shrink-0"
          aria-hidden="true"
        />
      </div>
    </div>

    <!-- 单股 9 项主板底线排雷快速自查 -->
    <form
      class="row mt-3 pt-3 border-t border-[var(--line)]"
      @submit.prevent="inspectL1"
    >
      <NInput
        ref="checkInputRef"
        v-model:value="checkCode"
        placeholder="任意 6 位股票代码"
        size="small"
        style="width: 210px"
        :input-props="{
          'aria-label': '排雷代码',
          inputmode: 'numeric',
          maxlength: 6,
        }"
      >
        <template #prefix>
          <ShieldCheck :size="14" class="muted-text" />
        </template>
      </NInput>
      <NButton attr-type="submit" size="small" secondary type="primary">
        查询主板底线排雷
      </NButton>
    </form>

    <div v-if="checkResult" class="mt-3">
      <div class="font-bold mb-2">
        {{ checkResult.name }}
        <span class="muted-text num">{{ checkResult.code }}</span>
      </div>
      <Checks :rules="checkResult.rules" />
    </div>
  </section>

  <!-- 三大业务页签 -->
  <NTabs v-model:value="activeTab" type="segment" animated>
    <!-- 页签 1：今日每日精选（AI 终审榜单） -->
    <NTabPane name="picks" tab="今日每日精选（AI 终审榜单）">
      <section class="flex flex-col gap-3">
        <NAlert v-if="isLlmDegraded" type="warning">
          自建大模型暂未连通，本轮已自动切换为「双赛道量化 + V2.0 催化 + Kronos」降级模式产出精选
        </NAlert>

        <NAlert v-if="isRedMarket" type="error" class="v3-red-banner">
          <div class="row gap-2">
            <Flame :size="16" class="shrink-0" />
            <span>
              大盘处于红灯防守期：本日降档精选 {{ finalPicks.length }} 只抗跌或强催化主板标的，单票建议仓位已自动减半，务必轻仓试错或等待企稳
            </span>
          </div>
        </NAlert>

        <State
          :loading="picksRes.loading.value && !picksOverride"
          :error="picksRes.error.value"
          :retry="picksRes.retry"
        />

        <div
          v-if="!picksRes.loading.value && !picksRes.error.value && !finalPicks.length"
          class="bento-card"
        >
          <NEmpty
            :description="
              runData === null
                ? '尚未运行盘后选股'
                : '全市场当前处于极端流动性枯竭或系统性风险状态，底线安全排雷后无合格可买主板标的，建议空仓观望'
            "
          />
        </div>

        <div v-else-if="finalPicks.length" class="bento-grid">
          <V3PickCard
            v-for="item in finalPicks"
            :key="item.id || item.code"
            :candidate="item"
            :red-mode="isRedMarket"
            :llm-degraded="isLlmDegraded"
            :watching-busy="watchingCode === item.code"
            @book="bookCandidate"
            @watch="addWatch"
          />
        </div>
      </section>
    </NTabPane>

    <!-- 页签 2：宽网 35 强与 AI 审评轨迹（透明复盘表） -->
    <NTabPane name="widenet" tab="宽网 35 强与 AI 审评轨迹">
      <section class="bento-card">
        <form class="row mb-3" @submit.prevent="search">
          <NInput
            v-model:value="draft.keyword"
            placeholder="代码 / 名称 / 板块 / 理由"
            clearable
            size="small"
            style="width: 210px"
            :input-props="{ 'aria-label': '35强关键字' }"
          >
            <template #prefix>
              <SearchIcon :size="14" class="muted-text" />
            </template>
          </NInput>

          <NSelect
            :value="draft.stageStatuses || null"
            :options="stageStatusOptions"
            placeholder="全部流转状态"
            clearable
            size="small"
            style="width: 155px"
            aria-label="流转状态筛选"
            @update:value="(v: string | null) => (draft.stageStatuses = v ?? '')"
          />

          <NSelect
            :value="draft.pickStyles || null"
            :options="pickStyleOptions"
            placeholder="全部赛道风格"
            clearable
            size="small"
            style="width: 145px"
            aria-label="赛道风格筛选"
            @update:value="(v: string | null) => (draft.pickStyles = v ?? '')"
          />

          <NCheckbox
            :checked="draft.catalystOnly === '1'"
            @update:checked="(v: boolean) => (draft.catalystOnly = v ? '1' : '')"
          >
            仅看命中 V2.0 催化
          </NCheckbox>

          <NButton attr-type="submit" size="small" type="primary">查询</NButton>
          <NButton size="small" @click="reset">
            <template #icon><RotateCcw :size="13" /></template>
            重置
          </NButton>
          <NButton size="small" :disabled="conflict" @click="exportWideNet">
            <template #icon><Download :size="13" /></template>
            导出 Excel
          </NButton>
        </form>

        <State
          :loading="wideNet.loading.value"
          :error="wideNet.error.value"
          :retry="wideNet.retry"
        />

        <template v-if="wideData">
          <NEmpty
            v-if="!wideNetRows.length"
            description="当前筛选条件下无候选标的，可切换流转状态或点击「重置」查看全部 35 强"
          />

          <template v-else>
            <div class="desktop-only">
              <NDataTable
                :columns="columns"
                :data="wideNetRows"
                :row-key="(row: CandidateDto) => row.id || row.code"
                :scroll-x="1560"
                size="small"
                striped
              />
            </div>

            <div class="mobile-only flex flex-col gap-3">
              <article
                v-for="c in wideNetRows"
                :key="'mw-' + (c.id || c.code)"
                class="bento-inner flex flex-col gap-2"
              >
                <div class="row justify-between">
                  <RouterLink :to="'/stock/' + c.code" class="link-anchor">
                    {{ c.name }}
                    <span class="num muted-text font-normal">{{ c.code }}</span>
                  </RouterLink>
                  <NTag
                    size="tiny"
                    :bordered="false"
                    :type="stageStatusTagType(c.stageStatus)"
                  >
                    {{ stageStatusLabel(c.stageStatus) }}
                  </NTag>
                </div>

                <div class="row gap-1.5">
                  <NTag
                    size="tiny"
                    round
                    :bordered="false"
                    :class="
                      (c.initialStyle ?? c.pickStyle) === 'LURK'
                        ? 'pick-tag-lurk'
                        : (c.initialStyle ?? c.pickStyle) === 'BREAKOUT'
                          ? 'pick-tag-breakout'
                          : ''
                    "
                  >
                    {{ pickStyleLabel(c.initialStyle ?? c.pickStyle) }}
                  </NTag>
                  <NTag size="tiny" :bordered="false">{{ c.sectorName }}</NTag>
                  <NTag
                    v-if="c.sectorCrowdingStage"
                    size="tiny"
                    :bordered="false"
                    :type="crowdingTagType(c.sectorCrowdingStage)"
                  >
                    {{ cn(c.sectorCrowdingStage) }}
                  </NTag>
                </div>

                <div class="grid grid-cols-3 gap-2 num text-[12px]">
                  <div>
                    <span class="metric-label">综合终局分</span>
                    <span class="font-bold brand-text">{{
                      c.sFinal != null ? Number(c.sFinal).toFixed(1) : "—"
                    }}</span>
                  </div>
                  <div>
                    <span class="metric-label">动态止损</span>
                    <span class="font-semibold">{{
                      c.stopLossPrice ?? "—"
                    }}</span>
                  </div>
                  <div>
                    <span class="metric-label">动态盈亏比</span>
                    <span class="font-semibold">{{ c.rrRatio ?? "—" }}</span>
                  </div>
                  <div>
                    <span class="metric-label">量化赛道分</span>
                    <span>{{
                      c.sTrack != null ? Number(c.sTrack).toFixed(1) : "—"
                    }}</span>
                  </div>
                  <div>
                    <span class="metric-label">Kronos 空间</span>
                    <span>{{
                      c.kronosStatus === "UNAVAILABLE"
                        ? "技术估算"
                        : c.sKronos != null
                          ? Number(c.sKronos).toFixed(1)
                          : "—"
                    }}</span>
                  </div>
                  <div>
                    <span class="metric-label">AI 置信度</span>
                    <span>{{
                      c.sAi == null ? "规则降级" : Number(c.sAi).toFixed(1)
                    }}</span>
                  </div>
                </div>

                <div
                  class="text-[12px] leading-snug"
                  :class="
                    c.aiVeto || c.stageStatus === 'VETOED'
                      ? 'up font-semibold'
                      : 'muted-text'
                  "
                >
                  {{ reasonText(c) }}
                </div>

                <div class="row pt-2 border-t border-[var(--line)]">
                  <NButton
                    size="tiny"
                    type="primary"
                    secondary
                    @click="bookCandidate(c)"
                  >
                    <template #icon><Plus :size="12" /></template>
                    5 秒记实盘
                  </NButton>
                  <NButton size="tiny" secondary @click="addWatch(c)">
                    <template #icon><BookmarkPlus :size="12" /></template>
                    加入自选
                  </NButton>
                  <NTag
                    v-if="c.catalystMatched"
                    size="tiny"
                    type="error"
                    :bordered="false"
                    class="ml-auto"
                  >
                    <template #icon><Sparkles :size="11" /></template>
                    V2.0 催化
                  </NTag>
                </div>
              </article>
            </div>
          </template>

          <Pager
            v-model:page="page"
            v-model:size="size"
            :pages="pages"
            :total="wideData.total"
            :visible="wideNetRows.length"
          />
        </template>
      </section>
    </NTabPane>

    <!-- 页签 3：我的自选观察股 -->
    <NTabPane name="watch" tab="我的自选观察股">
      <Watch />
    </NTabPane>
  </NTabs>
</template>
