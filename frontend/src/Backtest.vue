<script setup lang="ts">
import { computed, onScopeDispose, ref, shallowRef, watch } from "vue";
import {
  NButton,
  NSelect,
  NDatePicker,
  NInput,
  NInputNumber,
  NCheckbox,
  NCheckboxGroup,
  NProgress,
  NAlert,
  NEmpty,
} from "naive-ui";
import { Play } from "@lucide/vue";
import { api, date, resource, useDesk } from "./api";
import { board, cn } from "./labels";
import { listing } from "./list";
import { monthsAgo, periodError } from "./performance";
import type {
  BacktestRunDto,
  BacktestCreateRequest,
  BoardCode,
} from "./contract";
import State from "./State.vue";
import Pager from "./Pager.vue";
import Replay from "./Replay.vue";
import Performance from "./Performance.vue";

const desk = useDesk();

const form = ref<Required<BacktestCreateRequest>>({
  mode: "FAST_DISCIPLINE",
  startDate: monthsAgo(date(), 12),
  endDate: date(),
  initialCapital: "100000",
  boards: [],
  maxSinglePositionPct: "30",
  stopLossPct: "7",
  trailingActivatePct: "8",
  trailingDrawdownPct: "3",
  timeStopTradingDays: 10,
  enableTemperatureGate: true,
});

const modeOptions = [
  { label: "快速纪律回测 · 1–2 年", value: "FAST_DISCIPLINE" },
  { label: "完整 Kronos AI · 1–3 个月", value: "FULL_KRONOS_AI" },
];

const fields = [
  ["initialCapital", "初始资金（元）"],
  ["maxSinglePositionPct", "单票仓位上限 %"],
  ["stopLossPct", "止损幅度 %"],
  ["trailingActivatePct", "移动止盈激活 %"],
  ["trailingDrawdownPct", "移动止盈回撤 %"],
] as const;

const settings = resource(() => api("getSettings"));

watch(settings.data, (s) => {
  if (!s) return;
  const enabled = {
    MAIN: s.boardMainEnabled,
    CHINEXT: s.boardChinextEnabled,
    STAR: s.boardStarEnabled,
    BSE: s.boardBseEnabled,
  };
  Object.assign(form.value, {
    boards: (Object.keys(enabled) as BoardCode[]).filter((k) => enabled[k]),
    maxSinglePositionPct: s.maxSinglePositionPct,
    stopLossPct: s.defaultStopLossPct,
    trailingActivatePct: s.trailingActivatePct,
    trailingDrawdownPct: s.trailingDrawdownPct,
    timeStopTradingDays: s.timeStopTradingDays,
  });
});

const invalid = computed(
  () =>
    periodError(form.value) ||
    (!form.value.boards.length ? "请至少选择一个板块" : ""),
);

function range(n: number) {
  form.value.endDate = date();
  form.value.startDate = monthsAgo(date(), n);
}

function onModeChange(m: "FAST_DISCIPLINE" | "FULL_KRONOS_AI") {
  form.value.mode = m;
  range(m === "FAST_DISCIPLINE" ? 12 : 3);
}

const { data, page, pages, size, loading, error, retry } = listing<BacktestRunDto>(
  {},
  ({ page, pageSize }) =>
    api("listBacktests", {
      page: Number(page),
      pageSize: Number(pageSize) as 50 | 200,
    }),
);

const selected = ref<number>();
const run = shallowRef<BacktestRunDto>();
const failure = ref("");
const running = computed(() =>
  ["RUNNING", "PENDING"].includes(run.value?.status ?? ""),
);

let controller: AbortController | undefined;
let timer: number;
let disposed = false;

function stop() {
  clearTimeout(timer);
  controller?.abort();
}

onScopeDispose(() => {
  disposed = true;
  stop();
});

function select(id: number, initial?: BacktestRunDto) {
  stop();
  selected.value = id;
  run.value = initial;
  failure.value = "";
  controller = new AbortController();
  const signal = controller.signal;
  async function tick() {
    try {
      const result = await api("getBacktestDetail", { runId: id }, signal);
      if (signal.aborted) return;
      run.value = result;
      if (running.value) timer = window.setTimeout(tick, 1800);
      else retry();
    } catch (e) {
      if (!signal.aborted) failure.value = (e as Error).message;
    }
  }
  void tick();
}

watch(data, (v) => {
  if (v?.items.length && selected.value == null) select(v.items[0].id);
});

watch(
  [page, size],
  () => {
    stop();
    selected.value = undefined;
    run.value = undefined;
    failure.value = "";
  },
  { flush: "sync" },
);

const historyOptions = computed(() =>
  (data.value?.items ?? []).map((r) => ({
    value: r.id,
    label: `记录 ${r.id} · ${cn(r.mode)} · ${r.startDate} 至 ${r.endDate} · ${cn(r.id === run.value?.id ? run.value.status : r.status)}`,
  })),
);

