<script setup lang="ts">
import { ref, reactive, onScopeDispose, computed, watch } from "vue";
import {
  NButton,
  NTag,
  NSwitch,
  NCollapse,
  NCollapseItem,
  NTooltip,
  NModal,
  NEmpty,
  NAlert,
  NSpin,
} from "naive-ui";
import {
  TrendingUp,
  AlertTriangle,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Plus,
  Zap,
  ArrowUpRight,
  ExternalLink,
  CheckCircle2,
  Eye,
  Flame,
  Sprout,
} from "@lucide/vue";
import { radarApi, useDesk } from "../api";
import type {
  RadarChainItemDto,
  RadarStockCardDto,
  RadarKronosTaskResultDto,
} from "../contract";
import {
  cn,
  tone,
  signed,
  badgeTagType,
  crowdingTagType,
} from "../labels";
import { validUrl } from "../rules";

const props = defineProps<{
  zhTitle: string;
  originalTitle?: string;
  originalSnippet?: string;
  sourceName?: string;
  sourceTypeLabel?: string;
  publishedAt?: string;
  sourceUrl?: string | null;
  plainEssence: string;
  benefitChain: RadarChainItemDto[];
  pressureChain: RadarChainItemDto[];
  anchoredSectors: string[];
  crowdingStage: string;
  crowdingLabel?: string;
  benchmarkLeaders: RadarStockCardDto[];
  coreCandidates: RadarStockCardDto[];
  riskFoldedCandidates: RadarStockCardDto[];
  riskFoldedCount: number;
  llmDegraded: boolean;
  hideUnallowed?: boolean;
}>();

const emit = defineEmits<{
  "update:hideUnallowed": [value: boolean];
}>();

const desk = useDesk();
const localHide = ref(Boolean(props.hideUnallowed));
watch(
  () => props.hideUnallowed,
  (v) => {
    localHide.value = Boolean(v);
  },
);
const hideSwitch = computed({
  get: () => localHide.value,
  set: (v: boolean) => {
    localHide.value = v;
    emit("update:hideUnallowed", v);
  },
});

const addedCodes = reactive<Record<string, boolean>>({});
const busyCodes = reactive<Record<string, boolean>>({});
const kronosState = reactive<
  Record<
    string,
    {
      loading: boolean;
      error?: string;
      result?: RadarKronosTaskResultDto | null;
    }
  >
>({});

const confirmModal = ref<{
  stock: RadarStockCardDto;
  runKronosNow: boolean;
} | null>(null);

const timers = new Map<string, number>();

onScopeDispose(() => {
  for (const id of timers.values()) clearTimeout(id);
  timers.clear();
});

function isInWatchlist(stock: RadarStockCardDto) {
  return Boolean(stock.inWatchlist || addedCodes[stock.code]);
}

function pollKronos(code: string, taskId: string, tries = 0) {
  const prev = timers.get(code);
  if (prev) clearTimeout(prev);
  const timer = window.setTimeout(async () => {
    try {
      const task = await radarApi.getKronosTask(taskId);
      if (task.status === "SUCCESS") {
        kronosState[code] = { loading: false, result: task.result ?? null };
        desk.tell(`${code} Kronos 8 日通道测算完成`);
      } else if (task.status === "FAILED") {
        kronosState[code] = {
          loading: false,
          error: task.errorMessage || "Kronos 测算失败，请稍后重试",
        };
      } else if (tries < 30) {
        pollKronos(code, taskId, tries + 1);
      } else {
        kronosState[code] = {
          loading: false,
          error: "测算耗时较长，请稍后前往单股详情页查看结果",
        };
      }
    } catch (e) {
      kronosState[code] = {
        loading: false,
        error: (e as Error).message || "查询 Kronos 任务失败",
      };
    }
  }, 1200);
  timers.set(code, timer);
}

