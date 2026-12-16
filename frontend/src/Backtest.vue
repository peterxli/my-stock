<script setup lang="ts">
import { computed, onScopeDispose, ref, shallowRef, watch } from "vue";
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
const fields = [
  ["initialCapital", "初始资金（元）", 0.01],
  ["maxSinglePositionPct", "单票仓位上限 %", 10, 50],
  ["stopLossPct", "止损幅度 %", 3, 15],
  ["trailingActivatePct", "移动止盈激活 %", 3, 30],
  ["trailingDrawdownPct", "移动止盈回撤 %", 1, 10],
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
const { data, page, pages, size, loading, error, retry } = listing(
  {},
  ({ page, pageSize }) => api("listBacktests", { page, pageSize }),
);
const selected = ref<number>(),
  run = shallowRef<BacktestRunDto>(),
  failure = ref("");
const running = computed(() =>
  ["RUNNING", "PENDING"].includes(run.value?.status ?? ""),
);
let controller: AbortController | undefined,
  timer: number,
  disposed = false;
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
  <section class="panel mb-4">
    <State
      :error="settings.error.value"
      :loading="settings.loading.value"
      :retry="settings.retry"
    />
    <form v-if="settings.data.value" @submit.prevent="submit">
      <div class="row mb-4">
        <select
          class="w-full md:w-auto"
          aria-label="回测模式"
          v-model="form.mode"
          @change="range(form.mode === 'FAST_DISCIPLINE' ? 12 : 3)"
        >
          <option value="FAST_DISCIPLINE">快速纪律回测 · 1–2 年</option>
          <option value="FULL_KRONOS_AI">完整 Kronos AI · 1–3 个月</option>
        </select>
        <button
          class="flex-1 md:flex-none"
          v-for="n in [1, 3, 12, 24]"
          type="button"
          @click="range(n)"
        >
          近 {{ n < 12 ? n + " 月" : n / 12 + " 年" }}
        </button>
      </div>
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <label
          >开始日期<input
            required
            type="date"
            v-model="form.startDate"
            :max="form.endDate"
        /></label>
        <label
          >结束日期<input
            required
            type="date"
            v-model="form.endDate"
            :max="date()"
        /></label>
        <label v-for="[key, label, min, max] in fields"
          >{{ label
          }}<input
            required
            type="number"
            step="0.01"
            :min
            :max
            :value="form[key]"
            @input="form[key] = ($event.target as HTMLInputElement).value"
        /></label>
        <label
          >时间止损（交易日）<input
            required
            type="number"
            min="5"
            max="20"
            v-model.number="form.timeStopTradingDays"
        /></label>
      </div>
      <div class="row mt-4">
        <label v-for="(name, key) in board"
          ><input type="checkbox" v-model="form.boards" :value="key" />
          {{ name }}</label
        >
        <label
          ><input type="checkbox" v-model="form.enableTemperatureGate" />
          温度计红灯空仓</label
        >
        <button
          class="primary desktop-push"
          :disabled="desk.busy || !!invalid || running"
        >
          开始回测
        </button>
      </div>
      <p v-if="invalid" role="alert" class="up">{{ invalid }}</p>
    </form>
  </section>
  <State :loading :error :retry />
  <section class="panel mb-4" v-if="data?.total || selected">
    <div class="row">
      <h3>历史运行</h3>
      <select
        v-if="data?.total"
        aria-label="历史运行"
        :disabled="desk.busy"
        :value="selected"
        @change="select(Number(($event.target as HTMLSelectElement).value))"
      >
        <option v-for="r in data.items" :value="r.id">
          记录 {{ r.id }} · {{ cn(r.mode) }} · {{ r.startDate }} 至
          {{ r.endDate }} · {{ cn(r.id === run?.id ? run.status : r.status) }}
        </option>
      </select>
    </div>
    <Pager
      v-if="data && data.total > 50"
      v-model:page="page"
      v-model:size="size"
      :pages
      :total="data.total"
    />
    <State
      v-if="selected"
      :loading="!run"
      :error="failure"
      :retry="() => select(selected!)"
    />
    <div v-if="run && running" class="mt-3" role="status">
      {{ cn(run.status) }} · {{ run.progressPct }}% · 预计剩余
      {{
        run.estimatedRemainSec == null
          ? "估算中"
          : run.estimatedRemainSec + " 秒"
      }}
      <progress class="w-full" max="100" :value="run.progressPct" />
    </div>
    <p v-if="run?.status === 'FAILED'" class="danger">
      {{ run.errorMessage || "回测失败，请核对参数后重试" }}
    </p>
  </section>
  <p v-else-if="data">
    选择回测时间与纪律参数，点击「开始回测」检验过去 1~2 年的策略实战表现
  </p>
  <template v-if="run?.status === 'SUCCESS'">
    <section class="panel mb-4"><Performance :data="run" /></section>
    <Replay :key="run.id" :run-id="run.id" />
  </template>
</template>
<style scoped>
.grid label {
  min-width: 0;
  font-size: 13px;
  color: var(--muted);
}
.grid input {
  display: block;
  width: 100%;
  margin-top: 5px;
}
.row label {
  padding: 8px 0;
}
</style>
