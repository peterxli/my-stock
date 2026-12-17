<script setup lang="ts">
import { computed, onScopeDispose, reactive, ref } from "vue";
import {
  NAlert,
  NButton,
  NCheckbox,
  NEmpty,
  NInput,
  NModal,
  NSpin,
  NTag,
} from "naive-ui";
import {
  Eye,
  Plus,
  RotateCcw,
  Save,
  Search as SearchIcon,
  ShieldCheck,
  Trash2,
  Zap,
} from "@lucide/vue";
import { api, radarApi, useDesk } from "./api";
import { listing } from "./list";
import { cn } from "./labels";
import { checkPrice } from "./rules";
import type {
  RadarKronosTaskResultDto,
  StockSearchItemDto,
  WatchlistItemDto,
  WatchlistUpdateRequest,
} from "./contract";
import Search from "./Search.vue";
import Pager from "./Pager.vue";
import State from "./State.vue";

const desk = useDesk();
const show = ref(false);
const pending = ref<{ stock: StockSearchItemDto; runKronosNow: boolean }>();
const selectedStock = ref<StockSearchItemDto | null>(null);
const removeTarget = ref<string | null>(null);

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
const timers = new Map<string, number>();

onScopeDispose(() => {
  for (const id of timers.values()) clearTimeout(id);
  timers.clear();
});

const {
  data,
  error,
  loading,
  retry,
  page,
  pages,
  size,
  draft,
  reset,
  search,
} = listing<WatchlistItemDto>({ keyword: "" }, (q) =>
  api("listWatchlist", {
    ...q,
    page: Number(q.page),
    pageSize: Number(q.pageSize) as 50 | 200,
  }),
);

const allowedItems = computed(() =>
  (data.value?.items ?? []).filter((s) => s.boardAllowed),
);
const unallowedItems = computed(() =>
  (data.value?.items ?? []).filter((s) => !s.boardAllowed),
);

const fields = {
  customBuyLow: "低吸下限",
  customBuyHigh: "低吸上限",
  customStopLoss: "自定义止损",
  customTargetPrice: "目标价",
} as const;

