<script setup lang="ts">
import { computed, ref, h, resolveComponent } from "vue";
import {
  NButton,
  NInput,
  NSelect,
  NDatePicker,
  NCheckbox,
  NTabs,
  NTabPane,
  NTag,
  NDataTable,
  NEmpty,
  type DataTableColumns,
} from "naive-ui";
import {
  Layers,
  Play,
  Search as SearchIcon,
  Download,
  RotateCcw,
  ShieldCheck,
  ArrowRight,
  Plus,
  Trash2,
} from "@lucide/vue";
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

const desk = useDesk();
const code = ref("");
const inputRef = ref<{ focus?: () => void }>();
const check = ref<L1CheckDetailDto>();
const activeTab = ref<"picks" | "watch">("picks");
const near = ref(false);

const list = listing<CandidateDto>(
  { tradeDate: "", keyword: "", sources: "", patterns: "", minRrOnly: "" },
  ({ minRrOnly, ...q }) =>
    api("listScreenerCandidates", {
      ...q,
      minRrOnly: !!minRrOnly,
      page: Number(q.page),
      pageSize: Number(q.pageSize) as 50 | 200,
    }),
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

const sourceOptions = Object.entries(sources).map(([value, label]) => ({
  value,
  label,
}));
const patternOptions = Object.entries(patterns).map(([value, label]) => ({
  value,
  label,
}));

function inspect() {
  if (!/^\d{6}$/.test(code.value.trim())) {
    desk.tell("请输入 6 位股票代码");
    return;
  }
  check.value = undefined;
  desk.act(async () => {
    check.value = await api("getStockL1Check", { code: code.value.trim() });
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

const columns = computed<DataTableColumns<CandidateDto>>(() => [
  {
    title: "股票名称",
    key: "name",
    width: 170,
    fixed: "left",
    render: (c) =>
      h("div", { class: "flex flex-col gap-0.5" }, [
        h(
          resolveComponent("RouterLink"),
          { to: "/stock/" + c.code, class: "link-anchor" },
          { default: () => `${c.name} ${c.code}` },
        ),
        h(
          NTag,
          { size: "tiny", bordered: false },
          { default: () => cn(c.tier) },
        ),
      ]),
  },
  {
    title: () =>
      h(Filter, {
        title: "主线板块",
        options: filters.value.sectors,
        modelValue: headers.value.sectors,
        "onUpdate:modelValue": (v: string[] | undefined) =>
          (headers.value.sectors = v ?? []),
        onApply: search,
      }),
    key: "sectorName",
    width: 155,
  },
  {
    title: () =>
      h(Filter, {
        title: "来源",
        options: filters.value.sources,
        modelValue: headers.value.sources,
        "onUpdate:modelValue": (v: string[] | undefined) =>
          (headers.value.sources = v ?? []),
        onApply: search,
      }),
    key: "source",
    width: 150,
    render: (c) => cn(c.source),
  },
  {
    title: () =>
      h(Filter, {
        title: "形态",
        options: filters.value.patterns,
        modelValue: headers.value.patterns,
        "onUpdate:modelValue": (v: string[] | undefined) =>
          (headers.value.patterns = v ?? []),
        onApply: search,
      }),
    key: "patternType",
    width: 150,
    render: (c) => cn(c.patternType),
  },
  {
    title: "现价",
    key: "latestClose",
    width: 90,
    align: "right",
    render: (c) => h("span", { class: "num font-semibold" }, c.latestClose),
  },
  {
    title: "低吸区间",
    key: "buyLow",
    width: 135,
    render: (c) =>
      h("span", { class: "num" }, `${c.buyLow ?? "—"} ~ ${c.buyHigh ?? "—"}`),
  },
  {
    title: "中位目标",
    key: "targetPrice",
    width: 115,
    render: (c) =>
      h(
        "span",
        { class: "num" },
        c.kronosStatus === "OK" ? (c.targetPrice ?? "—") : cn(c.kronosStatus),
      ),
  },
  {
    title: "盈亏比 ↓",
    key: "rrRatio",
    width: 90,
    align: "right",
    render: (c) =>
      h(
        "span",
        { class: "num font-bold brand-text" },
        c.rrRatio ?? "—",
      ),
  },
  {
    title: "操作",
    key: "actions",
    width: 245,
    fixed: "right",
    render: (c) =>
      h("div", { class: "row" }, [
        c.tier !== "NEAR_MISS" && c.boardAllowed
          ? h(
              NButton,
              { size: "tiny", onClick: () => toggle(c) },
              {
                default: () =>
                  (c.intradayWatchEnabled ? "关闭" : "开启") + "盯盘",
              },
            )
          : null,
        h(
          NButton,
          {
            size: "tiny",
            type: "primary",
            secondary: true,
            onClick: () => desk.book(c),
          },
          { default: () => "5 秒买入" },
        ),
        c.source !== "SYSTEM"
          ? h(
              NButton,
              {
                size: "tiny",
                quaternary: true,
                type: "error",
                onClick: () =>
                  desk.act(async () => {
                    await api("deleteWatchlistItem", { code: c.code });
                    list.retry();
                  }),
              },
              { default: () => "移出自选" },
            )
          : null,
      ]),
  },
]);
</script>

<template>
  <section class="bento-card mb-4">
    <div class="row justify-between mb-3">
      <div class="row">
        <Layers :size="18" class="brand-text" />
        <h3 class="m-0 text-[16px] font-bold">四层选股漏斗</h3>
        <NTag v-if="r" size="small" :bordered="false" class="num">
          {{ r.tradeDate }} · {{ cn(r.status) }}
        </NTag>
      </div>
      <NButton
        size="small"
        type="primary"
        secondary
        :loading="r?.status === 'RUNNING'"
        :disabled="desk.busy || r?.status === 'RUNNING'"
        @click="run"
      >
        <template #icon><Play :size="14" /></template>
        手动重跑盘后选股
      </NButton>
    </div>

    <State :loading="loading" :error="error" :retry="retry" />

    <p v-if="r === null" class="muted-text my-2">尚未运行盘后选股</p>

    <template v-if="r">
      <div class="grid grid-cols-2 md:grid-cols-5 gap-2.5 my-3">
        <div
          v-for="(n, i) in [
            r.n0Universe,
            r.n1AfterL1,
            r.n2AfterL2,
            r.n3AfterKronos,
            r.n4FinalTop,
          ]"
          :key="i"
          class="bento-inner flex flex-col gap-1"
          :class="{ 'cursor-pointer border-[var(--brand)]': i === 1 }"
          @click="i === 1 && inputRef?.focus?.()"
        >
          <span class="muted-text text-[12px]">
            {{
              [
                "全市场",
                "① 硬性排雷",
                "② 热点形态 + 自选",
                "③ Kronos 盈亏比 ≥ " + (settings?.minRrRatio || "—"),
                "④ 最终候选",
              ][i]
            }}
          </span>
          <span class="metric-value num brand-text">{{ n }}</span>
        </div>
      </div>

      <RouterLink to="/settings" class="link-anchor text-[13px]">
        已开启：{{ r.activeBoards.map(cn).join(" / ") }} · 已过滤：{{
          Object.keys(board)
            .filter((k) => !r?.activeBoards.some((b) => b === k))
            .map(cn)
            .join(" / ") || "无"
        }}
        <ArrowRight :size="14" />
        配置
      </RouterLink>
    </template>

    <form class="row mt-4 pt-3 border-t border-[var(--line)]" @submit.prevent="inspect">
      <NInput
        ref="inputRef"
        v-model:value="code"
        placeholder="任意 6 位股票代码"
        size="small"
        style="width: 210px"
        :input-props="{
          'aria-label': '排雷代码',
          inputmode: 'numeric',
          maxlength: 6,
        }"
      >
        <template #prefix><ShieldCheck :size="14" class="muted-text" /></template>
      </NInput>
      <NButton attr-type="submit" size="small" secondary type="primary">
        查询六项排雷
      </NButton>
    </form>

    <div v-if="check" class="mt-3">
      <div class="font-bold mb-2">
        {{ check.name }} <span class="muted-text num">{{ check.code }}</span>
      </div>
      <Checks :rules="check.rules" />
    </div>
  </section>

  <NTabs v-model:value="activeTab" type="segment" animated>
    <NTabPane name="picks" tab="今日精选池">
      <section class="bento-card">
        <form class="row mb-3" @submit.prevent="search">
          <NInput
            v-model:value="draft.keyword"
            placeholder="代码 / 名称 / 板块"
            clearable
            size="small"
            style="width: 185px"
            :input-props="{ 'aria-label': '精选关键字' }"
          >
            <template #prefix
              ><SearchIcon :size="14" class="muted-text"
            /></template>
          </NInput>

          <NDatePicker
            type="date"
            size="small"
            clearable
            value-format="yyyy-MM-dd"
            :formatted-value="draft.tradeDate || null"
            placeholder="选股交易日"
            style="width: 145px"
            @update:formatted-value="
              (v: string | null) => (draft.tradeDate = v ?? '')
            "
          />

          <NSelect
            :value="draft.sources || null"
            :options="sourceOptions"
            placeholder="所有来源"
            clearable
            size="small"
            style="width: 145px"
            @update:value="(v: string | null) => (draft.sources = v ?? '')"
          />

          <NSelect
            :value="draft.patterns || null"
            :options="patternOptions"
            placeholder="所有形态"
            clearable
            size="small"
            style="width: 140px"
            @update:value="(v: string | null) => (draft.patterns = v ?? '')"
          />

          <NCheckbox
            :checked="draft.minRrOnly === '1'"
            @update:checked="(v: boolean) => (draft.minRrOnly = v ? '1' : '')"
          >
            仅看盈亏比 ≥ {{ settings?.minRrRatio || "—" }}
          </NCheckbox>

          <NButton attr-type="submit" size="small" type="primary">查询</NButton>
          <NButton size="small" @click="reset">
            <template #icon><RotateCcw :size="13" /></template>
            重置
          </NButton>
          <NButton size="small" :disabled="conflict" @click="exportAll">
            <template #icon><Download :size="13" /></template>
            导出全部筛选结果
          </NButton>
        </form>

        <State
          :loading="list.loading.value"
          :error="list.error.value"
          :retry="list.retry"
        />

        <div class="my-3 near-toggle">
          <NCheckbox v-model:checked="near">
            展开接近达标观察股（仅参考，不推买点）
          </NCheckbox>
        </div>

        <template v-if="data">
          <NEmpty v-if="!visibleRows.length" description="暂无匹配的精选股" />
          <template v-else>
            <div class="desktop-only">
              <NDataTable
                :columns="columns"
                :data="visibleRows"
                :row-key="(row: CandidateDto) => row.id"
                :scroll-x="1100"
                size="small"
                striped
              />
            </div>

            <div class="mobile-only flex flex-col gap-3">
              <article
                v-for="c in visibleRows"
                :key="'mc-' + c.id"
                class="bento-inner flex flex-col gap-2"
              >
                <div class="row justify-between">
                  <RouterLink :to="'/stock/' + c.code" class="link-anchor">
                    {{ c.name }}
                    <span class="num muted-text font-normal">{{ c.code }}</span>
                  </RouterLink>
                  <NTag size="tiny" type="info" :bordered="false" class="num">
                    盈亏比 {{ c.rrRatio ?? "—" }}
                  </NTag>
                </div>
                <div class="row">
                  <NTag size="tiny" :bordered="false">{{ cn(c.tier) }}</NTag>
                  <NTag size="tiny" :bordered="false">{{ c.sectorName }}</NTag>
                  <span class="muted-text text-[12px]"
                    >{{ cn(c.source) }} · {{ cn(c.patternType) }}</span
                  >
                </div>
                <div class="grid grid-cols-3 gap-2 num text-[12px]">
                  <div>
                    <span class="metric-label">现价</span>
                    <span class="font-bold">{{ c.latestClose }}</span>
                  </div>
                  <div>
                    <span class="metric-label">低吸区间</span>
                    <span class="font-semibold"
                      >{{ c.buyLow ?? "—" }}~{{ c.buyHigh ?? "—" }}</span
                    >
                  </div>
                  <div>
                    <span class="metric-label">中位目标</span>
                    <span class="font-semibold">
                      {{
                        c.kronosStatus === "OK"
                          ? (c.targetPrice ?? "—")
                          : cn(c.kronosStatus)
                      }}
                    </span>
                  </div>
                </div>
                <div class="row pt-2 border-t border-[var(--line)]">
                  <NButton
                    v-if="c.tier !== 'NEAR_MISS' && c.boardAllowed"
                    size="tiny"
                    @click="toggle(c)"
                  >
                    {{ c.intradayWatchEnabled ? "关闭" : "开启" }}盯盘
                  </NButton>
                  <NButton
                    size="tiny"
                    type="primary"
                    secondary
                    @click="desk.book(c)"
                  >
                    <template #icon><Plus :size="12" /></template>
                    5 秒买入
                  </NButton>
                  <NButton
                    v-if="c.source !== 'SYSTEM'"
                    size="tiny"
                    quaternary
                    type="error"
                    @click="
                      desk.act(async () => {
                        await api('deleteWatchlistItem', { code: c.code });
                        list.retry();
                      })
                    "
                  >
                    <template #icon><Trash2 :size="12" /></template>
                    移出自选
                  </NButton>
                </div>
              </article>
            </div>
          </template>

          <Pager
            v-model:page="page"
            v-model:size="size"
            :pages="pages"
            :total="data.total"
            :visible="visibleRows.length"
          />
        </template>
      </section>
    </NTabPane>

    <NTabPane name="watch" tab="我的自选观察股">
      <Watch />
    </NTabPane>
  </NTabs>
</template>
