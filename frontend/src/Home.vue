<script setup lang="ts">
import { ref, computed, watch } from "vue";
import { api, resource, useDesk, poll } from "./api";
import { cn, temperature, tone, signed } from "./labels";
import State from "./State.vue";
import Positions from "./Positions.vue";
import Sentinel from "./Sentinel.vue";
import Summary from "./Summary.vue";
const desk = useDesk(),
  expanded = ref(false),
  running = ref(false);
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
const t = computed(() => d.value?.temperature),
  red = computed(() => t.value?.level === "RED");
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
</script>
<template>
  <div class="row mb-3">
    <Sentinel v-if="d" :s="d.sentinel" /><button
      class="desktop-push"
      :disabled="desk.busy"
      @click="refresh"
    >
      立即刷新行情</button
    ><button :disabled="desk.busy || running" @click="run">
      {{ running ? "选股运行中…" : "手动重跑盘后选股" }}
    </button>
  </div>
  <State :loading="loading && !d" :error :retry />
  <template v-if="d">
    <section v-if="t" class="panel market">
      <div :class="['light', t.level]">
        <small>市场温度 · {{ cn(t.snapshotPhase) }}</small
        ><strong>{{ temperature[t.level] }}</strong>
      </div>
      <div>
        <small>建议总仓位</small
        ><strong>{{
          t.level === "YELLOW"
            ? "≤" + t.suggestedPosMax + "%"
            : t.suggestedPosMin + "%~" + t.suggestedPosMax + "%"
        }}</strong>
      </div>
      <div class="wide">
        <b>{{ t.plainSummary }}</b>
        <div class="row mt-2">
          <small>{{ t.tradeDate }}</small><span :class="tone(t.shChangePct)"
            >上证 {{ signed(t.shChangePct, "%") }}</span
          ><span :class="tone(t.hs300ChangePct)"
            >沪深 300 {{ signed(t.hs300ChangePct, "%") }}</span
          ><small>跌停 {{ t.limitDownCount }} 家</small>
        </div>
      </div>
    </section>
    <section v-else class="panel muted">
      待同步行情 · 暂无大盘温度数据，请立即刷新行情或手动重跑盘后选股
    </section>
    <p v-if="red" class="danger">
      大盘处于防守期，已自动暂停新买点推荐，请专注现有持仓止损保护
    </p>
    <Positions :items="d.positions" />
    <h2>
      今日精选作战清单 <RouterLink to="/screener">查看选股漏斗 →</RouterLink>
    </h2>
    <p v-if="t?.level === 'YELLOW'" class="hint">
      震荡期仅保留高安全垫回调低吸标的，建议总仓位不超 50%
    </p>
    <div v-if="red" class="danger">
      当前市场温度为「红灯·防守期」，系统已自动暂停推送新买点，仅专注保护现有持仓
      <button :aria-expanded="expanded" @click="expanded = !expanded">
        {{ expanded ? "收起" : "仍要查看候选参考" }}
      </button>
    </div>
    <p v-if="red && expanded && picks.length" class="hint">
      红灯防守参考 · 不触发盘中低吸推送
    </p>
    <p v-if="(!red || expanded) && !picks.length" class="panel">
      {{
        red
          ? "红灯防守期已跳过新买点推荐"
          : d.candidateEmptyReason === "NOT_RUN_YET"
            ? cn("NOT_RUN_YET")
            : d.topCandidates.length
              ? "已移出今日观察"
              : "今日无高胜算机会，建议观望 · " + cn("NO_QUALIFIED_STOCK")
      }}
    </p>
    <div v-else-if="t && (!red || expanded)" class="cards plans">
      <article v-for="c in picks" :key="c.id">
        <div class="row">
          <h3>{{ c.name }}</h3>
          <small>{{ c.code }}</small><b class="tag BLUE ml-auto"
            >盈亏比 {{ c.rrRatio ?? "—" }}</b
          >
        </div>
        <div class="row">
          <span class="tag">{{ c.sectorName }} · {{ cn(c.board) }}</span
          ><small>{{ cn(c.patternType) }} · {{ cn(c.source) }}</small>
        </div>
        <div class="numbers">
          <div>
            <small>建议低吸区间</small
            ><strong>{{ c.buyLow ?? "—" }}~{{ c.buyHigh ?? "—" }}</strong>
          </div>
          <div>
            <small>建议买入 · 约 {{ c.suggestedAmount }} 元</small
            ><strong>{{ c.suggestedShares }} 股</strong>
          </div>
          <div>
            <small>铁律止损价</small
            ><strong
              >{{ c.stopLossPrice ?? "—" }}
              <em class="down" v-if="c.stopLossPct"
                >-{{ Math.abs(+c.stopLossPct) }}%</em
              ></strong
            >
          </div>
          <div>
            <small>第一目标价</small
            ><strong
              >{{ c.targetPrice ?? "—" }}
              <em class="up">{{ signed(c.targetGainPct, "%") }}</em></strong
            >
          </div>
        </div>
        <p class="hint" v-if="c.capitalInsufficient">
          当前可用资金不足买 1 手（100 股）
        </p>
        <Summary :item="c" />
        <div class="row actions">
          <RouterLink :to="'/stock/' + c.code"
            >查看 K 线与 Kronos 预测</RouterLink
          ><button @click="desk.book(c)">已买入 · 5 秒记账</button
          ><button
            @click="
              desk.act(async () => {
                await api('toggleCandidateWatch', {
                  candidateId: c.id,
                  body: { removedFromToday: true, intradayWatchEnabled: false },
                });
                retry();
              })
            "
          >
            移出今日观察
          </button>
        </div>
      </article>
    </div></template
  >
</template>