function pollKronos(code: string, taskId: string, tries = 0) {
  const prev = timers.get(code);
  if (prev) clearTimeout(prev);
  const timer = window.setTimeout(async () => {
    try {
      const task = await radarApi.getKronosTask(taskId);
      if (task.status === "SUCCESS") {
        kronosState[code] = { loading: false, result: task.result ?? null };
        desk.tell(`${code} Kronos 8 日通道测算完成`);
        retry();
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

function onPick(s: StockSearchItemDto) {
  selectedStock.value = s;
  pending.value = undefined;
}

function add(
  s: StockSearchItemDto,
  runKronosNow = false,
  confirmed = false,
) {
  if (!s.boardAllowed && !confirmed) {
    pending.value = { stock: s, runKronosNow };
    return;
  }
  pending.value = undefined;
  if (!runKronosNow) {
    desk.act(async () => {
      await api("addWatchlistItem", {
        body: { code: s.code, intradayWatchEnabled: s.boardAllowed },
      });
      selectedStock.value = null;
      show.value = false;
      reset();
      return "已添加 " + s.name;
    });
    return;
  }
  kronosState[s.code] = { loading: true };
  desk.act(async () => {
    const res = await radarApi.quickAddWatchlist({
      code: s.code,
      runKronosNow: true,
      confirmUnallowedBoard: confirmed,
    });
    if (res.requiresBoardConfirm && !confirmed) {
      pending.value = { stock: s, runKronosNow: true };
      kronosState[s.code] = { loading: false };
      return "请确认是否加入未开权限板块自选";
    }
    selectedStock.value = null;
    show.value = false;
    reset();
    if (res.immediateResult) {
      kronosState[s.code] = { loading: false, result: res.immediateResult };
      return `${res.name || s.name} 已加入自选并完成单票 Kronos 预测`;
    }
    if (res.taskId) {
      pollKronos(s.code, res.taskId);
      return `${res.name || s.name} 已加入自选，正在后台跑单票 Kronos 预测…`;
    }
    kronosState[s.code] = { loading: false };
    return res.hint || `已添加 ${s.name}`;
  });
}

function runSingleKronos(s: WatchlistItemDto) {
  kronosState[s.code] = { loading: true };
  desk.act(async () => {
    const res = await radarApi.quickAddWatchlist({
      code: s.code,
      runKronosNow: true,
      confirmUnallowedBoard: !s.boardAllowed,
    });
    if (res.immediateResult) {
      kronosState[s.code] = { loading: false, result: res.immediateResult };
      retry();
      return `${s.name} 单票 Kronos 预测已完成`;
    }
    if (res.taskId) {
      pollKronos(s.code, res.taskId);
      return `已提交 ${s.name} 单票 Kronos 预测，完成后自动回显`;
    }
    kronosState[s.code] = { loading: false };
    return res.hint || "已触发预测";
  });
}

function save(s: WatchlistItemDto) {
  const body: WatchlistUpdateRequest = {
    intradayWatchEnabled: s.intradayWatchEnabled,
  };
  for (const k of Object.keys(fields) as (keyof typeof fields)[]) {
    const raw = s[k] == null ? "" : String(s[k]).trim();
    if (raw) {
      const err = checkPrice(raw, fields[k]);
      if (err) return desk.tell(err);
    }
    body[k] = raw || null;
  }
  if (
    body.customBuyLow &&
    body.customBuyHigh &&
    +body.customBuyLow > +body.customBuyHigh
  )
    return desk.tell("低吸下限不得高于上限");
  desk.act(async () => {
    await api("updateWatchlistItem", { code: s.code, body });
    retry();
  });
}

function confirmRemove() {
  const code = removeTarget.value;
  if (!code) return;
  removeTarget.value = null;
  desk.act(async () => {
    await api("deleteWatchlistItem", { code });
    retry();
  });
}
</script>

<template>
  <section class="bento-card">
    <form class="row mb-3" @submit.prevent="search">
      <NInput
        v-model:value="draft.keyword"
        placeholder="股票代码 / 名称"
        clearable
        size="small"
        style="width: 210px"
        :input-props="{ 'aria-label': '查询自选' }"
      >
        <template #prefix>
          <SearchIcon :size="14" class="muted-text" />
        </template>
      </NInput>
      <NButton attr-type="submit" size="small">查询</NButton>
      <NButton size="small" @click="reset">
        <template #icon><RotateCcw :size="13" /></template>
        重置
      </NButton>
      <NButton
        size="small"
        type="primary"
        class="desktop-push"
        @click="show = !show"
      >
        <template #icon><Plus :size="14" /></template>
        添加自选股
      </NButton>
    </form>

    <div v-if="show" class="bento-inner mb-3 flex flex-col gap-2.5">
      <Search
        @pick="onPick"
        @typing="
          pending = undefined;
          selectedStock = null;
        "
      />
      <div
        v-if="selectedStock"
        class="row justify-between pt-2 border-t border-[var(--line)]"
      >
        <div class="row">
          <span class="font-bold">{{ selectedStock.name }}</span>
          <span class="muted-text num">{{ selectedStock.code }}</span>
          <NTag
            size="tiny"
            :bordered="false"
            :type="selectedStock.boardAllowed ? 'success' : 'warning'"
          >
            {{ cn(selectedStock.board)
            }}{{ selectedStock.boardAllowed ? " · 已开权限" : " · 仅观察" }}
          </NTag>
        </div>
        <div class="row gap-2">
          <NButton
            size="small"
            secondary
            @click="add(selectedStock, false)"
          >
            <template #icon><Plus :size="13" /></template>
            仅加入自选
          </NButton>
          <NButton
            size="small"
            type="primary"
            @click="add(selectedStock, true)"
          >
            <template #icon><Zap :size="13" /></template>
            加入自选并立即单票跑 Kronos
          </NButton>
        </div>
      </div>
    </div>

    <NAlert v-if="pending" type="warning" class="mb-3">
      <div class="row justify-between">
        <span>
          该股属于当前未开启的「{{ cn(pending.stock.board) }}」，系统照常提供 Kronos 预测与 AI 体检供观察，不占用每日精选推荐名额。是否确认加入？
        </span>
        <div class="row">
          <NButton
            size="tiny"
            type="warning"
            @click="add(pending.stock, pending.runKronosNow, true)"
          >
            确认加入 {{ pending.stock.name }}
          </NButton>
          <NButton size="tiny" @click="pending = undefined">取消</NButton>
        </div>
      </div>
    </NAlert>

    <State :error="error" :loading="loading" :retry="retry" />

    <template v-if="data">
      <NEmpty
        v-if="!data.total"
        description="还没有添加自选观察股 / 点击「添加自选股」，盘后将自动用 Kronos 与大模型帮你一并体检和评估"
      />

      <div v-else class="flex flex-col gap-5">
        <!-- 分区 1：已开权限自选 -->
        <div v-if="allowedItems.length" class="flex flex-col gap-3">
          <div class="row gap-2">
            <NTag size="small" type="success" :bordered="false">
              <template #icon><ShieldCheck :size="13" /></template>
              已开权限自选
            </NTag>
            <span class="muted-text text-[12px] num">
              共 {{ allowedItems.length }} 只 · 纳入独立自选体检并支持盘中盯盘
            </span>
          </div>

          <form
            v-for="s in allowedItems"
            :key="s.code"
            class="bento-inner line flex flex-col gap-3"
            novalidate
            @submit.prevent="save(s)"
          >
            <div class="row justify-between">
              <div class="row">
                <RouterLink :to="'/stock/' + s.code" class="link-anchor">
                  {{ s.name }}
                  <span class="num muted-text font-normal">{{ s.code }}</span>
                </RouterLink>
                <NTag size="tiny" type="success" :bordered="false">
                  {{ cn(s.board) }} · 已开权限自选
                </NTag>
              </div>
              <div class="row num muted-text text-[12px]">
                <span>现价 {{ s.latestPrice ?? "—" }}</span>
                <span>· 动态盈亏比 {{ s.latestRrRatio ?? "—" }}</span>
              </div>
            </div>

            <div class="grid grid-cols-2 md:grid-cols-4 gap-2.5">
              <div
                v-for="(label, k) in fields"
                :key="k"
                class="field-item"
              >
                <span class="field-label">{{ label }}</span>
                <NInput
                  size="small"
                  class="short"
                  :value="s[k] ?? ''"
                  :input-props="{
                    inputmode: 'decimal',
                    pattern: '[0-9]+([.][0-9]{1,4})?',
                    'aria-label': label,
                  }"
                  @update:value="(v: string) => (s[k] = v)"
                />
              </div>
            </div>

            <!-- 单票 Kronos 实时轮询回显 -->
            <div
              v-if="kronosState[s.code]"
              class="rounded-lg border border-[var(--line)] px-3 py-2 text-[12px] num"
            >
              <div v-if="kronosState[s.code].loading" class="row gap-2">
                <NSpin size="small" />
                <span>正在执行单票 Kronos 8 日通道测算…</span>
              </div>
              <div
                v-else-if="kronosState[s.code].error"
                class="warn-text"
              >
                {{ kronosState[s.code].error }}
              </div>
              <div
                v-else-if="kronosState[s.code].result"
                class="row gap-3"
              >
                <NTag size="tiny" type="info" :bordered="false">
                  Kronos 最新测算
                </NTag>
                <span>
                  区间 {{ kronosState[s.code].result?.buyLow ?? "—" }} ~
                  {{ kronosState[s.code].result?.buyHigh ?? "—" }}
                </span>
                <span>
                  止损 {{ kronosState[s.code].result?.stopLossPrice ?? "—" }}
                </span>
                <span>
                  目标 {{ kronosState[s.code].result?.targetPrice ?? "—" }}
                </span>
                <span class="brand-text font-semibold">
                  盈亏比 {{ kronosState[s.code].result?.rrRatio ?? "—" }}
                </span>
              </div>
            </div>

            <div class="row justify-between pt-2 border-t border-[var(--line)]">
              <NCheckbox v-model:checked="s.intradayWatchEnabled">
                纳入明日盘中低吸盯盘
              </NCheckbox>
              <div class="row">
                <NButton
                  size="small"
                  secondary
                  type="info"
                  :loading="Boolean(kronosState[s.code]?.loading)"
                  @click="runSingleKronos(s)"
                >
                  <template #icon><Zap :size="13" /></template>
                  单票跑 Kronos
                </NButton>
                <NButton
                  attr-type="submit"
                  size="small"
                  type="primary"
                  secondary
                >
                  <template #icon><Save :size="13" /></template>
                  保存
                </NButton>
                <NButton
                  size="small"
                  quaternary
                  type="error"
                  @click="removeTarget = s.code"
                >
                  <template #icon><Trash2 :size="13" /></template>
                  移除
                </NButton>
              </div>
            </div>
          </form>
        </div>

        <!-- 分区 2：未开权限自选（仅观察·不占每日精选名额） -->
        <div v-if="unallowedItems.length" class="flex flex-col gap-3">
          <div class="row gap-2">
            <NTag size="small" type="warning" :bordered="false">
              <template #icon><Eye :size="13" /></template>
              未开权限自选（仅观察·不占每日精选名额）
            </NTag>
            <span class="muted-text text-[12px] num">
              共 {{ unallowedItems.length }} 只
            </span>
          </div>

          <form
            v-for="s in unallowedItems"
            :key="s.code"
            class="bento-inner line flex flex-col gap-3"
            novalidate
            @submit.prevent="save(s)"
          >
            <div class="row justify-between">
              <div class="row">
                <RouterLink :to="'/stock/' + s.code" class="link-anchor">
                  {{ s.name }}
                  <span class="num muted-text font-normal">{{ s.code }}</span>
                </RouterLink>
                <NTag size="tiny" type="warning" :bordered="false">
                  {{ cn(s.board) }} · 仅观察·不占每日精选名额
                </NTag>
              </div>
              <div class="row num muted-text text-[12px]">
                <span>现价 {{ s.latestPrice ?? "—" }}</span>
                <span>· 动态盈亏比 {{ s.latestRrRatio ?? "—" }}</span>
              </div>
            </div>

            <div class="muted-text text-[12px]">
              该股属于当前未开启的「{{ cn(s.board) }}」，系统照常提供 Kronos 预测与 AI 体检供观察，不占用每日精选推荐名额
            </div>

            <div class="grid grid-cols-2 md:grid-cols-4 gap-2.5">
              <div
                v-for="(label, k) in fields"
                :key="k"
                class="field-item"
              >
                <span class="field-label">{{ label }}</span>
                <NInput
                  size="small"
                  class="short"
                  :value="s[k] ?? ''"
                  :input-props="{
                    inputmode: 'decimal',
                    pattern: '[0-9]+([.][0-9]{1,4})?',
                    'aria-label': label,
                  }"
                  @update:value="(v: string) => (s[k] = v)"
                />
              </div>
            </div>

            <div
              v-if="kronosState[s.code]"
              class="rounded-lg border border-[var(--line)] px-3 py-2 text-[12px] num"
            >
              <div v-if="kronosState[s.code].loading" class="row gap-2">
                <NSpin size="small" />
                <span>正在执行单票 Kronos 8 日通道测算…</span>
              </div>
              <div v-else-if="kronosState[s.code].error" class="warn-text">
                {{ kronosState[s.code].error }}
              </div>
              <div v-else-if="kronosState[s.code].result" class="row gap-3">
                <NTag size="tiny" type="info" :bordered="false">
                  Kronos 最新测算
                </NTag>
                <span>
                  区间 {{ kronosState[s.code].result?.buyLow ?? "—" }} ~
                  {{ kronosState[s.code].result?.buyHigh ?? "—" }}
                </span>
                <span>
                  止损 {{ kronosState[s.code].result?.stopLossPrice ?? "—" }}
                </span>
                <span>
                  目标 {{ kronosState[s.code].result?.targetPrice ?? "—" }}
                </span>
                <span class="brand-text font-semibold">
                  盈亏比 {{ kronosState[s.code].result?.rrRatio ?? "—" }}
                </span>
              </div>
            </div>

            <div class="row justify-between pt-2 border-t border-[var(--line)]">
              <NCheckbox v-model:checked="s.intradayWatchEnabled">
                纳入明日盘中观察提醒
              </NCheckbox>
              <div class="row">
                <NButton
                  size="small"
                  secondary
                  type="info"
                  :loading="Boolean(kronosState[s.code]?.loading)"
                  @click="runSingleKronos(s)"
                >
                  <template #icon><Zap :size="13" /></template>
                  单票跑 Kronos
                </NButton>
                <NButton
                  attr-type="submit"
                  size="small"
                  type="primary"
                  secondary
                >
                  <template #icon><Save :size="13" /></template>
                  保存
                </NButton>
                <NButton
                  size="small"
                  quaternary
                  type="error"
                  @click="removeTarget = s.code"
                >
                  <template #icon><Trash2 :size="13" /></template>
                  移除
                </NButton>
              </div>
            </div>
          </form>
        </div>
      </div>

      <Pager
        v-model:page="page"
        v-model:size="size"
        :pages="pages"
        :total="data.total"
      />
    </template>

    <NModal
      :show="Boolean(removeTarget)"
      preset="dialog"
      type="warning"
      title="移出自选确认"
      positive-text="确认移除"
      negative-text="取消"
      @positive-click="confirmRemove"
      @negative-click="removeTarget = null"
      @close="removeTarget = null"
    >
      <p class="m-0">确定移出自选观察股？</p>
    </NModal>
  </section>
</template>
