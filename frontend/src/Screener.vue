<script setup lang="ts">
import { computed, ref } from "vue";
import { api, resource, useDesk, poll, download } from "./api";
import { cn, patterns, sources, board } from "./labels";
import { listing } from "./list";
import State from "./State.vue";
import Checks from "./Checks.vue";
import Filter from "./Filter.vue";
import Watch from "./Watch.vue";
import Pager from "./Pager.vue";
import type { L1CheckDetailDto, CandidateDto } from "./contract";
const {
  data: r,
  loading,
  error,
  retry,
} = resource(() => api("getLatestFunnelRun"));
const { data: settings } = resource(() => api("getSettings"));
const desk = useDesk(),
  code = ref(""),
  input = ref<HTMLInputElement>(),
  check = ref<L1CheckDetailDto>(),
  watchTab = ref(false),
  near = ref(false);
const list = listing(
  { tradeDate: "", keyword: "", sources: "", patterns: "", minRrOnly: "" },
  ({ minRrOnly, ...q }) =>
    api("listScreenerCandidates", { ...q, minRrOnly: !!minRrOnly }),
);
const {
  data,
  query,
  page,
  size,
  pages,
  search,
  reset,
  headers,
  draft,
  conflict,
} = list;
const sortedRatio = (value: string | null | undefined) =>
  value && Number.isFinite(+value) && +value >= 0 ? +value : -1;
