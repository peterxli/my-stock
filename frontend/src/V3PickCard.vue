<script setup lang="ts">
import { computed } from "vue";
import { NButton, NTag, NProgress, NAlert, NTooltip } from "naive-ui";
import {
  Sprout,
  Zap,
  Eye,
  Flame,
  AlertTriangle,
  Sparkles,
  ShieldAlert,
  ArrowUpRight,
  Plus,
  BookmarkPlus,
  EyeOff,
} from "@lucide/vue";
import type { CandidateDto } from "./contract";
import {
  cn,
  crowdingTagType,
  pickStyleLabel,
  signed,
} from "./labels";

const props = defineProps<{
  candidate: CandidateDto;
  redMode?: boolean;
  llmDegraded?: boolean;
  showRemoveToday?: boolean;
  watchingBusy?: boolean;
}>();

const emit = defineEmits<{
  book: [candidate: CandidateDto];
  watch: [candidate: CandidateDto];
  removeToday: [candidate: CandidateDto];
}>();

const resolvedStyle = computed(() => {
  if (props.candidate.pickStyle) return props.candidate.pickStyle;
  if (props.candidate.patternType === "BREAKOUT") return "BREAKOUT";
  if (props.candidate.patternType === "PULLBACK") return "LURK";
  return "WATCHING";
});

const isBreakout = computed(() => resolvedStyle.value === "BREAKOUT");
const isLurk = computed(() => resolvedStyle.value === "LURK");

const isRedTrial = computed(
  () => Boolean(props.redMode || props.candidate.redTrialMode),
);

const isDegraded = computed(
  () =>
    Boolean(
      props.llmDegraded ||
        props.candidate.summarySource === "RULE_TEMPLATE" ||
        props.candidate.sAi == null,
    ),
);

const scoreTrack = computed(() =>
  clampPct(props.candidate.sTrack ?? props.candidate.sLurk ?? props.candidate.sBreak),
);
const scoreKronos = computed(() => clampPct(props.candidate.sKronos));
const scoreAi = computed(() =>
  props.candidate.sAi == null ? null : clampPct(props.candidate.sAi),
);
const finalScoreText = computed(() => {
  if (props.candidate.sFinal != null && Number.isFinite(props.candidate.sFinal))
    return Number(props.candidate.sFinal).toFixed(1);
  return null;
});

const positionScaleText = computed(() => {
  if (
    props.candidate.positionScalePct != null &&
    Number.isFinite(props.candidate.positionScalePct)
  ) {
    return `${props.candidate.positionScalePct}%`;
  }
  return isRedTrial.value ? "50%" : "100%";
});

const coreLogic = computed(
  () =>
    props.candidate.aiCoreLogic ||
    props.candidate.plainWhyFocus ||
    "综合量化赛道强度、板块位置与量价结构入围当日精选",
);

const riskAudit = computed(
  () =>
    props.candidate.aiRiskAudit ||
    props.candidate.plainRiskTips ||
    "未检出重大负面公告，仍请严格按动态支撑止损价执行风控",
);

function clampPct(v?: number | null): number {
  if (v == null || !Number.isFinite(Number(v))) return 0;
  return Math.max(0, Math.min(100, Math.round(Number(v))));
}
</script>