async function handleQuickAdd(
  stock: RadarStockCardDto,
  runKronosNow: boolean,
  confirmed = false,
) {
  if (!stock.boardAllowed && !confirmed) {
    confirmModal.value = { stock, runKronosNow };
    return;
  }
  confirmModal.value = null;
  busyCodes[stock.code] = true;
  if (runKronosNow) {
    kronosState[stock.code] = { loading: true };
  }
  try {
    const res = await radarApi.quickAddWatchlist({
      code: stock.code,
      runKronosNow,
      confirmUnallowedBoard: confirmed,
    });
    if (res.requiresBoardConfirm && !confirmed) {
      confirmModal.value = { stock, runKronosNow };
      if (runKronosNow) kronosState[stock.code] = { loading: false };
      return;
    }
    if (res.added || res.alreadyExists) {
      addedCodes[stock.code] = true;
    }
    if (res.alreadyExists && !runKronosNow) {
      desk.tell(`「${res.name || stock.name}」已在你的 V1.0 自选观察股中`);
    } else if (res.added && !runKronosNow) {
      desk.tell(
        res.hint ||
          `已将「${res.name || stock.name}」加入 V1.0 自选观察股，将于盘后自动运行 Kronos 预测并纳入低吸盯盘`,
      );
    }
    if (runKronosNow) {
      if (res.immediateResult) {
        kronosState[stock.code] = {
          loading: false,
          result: res.immediateResult,
        };
        desk.tell(`${stock.name} 已加入自选并完成 Kronos 测算`);
      } else if (res.taskId) {
        desk.tell(`已提交 ${stock.name} Kronos 8 日通道测算，正在等待结果…`);
        pollKronos(stock.code, res.taskId);
      } else {
        kronosState[stock.code] = {
          loading: false,
          error: res.hint || "已加入自选，暂无可立即测算的通道数据",
        };
      }
    }
  } catch (e) {
    const msg = (e as Error).message || "加入自选失败，请重试";
    desk.tell(msg);
    if (runKronosNow) {
      kronosState[stock.code] = { loading: false, error: msg };
    }
  } finally {
    busyCodes[stock.code] = false;
  }
}

const visibleBenchmarks = computed(() =>
  hideSwitch.value ? [] : props.benchmarkLeaders,
);

const foldedCount = computed(
  () => props.riskFoldedCandidates.length || props.riskFoldedCount || 0,
);
</script>