const rows = computed(() =>
  [...(data.value?.items ?? [])].sort(
    (a, b) => sortedRatio(b.rrRatio) - sortedRatio(a.rrRatio),
  ),
);
const visibleRows = computed(() =>
  rows.value.filter((c) => near.value || c.tier !== "NEAR_MISS"),
);
const filters = computed(() => ({
  sectors: Object.fromEntries(
    (data.value?.availableSectors ?? []).map((s) => [s, s]),
  ),
  sources,
  patterns,
}));
const titles = { sectors: "主线板块", sources: "来源", patterns: "形态" };
function inspect() {
  check.value = undefined;
  desk.act(async () => {
    check.value = await api("getStockL1Check", { code: code.value });
    return "已查询 " + check.value.name;
  });
}
function toggle(c: CandidateDto) {
  desk.act(async () => {
    await api("toggleCandidateWatch", {
      candidateId: c.id,
      body: {
        intradayWatchEnabled: !c.intradayWatchEnabled,
        removedFromToday: false,
      },
    });
    list.retry();
  });
}
function run() {
  desk.act(async () => {
    r.value = await api("triggerFunnelRun");
    list.retry();
    return cn(r.value.status);
  });
}
poll(5000, () => {
  if (!loading.value && r.value?.status === "RUNNING") {
    retry();
    list.retry();
  }
});
function exportAll() {
  const { minRrOnly, ...q } = query.value;
  desk.act(async () =>
    download(
      await api("exportScreenerCandidates", { ...q, minRrOnly: !!minRrOnly }),
      "精选池",
    ),
  );
}
</script>
<template>
  <section class="panel">
    <div class="row">
      <h3>四层选股漏斗</h3>
      <small v-if="r">{{ r.tradeDate }} · {{ cn(r.status) }}</small
      ><button
        class="ml-auto"
        @click="run"
        :disabled="desk.busy || r?.status === 'RUNNING'"
      >
        手动重跑盘后选股
      </button>
    </div>
    <State :loading :error :retry />
    <p v-if="r === null">尚未运行盘后选股</p>
    <template v-if="r"
      ><div class="steps">
        <button
          v-for="(n, i) in [
            r.n0Universe,
            r.n1AfterL1,
            r.n2AfterL2,
            r.n3AfterKronos,
            r.n4FinalTop,
          ]"
          :disabled="i !== 1"
          @click="input?.focus()"
        >
          {{
            [
              "全市场",
              "① 硬性排雷",
              "② 热点形态 + 自选",
              "③ Kronos 盈亏比 ≥ " + (settings?.minRrRatio || "—"),
              "④ 最终候选",
            ][i]
          }}<strong>{{ n }}</strong>
        </button>
      </div>
      <RouterLink to="/settings"
        >已开启：{{ r.activeBoards.map(cn).join(" / ") }} · 已过滤：{{
          Object.keys(board)
            .filter((k) => !r?.activeBoards.some((b) => b === k))
            .map(cn)
            .join(" / ") || "无"
        }}
        → 配置</RouterLink
      ></template
    >
    <form @submit.prevent="inspect" class="row mt-3">
      <input
        ref="input"
        required
        pattern="[0-9]{6}"
        inputmode="numeric"
        v-model="code"
        placeholder="任意 6 位股票代码"
        aria-label="排雷代码"
      /><button>查询六项排雷</button>
    </form>
    <div v-if="check">
      <b>{{ check.name }} {{ check.code }}</b
      ><Checks :rules="check.rules" />
    </div>
  </section>
  <div class="row my-4">
    <button :class="{ primary: !watchTab }" @click="watchTab = false">
      今日精选池</button
    ><button :class="{ primary: watchTab }" @click="watchTab = true">
      我的自选观察股
    </button>
  </div>
  <Watch v-if="watchTab" />
  <section v-else class="panel">
    <form class="row" @submit.prevent="search">
      <input
        v-model="draft.keyword"
        placeholder="代码 / 名称 / 板块"
        aria-label="精选关键字"
      />
      <input
        type="date"
        aria-label="选股交易日"
        v-model="draft.tradeDate"
      /><select v-model="draft.sources" aria-label="来源">
        <option value="">所有来源</option>
        <option v-for="(v, k) in sources" :value="k">{{ v }}</option>
      </select>
      <select v-model="draft.patterns" aria-label="形态">
        <option value="">所有形态</option>
        <option v-for="(v, k) in patterns" :value="k">{{ v }}</option>
      </select>
      <label
        ><input
          type="checkbox"
          v-model="draft.minRrOnly"
          true-value="1"
          false-value=""
        />仅看盈亏比 ≥ {{ settings?.minRrRatio || "—" }}</label
      ><button class="primary">查询</button
      ><button type="button" @click="reset">重置</button
      ><button type="button" :disabled="conflict" @click="exportAll">
        导出全部筛选结果
      </button>
    </form>
    <State
      :loading="list.loading.value"
      :error="list.error.value"
      :retry="list.retry"
    />
    <label class="row my-3"
      ><input
        type="checkbox"
        v-model="near"
      />展开接近达标观察股（仅参考，不推买点）</label
    >
    <div class="scroll">
      <table>
        <thead>
          <tr>
            <th>股票名称</th>
            <th v-for="(opts, k) in filters">
              <Filter
                v-model="headers[k]"
                :title="titles[k]"
                :options="opts"
                @apply="search"
              />
            </th>
            <th>现价</th>
            <th>低吸区间</th>
            <th>中位目标</th>
            <th>盈亏比 ↓</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="c in visibleRows" :key="c.id">
            <td data-label="股票">
              <RouterLink :to="'/stock/' + c.code"
                >{{ c.name }} {{ c.code }}</RouterLink
              ><small>{{ cn(c.tier) }}</small>
            </td>
            <td data-label="主线板块">{{ c.sectorName }}</td>
            <td data-label="来源">{{ cn(c.source) }}</td>
            <td data-label="形态">{{ cn(c.patternType) }}</td>
            <td data-label="现价">{{ c.latestClose }}</td>
            <td data-label="低吸区间">
              {{ c.buyLow ?? "—" }}~{{ c.buyHigh ?? "—" }}
            </td>
            <td data-label="中位目标">
              {{
                c.kronosStatus === "OK"
                  ? (c.targetPrice ?? "—")
                  : cn(c.kronosStatus)
              }}
            </td>
            <td data-label="盈亏比">{{ c.rrRatio ?? "—" }}</td>
            <td data-label="操作">
              <div class="row">
                <button
                  v-if="c.tier !== 'NEAR_MISS' && c.boardAllowed"
                  @click="toggle(c)"
                >
                  {{ c.intradayWatchEnabled ? "关闭" : "开启" }}盯盘</button
                ><button @click="desk.book(c)">5 秒买入</button
                ><button
                  v-if="c.source !== 'SYSTEM'"
                  @click="
                    desk.act(async () => {
                      await api('deleteWatchlistItem', { code: c.code });
                      list.retry();
                    })
                  "
                >
                  移出自选
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="data && !visibleRows.length">暂无匹配的精选股</p>
    <Pager
      v-if="data"
      v-model:page="page"
      v-model:size="size"
      :pages
      :total="data.total"
      :visible="visibleRows.length"
    />
  </section>
</template>