function submit() {
  if (invalid.value || !settings.data.value || running.value) return;
  desk.act(async () => {
    const result = await api("createBacktest", { body: form.value });
    if (disposed) return "已提交回测";
    page.value = 1;
    retry();
    select(result.id, result);
    return "已提交 · " + cn(result.mode);
  });
}
</script>

<template>
  <section class="bento-card mb-4">
    <State
      :error="settings.error.value"
      :loading="settings.loading.value"
      :retry="settings.retry"
    />

    <form v-if="settings.data.value" @submit.prevent="submit">
      <div class="row mb-4">
        <NSelect
          :value="form.mode"
          :options="modeOptions"
          :virtual-scroll="false"
          size="small"
          style="width: 240px"
          aria-label="回测模式"
          @update:value="onModeChange"
        />
        <NButton
          v-for="n in [1, 3, 12, 24]"
          :key="n"
          size="small"
          secondary
          @click="range(n)"
        >
          近 {{ n < 12 ? n + " 月" : n / 12 + " 年" }}
        </NButton>
      </div>

      <div class="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div class="field-item">
          <span class="field-label">开始日期</span>
          <NDatePicker
            type="date"
            size="small"
            value-format="yyyy-MM-dd"
            :formatted-value="form.startDate || null"
            @update:formatted-value="
              (v: string | null) => (form.startDate = v ?? '')
            "
          />
        </div>

        <div class="field-item">
          <span class="field-label">结束日期</span>
          <NDatePicker
            type="date"
            size="small"
            value-format="yyyy-MM-dd"
            :formatted-value="form.endDate || null"
            @update:formatted-value="
              (v: string | null) => (form.endDate = v ?? '')
            "
          />
        </div>

        <div v-for="[key, label] in fields" :key="key" class="field-item">
          <span class="field-label">{{ label }}</span>
          <NInput
            size="small"
            :value="String(form[key])"
            :input-props="{ inputmode: 'decimal' }"
            @update:value="(v: string) => (form[key] = v)"
          />
        </div>

        <div class="field-item">
          <span class="field-label">时间止损（交易日）</span>
          <NInputNumber
            v-model:value="form.timeStopTradingDays"
            size="small"
            :min="5"
            :max="20"
          />
        </div>
      </div>

      <div class="row mt-4 pt-3 border-t border-[var(--line)]">
        <NCheckboxGroup v-model:value="form.boards">
          <div class="row">
            <NCheckbox
              v-for="(name, key) in board"
              :key="key"
              :value="key"
              :label="name"
            />
          </div>
        </NCheckboxGroup>

        <NCheckbox v-model:checked="form.enableTemperatureGate">
          温度计红灯空仓
        </NCheckbox>

        <NButton
          attr-type="submit"
          type="primary"
          size="small"
          class="desktop-push"
          :disabled="desk.busy || !!invalid || running"
        >
          <template #icon><Play :size="14" /></template>
          开始回测
        </NButton>
      </div>

      <NAlert v-if="invalid" type="error" role="alert" class="mt-3">
        {{ invalid }}
      </NAlert>
    </form>
  </section>

  <State :loading="loading" :error="error" :retry="retry" />

  <section v-if="data?.total || selected" class="bento-card mb-4">
    <div class="row">
      <h3 class="m-0 text-[15px] font-bold">历史运行</h3>
      <NSelect
        v-if="data?.total"
        :value="selected ?? null"
        :options="historyOptions"
        :virtual-scroll="false"
        :disabled="desk.busy"
        size="small"
        style="min-width: 300px; max-width: 100%; flex: 1"
        aria-label="历史运行"
        @update:value="(v: number) => select(Number(v))"
      />
    </div>

    <Pager
      v-if="data && data.total > 50"
      v-model:page="page"
      v-model:size="size"
      :pages="pages"
      :total="data.total"
    />

    <State
      v-if="selected"
      :loading="!run"
      :error="failure"
      :retry="() => select(selected!)"
    />

    <div v-if="run && running" class="bento-inner mt-3" role="status">
      <div class="row justify-between mb-2 num">
        <span>{{ cn(run.status) }} · {{ run.progressPct }}%</span>
        <span class="muted-text">
          预计剩余
          {{
            run.estimatedRemainSec == null
              ? "估算中"
              : run.estimatedRemainSec + " 秒"
          }}
        </span>
      </div>
      <NProgress
        type="line"
        :percentage="run.progressPct"
        :show-indicator="false"
        processing
      />
    </div>

    <NAlert v-if="run?.status === 'FAILED'" type="error" class="mt-3">
      {{ run.errorMessage || "回测失败，请核对参数后重试" }}
    </NAlert>
  </section>

  <div v-else-if="data" class="bento-card">
    <NEmpty
      description="选择回测时间与纪律参数，点击「开始回测」检验过去 1~2 年的策略实战表现"
    />
  </div>

  <template v-if="run?.status === 'SUCCESS'">
    <section class="bento-card mb-4">
      <Performance :data="run" />
    </section>
    <Replay :key="run.id" :run-id="run.id" />
  </template>
</template>