<template>
  <div class="flex flex-col gap-4">
    <!-- 区域 A：原文与白话本质 -->
    <section class="bento-card">
      <div class="row justify-between mb-2">
        <div class="row">
          <NTag
            size="small"
            :type="crowdingTagType(crowdingStage)"
            :bordered="false"
          >
            <template #icon>
              <Sprout v-if="crowdingStage === 'LURKING'" :size="13" />
              <Flame v-else-if="crowdingStage === 'MAIN_DIVERGENCE'" :size="13" />
              <AlertTriangle
                v-else-if="crowdingStage === 'OVERHEATED'"
                :size="13"
              />
              <Sparkles v-else :size="13" />
            </template>
            {{ crowdingLabel || cn(crowdingStage) }}
          </NTag>
          <span v-if="sourceTypeLabel || sourceName" class="muted-text">
            {{ [sourceTypeLabel, sourceName].filter(Boolean).join(" · ") }}
          </span>
          <span v-if="publishedAt" class="muted-text num">{{
            publishedAt
          }}</span>
        </div>
        <a
          v-if="sourceUrl && validUrl(sourceUrl)"
          :href="sourceUrl"
          target="_blank"
          rel="noopener noreferrer"
          class="link-anchor text-[12px]"
        >
          查看原文
          <ExternalLink :size="12" />
        </a>
      </div>

      <h3 class="m-0 text-[16px] font-bold leading-snug">{{ zhTitle }}</h3>

      <p
        v-if="originalTitle && originalTitle !== zhTitle"
        class="muted-text mt-1 mb-0"
      >
        原标题：{{ originalTitle }}
      </p>

      <div class="bento-inner mt-3">
        <div class="text-[12px] font-semibold brand-text mb-1">
          一句话白话本质
        </div>
        <div class="text-[14px] leading-relaxed">{{ plainEssence }}</div>
      </div>

      <p v-if="originalSnippet" class="muted-text mt-2 mb-0 leading-relaxed">
        摘录：{{ originalSnippet }}
      </p>

      <div v-if="anchoredSectors.length" class="row mt-3">
        <span class="muted-text">锚定真实同花顺板块：</span>
        <NTag
          v-for="sec in anchoredSectors"
          :key="sec"
          size="small"
          type="info"
          :bordered="false"
        >
          {{ sec }}
        </NTag>
      </div>

      <div v-if="llmDegraded" class="mt-3">
        <NTag size="small" type="warning" :bordered="false">
          <template #icon><Sparkles :size="13" /></template>
          规则引擎生成（大模型暂未连通）
        </NTag>
      </div>
    </section>

    <!-- 区域 B：双向产业链传导对照（防买反） -->
    <section class="bento-grid-2">
      <div class="bento-card border-l-4 border-l-[var(--green)]">
        <div class="row mb-3">
          <TrendingUp :size="17" class="down" />
          <h4 class="m-0 text-[15px] font-bold">受益环节（谁赚钱）</h4>
        </div>
        <NEmpty
          v-if="!benefitChain.length"
          description="暂无明确受益环节"
          size="small"
        />
        <div v-else class="flex flex-col gap-2.5">
          <div
            v-for="item in benefitChain"
            :key="item.segment + item.logic"
            class="bento-inner"
          >
            <div class="font-semibold text-[14px] mb-1">{{ item.segment }}</div>
            <div class="muted-text leading-relaxed mb-2">{{ item.logic }}</div>
            <div v-if="item.sectors.length" class="row">
              <NTag
                v-for="s in item.sectors"
                :key="s"
                size="tiny"
                type="success"
                :bordered="false"
              >
                {{ s }}
              </NTag>
            </div>
          </div>
        </div>
      </div>

      <div class="bento-card border-l-4 border-l-[var(--orange)]">
        <div class="row mb-3">
          <AlertTriangle :size="17" class="warn-text" />
          <h4 class="m-0 text-[15px] font-bold">
            受损 / 承压环节（谁成本变贵，防买反）
          </h4>
        </div>
        <NEmpty
          v-if="!pressureChain.length"
          description="暂无明显承压环节"
          size="small"
        />
        <div v-else class="flex flex-col gap-2.5">
          <div
            v-for="item in pressureChain"
            :key="item.segment + item.logic"
            class="bento-inner"
          >
            <div class="font-semibold text-[14px] mb-1">{{ item.segment }}</div>
            <div class="muted-text leading-relaxed mb-2">{{ item.logic }}</div>
            <div v-if="item.sectors.length" class="row">
              <NTag
                v-for="s in item.sectors"
                :key="s"
                size="tiny"
                type="warning"
                :bordered="false"
              >
                {{ s }}
              </NTag>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- 区域 C：零幻觉核心候选股 + 风向标 + 双快捷按钮 + 风险股默认折叠 -->
    <section class="bento-card">
      <div class="row justify-between mb-3">
        <div class="row">
          <ShieldCheck :size="17" class="brand-text" />
          <h4 class="m-0 text-[15px] font-bold">
            零幻觉真实受益核心股（本地同花顺成分股锚定）
          </h4>
        </div>
        <div class="row">
          <NSwitch v-model:value="hideSwitch" size="small" />
          <span class="text-[13px] muted-text">完全隐藏未开权限板块</span>
        </div>
      </div>

      <!-- 行业风向标 · 未开权限 -->
      <div v-if="visibleBenchmarks.length" class="mb-4">
        <div class="muted-text font-semibold mb-2">
          行业风向标参考（未开权限板块核心龙头，供观察板块强弱）
        </div>
        <div class="flex flex-col gap-2.5">
          <div
            v-for="st in visibleBenchmarks"
            :key="'bm-' + st.code"
            class="bento-inner flex flex-col gap-2 opacity-90"
          >
            <div class="row justify-between">
              <div class="row">
                <NTag size="tiny" :bordered="false" class="num"
                  >#{{ st.rank }}</NTag
                >
                <RouterLink :to="'/stock/' + st.code" class="link-anchor">
                  {{ st.name }}
                  <span class="num muted-text font-normal">{{ st.code }}</span>
                </RouterLink>
                <NTag size="tiny" :bordered="false">
                  <template #icon><Eye :size="11" /></template>
                  {{ st.benchmarkNote || "行业风向标 · 未开权限" }}
                </NTag>
                <NTag size="tiny" :bordered="false">{{ cn(st.board) }}</NTag>
              </div>
              <div class="row num">
                <span class="font-bold">{{ st.latestClose ?? "—" }}</span>
                <span :class="tone(st.change1dPct)">{{
                  signed(st.change1dPct, "%")
                }}</span>
                <span class="muted-text"
                  >10 日 {{ signed(st.return10dPct, "%") }}</span
                >
                <span class="muted-text">RS {{ st.rsRatio ?? "—" }}</span>
              </div>
            </div>

            <div class="row justify-between">
              <div class="row">
                <NTooltip
                  v-for="b in st.badges"
                  :key="b.key + b.label"
                  :disabled="!b.detail"
                >
                  <template #trigger>
                    <NTag
                      size="tiny"
                      :type="badgeTagType(b.tone)"
                      :bordered="false"
                    >
                      <template #icon>
                        <ShieldAlert v-if="b.tone === 'DANGER'" :size="11" />
                        <AlertTriangle
                          v-else-if="b.tone === 'WARNING'"
                          :size="11"
                        />
                        <CheckCircle2
                          v-else-if="b.tone === 'POSITIVE'"
                          :size="11"
                        />
                        <Sparkles v-else :size="11" />
                      </template>
                      {{ b.label }}
                    </NTag>
                  </template>
                  {{ b.detail }}
                </NTooltip>
              </div>
              <div class="row">
                <NButton
                  size="tiny"
                  :loading="busyCodes[st.code]"
                  @click="handleQuickAdd(st, false)"
                >
                  <template #icon><Plus :size="12" /></template>
                  {{ isInWatchlist(st) ? "已在自选池" : "+ 加入自选池" }}
                </NButton>
                <NButton
                  size="tiny"
                  secondary
                  type="primary"
                  :loading="busyCodes[st.code] || kronosState[st.code]?.loading"
                  @click="handleQuickAdd(st, true)"
                >
                  <template #icon><Zap :size="12" /></template>
                  {{
                    isInWatchlist(st)
                      ? "立即重算 Kronos"
                      : "加入自选并立即测算 Kronos"
                  }}
                </NButton>
              </div>
            </div>

            <!-- 就地 Kronos 回显 -->
            <div
              v-if="kronosState[st.code]"
              class="p-2.5 rounded-lg border border-[var(--line)] bg-[var(--paper)]"
            >
              <div v-if="kronosState[st.code].loading" class="row">
                <NSpin size="small" />
                <span class="muted-text"
                  >正在通过 M4 MPS 测算 Kronos 8 日通道…</span
                >
              </div>
              <NAlert
                v-else-if="kronosState[st.code].error"
                type="warning"
                :bordered="false"
              >
                {{ kronosState[st.code].error }}
              </NAlert>
              <div
                v-else-if="kronosState[st.code].result"
                class="row justify-between num"
              >
                <div class="row">
                  <NTag size="tiny" type="success" :bordered="false">
                    Kronos · {{ cn(kronosState[st.code].result!.deviceUsed) }}
                  </NTag>
                  <span
                    >低吸区间
                    <b>{{ kronosState[st.code].result!.buyLow ?? "—" }} ~
                      {{ kronosState[st.code].result!.buyHigh ?? "—" }}</b></span
                  >
                  <span
                    >止损
                    <b class="down">{{
                      kronosState[st.code].result!.stopLossPrice ?? "—"
                    }}</b></span
                  >
                  <span
                    >8 日目标
                    <b class="up">{{
                      kronosState[st.code].result!.targetPrice ?? "—"
                    }}</b></span
                  >
                  <span
                    >盈亏比
                    <b class="brand-text">{{
                      kronosState[st.code].result!.rrRatio ?? "—"
                    }}</b></span
                  >
                </div>
                <RouterLink :to="'/stock/' + st.code" class="link-anchor text-[12px]">
                  跳转单股详情
                  <ArrowUpRight :size="13" />
                </RouterLink>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 主推可买核心候选股 -->
      <NEmpty
        v-if="!coreCandidates.length"
        description="该板块当前暂无低位健康核心股（可能整体已处于高位爆炒或存在暗雷），可谨慎展开下方风险折叠区查看原因"
        size="small"
      />

      <div v-else class="flex flex-col gap-3">
        <article
          v-for="st in coreCandidates"
          :key="st.code"
          class="bento-inner flex flex-col gap-2.5"
        >
          <div class="row justify-between">
            <div class="row">
              <NTag size="small" type="primary" :bordered="false" class="num">
                #{{ st.rank }} · {{ st.score }} 分
              </NTag>
              <RouterLink :to="'/stock/' + st.code" class="link-anchor text-[15px]">
                {{ st.name }}
                <span class="num muted-text font-normal text-[13px]">{{
                  st.code
                }}</span>
              </RouterLink>
              <NTag size="tiny" :bordered="false">{{ cn(st.board) }}</NTag>
              <NTag size="tiny" :bordered="false">{{ st.sectorName }}</NTag>
            </div>
            <div class="row num">
              <span class="font-bold text-[15px]">{{
                st.latestClose ?? "—"
              }}</span>
              <span class="font-semibold" :class="tone(st.change1dPct)">{{
                signed(st.change1dPct, "%")
              }}</span>
              <span class="muted-text"
                >10 日 {{ signed(st.return10dPct, "%") }}</span
              >
              <span class="muted-text">RS {{ st.rsRatio ?? "—" }}</span>
              <span v-if="st.avgTurnover20d" class="muted-text"
                >20 日均额 {{ st.avgTurnover20d }}</span
              >
            </div>
          </div>

          <div class="row justify-between">
            <div class="row">
              <NTooltip
                v-for="b in st.badges"
                :key="b.key + b.label"
                :disabled="!b.detail"
              >
                <template #trigger>
                  <NTag
                    size="small"
                    :type="badgeTagType(b.tone)"
                    :bordered="false"
                  >
                    <template #icon>
                      <ShieldAlert v-if="b.tone === 'DANGER'" :size="12" />
                      <AlertTriangle
                        v-else-if="b.tone === 'WARNING'"
                        :size="12"
                      />
                      <CheckCircle2
                        v-else-if="b.tone === 'POSITIVE'"
                        :size="12"
                      />
                      <Sparkles v-else :size="12" />
                    </template>
                    {{ b.label }}
                  </NTag>
                </template>
                {{ b.detail }}
              </NTooltip>
            </div>

            <div class="row">
              <NButton
                size="small"
                :loading="busyCodes[st.code]"
                @click="handleQuickAdd(st, false)"
              >
                <template #icon><Plus :size="13" /></template>
                {{ isInWatchlist(st) ? "已在自选池" : "+ 加入自选池" }}
              </NButton>
              <NButton
                size="small"
                type="primary"
                :loading="busyCodes[st.code] || kronosState[st.code]?.loading"
                @click="handleQuickAdd(st, true)"
              >
                <template #icon><Zap :size="13" /></template>
                {{
                  isInWatchlist(st)
                    ? "立即重算 Kronos"
                    : "加入自选并立即测算 Kronos"
                }}
              </NButton>
            </div>
          </div>

          <!-- 就地 Kronos 回显区 -->
          <div
            v-if="kronosState[st.code]"
            class="p-3 rounded-lg border border-[var(--line)] bg-[var(--paper)]"
          >
            <div v-if="kronosState[st.code].loading" class="row">
              <NSpin size="small" />
              <span class="muted-text"
                >正在调用 M4 MPS Kronos 测算 8 日概率通道与低吸区间…</span
              >
            </div>
            <NAlert
              v-else-if="kronosState[st.code].error"
              type="warning"
              :bordered="false"
            >
              {{ kronosState[st.code].error }}
            </NAlert>
            <div
              v-else-if="kronosState[st.code].result"
              class="row justify-between num"
            >
              <div class="row">
                <NTag size="small" type="success" :bordered="false">
                  <template #icon><Zap :size="12" /></template>
                  Kronos · {{ cn(kronosState[st.code].result!.deviceUsed) }}
                </NTag>
                <span
                  >低吸区间
                  <b class="brand-text"
                    >{{ kronosState[st.code].result!.buyLow ?? "—" }} ~
                    {{ kronosState[st.code].result!.buyHigh ?? "—" }}</b
                  ></span
                >
                <span
                  >铁律止损
                  <b class="down">{{
                    kronosState[st.code].result!.stopLossPrice ?? "—"
                  }}</b></span
                >
                <span
                  >8 日目标
                  <b class="up">{{
                    kronosState[st.code].result!.targetPrice ?? "—"
                  }}</b></span
                >
                <span
                  >盈亏比
                  <b class="brand-text">{{
                    kronosState[st.code].result!.rrRatio ?? "—"
                  }}</b></span
                >
              </div>
              <RouterLink :to="'/stock/' + st.code" class="link-anchor text-[13px]">
                跳转单股详情
                <ArrowUpRight :size="14" />
              </RouterLink>
            </div>
          </div>
        </article>
      </div>

      <!-- 底部自动折叠风险股区（默认收起） -->
      <div v-if="foldedCount > 0" class="mt-4 pt-3 border-t border-[var(--line)]">
        <NCollapse :default-expanded-names="[]">
          <NCollapseItem
            name="riskFolded"
            :title="`已自动折叠 ${foldedCount} 只高位爆炒/解禁暗雷/未过排雷风险股（点击谨慎展开查看原因）`"
          >
            <div class="flex flex-col gap-2">
              <div
                v-for="rf in riskFoldedCandidates"
                :key="'rf-' + rf.code"
                class="bento-inner flex flex-col gap-1.5"
              >
                <div class="row justify-between">
                  <div class="row">
                    <RouterLink :to="'/stock/' + rf.code" class="link-anchor">
                      {{ rf.name }}
                      <span class="num muted-text font-normal">{{
                        rf.code
                      }}</span>
                    </RouterLink>
                    <NTag size="tiny" :bordered="false">{{
                      cn(rf.board)
                    }}</NTag>
                    <NTag size="tiny" type="error" :bordered="false">
                      <template #icon><ShieldAlert :size="11" /></template>
                      {{ cn(rf.positionStage) }}
                    </NTag>
                  </div>
                  <div class="row num muted-text">
                    <span>现价 {{ rf.latestClose ?? "—" }}</span>
                    <span :class="tone(rf.return10dPct)"
                      >10 日 {{ signed(rf.return10dPct, "%") }}</span
                    >
                  </div>
                </div>
                <div class="row">
                  <NTag
                    v-for="reason in rf.foldReasons"
                    :key="reason"
                    size="tiny"
                    type="error"
                    :bordered="false"
                  >
                    {{ reason }}
                  </NTag>
                  <NTag
                    v-for="b in rf.badges"
                    :key="b.key + b.label"
                    size="tiny"
                    :type="badgeTagType(b.tone)"
                    :bordered="false"
                  >
                    {{ b.label }}
                  </NTag>
                </div>
              </div>
            </div>
          </NCollapseItem>
        </NCollapse>
      </div>
    </section>

    <!-- 未开权限板块二次确认弹窗 -->
    <NModal
      :show="Boolean(confirmModal)"
      preset="dialog"
      title="未开权限板块观察确认"
      positive-text="确认加入自选"
      negative-text="取消"
      @positive-click="
        confirmModal &&
          handleQuickAdd(confirmModal.stock, confirmModal.runKronosNow, true)
      "
      @negative-click="confirmModal = null"
      @close="confirmModal = null"
    >
      <p v-if="confirmModal" class="m-0 leading-relaxed">
        「{{ confirmModal.stock.name }}」属于当前未开启的「{{
          cn(confirmModal.stock.board)
        }}」，是否仍加入自选仅作观察？
      </p>
    </NModal>
  </div>
</template>