<template>
  <article
    class="bento-card v3-pick-card flex flex-col gap-3"
    :class="{ 'position-warning': isRedTrial }"
  >
    <!-- 1. 头部身份行 -->
    <div class="flex flex-col gap-2">
      <div class="row justify-between items-start gap-2">
        <div class="row gap-2 min-w-0">
          <RouterLink
            :to="'/stock/' + candidate.code"
            class="link-anchor text-[16px] font-bold"
          >
            {{ candidate.name }}
          </RouterLink>
          <span class="muted-text num text-[13px]">{{ candidate.code }}</span>

          <NTag
            size="small"
            round
            :bordered="false"
            :class="
              isLurk
                ? 'pick-tag-lurk'
                : isBreakout
                  ? 'pick-tag-breakout'
                  : ''
            "
          >
            <template #icon>
              <Sprout v-if="isLurk" :size="12" />
              <Zap v-else-if="isBreakout" :size="12" />
              <Eye v-else :size="12" />
            </template>
            {{ pickStyleLabel(resolvedStyle) }}
          </NTag>
        </div>

        <NTag
          v-if="finalScoreText"
          size="small"
          type="info"
          :bordered="false"
          class="num font-bold shrink-0"
        >
          综合 {{ finalScoreText }} 分
        </NTag>
        <NTag
          v-else
          size="small"
          type="info"
          :bordered="false"
          class="num shrink-0"
        >
          盈亏比 {{ candidate.rrRatio ?? "—" }}
        </NTag>
      </div>

      <div class="row gap-1.5">
        <NTag size="tiny" :bordered="false">
          {{ candidate.sectorName || "未分类板块" }} · {{ cn(candidate.board) }}
        </NTag>
        <NTag
          v-if="candidate.sectorCrowdingStage"
          size="tiny"
          :bordered="false"
          :type="crowdingTagType(candidate.sectorCrowdingStage)"
        >
          {{ cn(candidate.sectorCrowdingStage) }}
        </NTag>
        <NTag
          v-if="candidate.catalystMatched"
          size="tiny"
          type="error"
          :bordered="false"
        >
          <template #icon><Sparkles :size="11" /></template>
          命中产业催化
        </NTag>
        <NTag
          v-if="isRedTrial"
          size="tiny"
          type="error"
          :bordered="false"
          class="font-semibold"
        >
          <template #icon><Flame :size="11" /></template>
          红灯防守 · 轻仓试错 / 等企稳
        </NTag>
      </div>
    </div>

    <!-- 2. 三维度评分分拆进度条 -->
    <div class="bento-inner grid grid-cols-1 sm:grid-cols-3 gap-2.5 num">
      <div class="flex flex-col gap-1">
        <div class="row justify-between text-[12px]">
          <span class="muted-text">量化赛道分</span>
          <strong class="font-semibold">{{
            candidate.sTrack != null ? Number(candidate.sTrack).toFixed(1) : "—"
          }}</strong>
        </div>
        <NProgress
          type="line"
          :percentage="scoreTrack"
          :show-indicator="false"
          :height="6"
          status="success"
        />
      </div>

      <div class="flex flex-col gap-1">
        <div class="row justify-between text-[12px]">
          <span class="muted-text">Kronos 空间分</span>
          <strong class="font-semibold">{{
            candidate.kronosStatus === "UNAVAILABLE"
              ? "技术估算"
              : candidate.sKronos != null
                ? Number(candidate.sKronos).toFixed(1)
                : "—"
          }}</strong>
        </div>
        <NProgress
          type="line"
          :percentage="scoreKronos"
          :show-indicator="false"
          :height="6"
          status="info"
        />
      </div>

      <div class="flex flex-col gap-1">
        <div class="row justify-between text-[12px]">
          <span class="muted-text">AI 置信度分</span>
          <NTag
            v-if="isDegraded || scoreAi == null"
            size="tiny"
            type="warning"
            :bordered="false"
          >
            规则降级
          </NTag>
          <strong v-else class="font-semibold">{{
            Number(candidate.sAi).toFixed(1)
          }}</strong>
        </div>
        <NProgress
          type="line"
          :percentage="isDegraded || scoreAi == null ? 0 : scoreAi"
          :show-indicator="false"
          :height="6"
          :status="isDegraded || scoreAi == null ? 'warning' : 'default'"
        />
      </div>
    </div>

    <!-- 3. AI 投委会终审大白话卡 -->
    <div class="bento-inner flex flex-col gap-2 text-[13px] leading-relaxed">
      <div>
        <span class="font-semibold brand-text mr-1.5">核心入选逻辑</span>
        <span>{{ coreLogic }}</span>
      </div>
      <div>
        <span class="font-semibold warn-text mr-1.5">风险与暗雷排查</span>
        <span>{{ riskAudit }}</span>
      </div>
      <div
        v-if="candidate.catalystSummary"
        class="muted-text text-[12px] pt-1 border-t border-[var(--line)]"
      >
        产业催化：{{ candidate.catalystSummary }}
      </div>
      <div class="row gap-1.5 pt-1">
        <NTag
          v-if="candidate.noticeMissing"
          size="tiny"
          type="warning"
          :bordered="false"
          class="font-semibold"
        >
          <template #icon><AlertTriangle :size="11" /></template>
          近期公告暂缺，下单前请核对
        </NTag>
        <NTag
          size="tiny"
          :bordered="false"
          :type="isDegraded ? 'warning' : 'info'"
        >
          <template #icon>
            <ShieldAlert v-if="isDegraded" :size="11" />
            <Sparkles v-else :size="11" />
          </template>
          {{
            isDegraded
              ? "量化+Kronos 规则降级生成"
              : "AI 投委会终审精读"
          }}
        </NTag>
      </div>
    </div>

    <!-- 4. 四块等宽加粗操作数字 -->
    <div class="bento-inner grid grid-cols-2 gap-3 num">
      <div>
        <span class="metric-label">
          {{ isBreakout ? "明日建议突破确认区间" : "明日建议低吸区间" }}
        </span>
        <span class="metric-value text-[16px]">
          {{ candidate.buyLow ?? "—" }} ~ {{ candidate.buyHigh ?? "—" }}
        </span>
      </div>

      <div>
        <span class="metric-label">建议买入与仓位</span>
        <span class="metric-value text-[16px]">
          {{ candidate.suggestedShares }} 股
        </span>
        <span class="muted-text text-[11px] block">
          约 {{ candidate.suggestedAmount }} 元 · 仓位 {{ positionScaleText }}
        </span>
      </div>

      <div>
        <span class="metric-label">
          <NTooltip v-if="candidate.stopAnchorSource" trigger="hover">
            <template #trigger>
              <span class="underline decoration-dotted cursor-help">
                动态支撑止损价
              </span>
            </template>
            {{ candidate.stopAnchorSource }}
          </NTooltip>
          <template v-else>动态支撑止损价</template>
        </span>
        <span class="metric-value text-[16px]">
          {{ candidate.stopLossPrice ?? "—" }}
          <span
            v-if="candidate.stopLossPct"
            class="down text-[12px] font-semibold ml-1"
          >
            (-{{ Math.abs(Number(candidate.stopLossPct)).toFixed(2) }}%)
          </span>
        </span>
      </div>

      <div>
        <span class="metric-label">
          <NTooltip v-if="candidate.targetFormulaNote" trigger="hover">
            <template #trigger>
              <span class="underline decoration-dotted cursor-help">
                阶段目标价
              </span>
            </template>
            {{ candidate.targetFormulaNote }}
          </NTooltip>
          <template v-else>阶段目标价</template>
        </span>
        <span class="metric-value text-[16px]">
          {{ candidate.targetPrice ?? "—" }}
          <span class="up text-[12px] font-semibold ml-1">
            {{
              candidate.rrRatio
                ? `盈亏比 ${candidate.rrRatio}`
                : signed(candidate.targetGainPct, "%")
            }}
          </span>
        </span>
      </div>
    </div>

    <NAlert
      v-if="candidate.capitalInsufficient"
      type="warning"
      :bordered="false"
    >
      当前可用资金不足买 1 手（100 股）
    </NAlert>

    <!-- 5. 底部动作区 -->
    <div class="row justify-between pt-3 mt-auto border-t border-[var(--line)] gap-2">
      <RouterLink
        :to="'/stock/' + candidate.code"
        class="link-anchor text-[13px]"
      >
        查看 K 线与 AI 审评详情
        <ArrowUpRight :size="14" />
      </RouterLink>

      <div class="row gap-1.5">
        <NButton
          size="small"
          type="primary"
          secondary
          @click="emit('book', candidate)"
        >
          <template #icon><Plus :size="13" /></template>
          已买入 · 5 秒记实盘
        </NButton>
        <NButton
          size="small"
          secondary
          :disabled="watchingBusy"
          @click="emit('watch', candidate)"
        >
          <template #icon><BookmarkPlus :size="13" /></template>
          加入自选观察
        </NButton>
        <NButton
          v-if="showRemoveToday"
          size="small"
          quaternary
          @click="emit('removeToday', candidate)"
        >
          <template #icon><EyeOff :size="13" /></template>
          移出今日观察
        </NButton>
      </div>
    </div>
  </article>
</template>
