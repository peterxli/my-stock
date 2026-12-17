<script setup lang="ts">
import { ref, computed, watch } from "vue";
import { NButton, NTag, NAlert, NEmpty } from "naive-ui";
import {
  RefreshCw,
  Play,
  Globe,
  TrendingUp,
  TrendingDown,
  Minus,
  ArrowRight,
  ArrowUpRight,
  Flame,
  ShieldCheck,
  AlertTriangle,
  Plus,
  EyeOff,
  ChevronDown,
  ChevronUp,
} from "@lucide/vue";
import { api, resource, useDesk, poll } from "./api";
import {
  cn,
  temperature,
  tone,
  signed,
  macroRegimeLabel,
} from "./labels";
import State from "./State.vue";
import Positions from "./Positions.vue";
import Sentinel from "./Sentinel.vue";
import Summary from "./Summary.vue";

const desk = useDesk();
const expanded = ref(false);
const running = ref(false);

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

const picks = computed(
  () =>
    d.value?.topCandidates.filter(
      (x) => !x.removedFromToday && x.tier === "TOP_PICK",
    ) ?? [],
);

watch(() => desk.revision, retry);
watch(red, () => (expanded.value = false));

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
    const r = await api("triggerFunnelRun");
    running.value = r.status === "RUNNING";
    retry();
    return "盘后选股 · " + cn(r.status);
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

    <NAlert v-if="red" type="error" class="mt-3">
      大盘处于防守期，已自动暂停新买点推荐，请专注现有持仓止损保护
    </NAlert>

    <Positions :items="d.positions" />

    <h2 class="section-heading">
      <span>今日精选作战清单</span>
      <RouterLink to="/screener" class="link-anchor text-[13px]">
        查看选股漏斗
        <ArrowRight :size="14" />
      </RouterLink>
    </h2>

    <NAlert v-if="t?.level === 'YELLOW'" type="warning" class="mb-3">
      震荡期仅保留高安全垫回调低吸标的，建议总仓位不超 50%
    </NAlert>

    <NAlert v-if="red" type="error" class="mb-3 danger">
      <div class="row justify-between">
        <span>
          当前市场温度为「红灯·防守期」，系统已自动暂停推送新买点，仅专注保护现有持仓
        </span>
        <NButton
          size="small"
          secondary
          type="error"
          :aria-expanded="expanded"
          @click="expanded = !expanded"
        >
          <template #icon>
            <ChevronUp v-if="expanded" :size="14" />
            <ChevronDown v-else :size="14" />
          </template>
          {{ expanded ? "收起" : "仍要查看候选参考" }}
        </NButton>
      </div>
    </NAlert>

    <NAlert v-if="red && expanded && picks.length" type="warning" class="mb-3">
      红灯防守参考 · 不触发盘中低吸推送
    </NAlert>

    <div v-if="(!red || expanded) && !picks.length" class="bento-card">
      <NEmpty
        :description="
          red
            ? '红灯防守期已跳过新买点推荐'
            : d.candidateEmptyReason === 'NOT_RUN_YET'
              ? cn('NOT_RUN_YET')
              : d.topCandidates.length
                ? '已移出今日观察'
                : '今日无高胜算机会，建议观望 · ' + cn('NO_QUALIFIED_STOCK')
        "
      />
    </div>

    <div v-else-if="t && (!red || expanded)" class="bento-grid">
      <article
        v-for="c in picks"
        :key="c.id"
        class="bento-card flex flex-col gap-3"
      >
        <div class="row justify-between">
          <div class="row">
            <h3 class="m-0 text-[16px] font-bold">{{ c.name }}</h3>
            <span class="muted-text num">{{ c.code }}</span>
          </div>
          <NTag size="small" type="info" :bordered="false" class="num">
            盈亏比 {{ c.rrRatio ?? "—" }}
          </NTag>
        </div>

        <div class="row">
          <NTag size="tiny" :bordered="false">
            {{ c.sectorName }} · {{ cn(c.board) }}
          </NTag>
          <span class="muted-text">
            {{ cn(c.patternType) }} · {{ cn(c.source) }}
          </span>
        </div>

        <div class="bento-inner grid grid-cols-2 gap-3 num">
          <div>
            <span class="metric-label">建议低吸区间</span>
            <span class="metric-value text-[17px]">
              {{ c.buyLow ?? "—" }} ~ {{ c.buyHigh ?? "—" }}
            </span>
          </div>
          <div>
            <span class="metric-label"
              >建议买入 · 约 {{ c.suggestedAmount }} 元</span
            >
            <span class="metric-value text-[17px]">{{ c.suggestedShares }} 股</span>
          </div>
          <div>
            <span class="metric-label">铁律止损价</span>
            <span class="metric-value text-[17px]">
              {{ c.stopLossPrice ?? "—" }}
              <span v-if="c.stopLossPct" class="down text-[13px] ml-1">
                -{{ Math.abs(+c.stopLossPct) }}%
              </span>
            </span>
          </div>
          <div>
            <span class="metric-label">第一目标价</span>
            <span class="metric-value text-[17px]">
              {{ c.targetPrice ?? "—" }}
              <span class="up text-[13px] ml-1">
                {{ signed(c.targetGainPct, "%") }}
              </span>
            </span>
          </div>
        </div>

        <NAlert v-if="c.capitalInsufficient" type="warning" :bordered="false">
          当前可用资金不足买 1 手（100 股）
        </NAlert>

        <Summary :item="c" />

        <div class="row pt-3 mt-auto border-t border-[var(--line)]">
          <RouterLink :to="'/stock/' + c.code" class="link-anchor text-[13px]">
            查看 K 线与 Kronos 预测
            <ArrowUpRight :size="14" />
          </RouterLink>
          <div class="row ml-auto">
            <NButton size="small" type="primary" secondary @click="desk.book(c)">
              <template #icon><Plus :size="13" /></template>
              已买入 · 5 秒记账
            </NButton>
            <NButton
              size="small"
              quaternary
              @click="
                desk.act(async () => {
                  await api('toggleCandidateWatch', {
                    candidateId: c.id,
                    body: {
                      removedFromToday: true,
                      intradayWatchEnabled: false,
                    },
                  });
                  retry();
                })
              "
            >
              <template #icon><EyeOff :size="13" /></template>
              移出今日观察
            </NButton>
          </div>
        </div>
      </article>
    </div>
  </template>
</template>
