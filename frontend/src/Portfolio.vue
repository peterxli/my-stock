<script setup lang="ts">
import { ref, watch, computed, h } from "vue";
import { useRoute } from "vue-router";
import {
  NTabs,
  NTabPane,
  NButton,
  NInput,
  NSelect,
  NDatePicker,
  NTag,
  NDataTable,
  NModal,
  NEmpty,
  type DataTableColumns,
} from "naive-ui";
import {
  Wallet,
  Download,
  RotateCcw,
  Search as SearchIcon,
  Trash2,
} from "@lucide/vue";
import { api, useDesk, resource, download, poll } from "./api";
import { listing } from "./list";
import { cn, tone } from "./labels";
import type { PortfolioTradeDto } from "./contract";
import State from "./State.vue";
import Pager from "./Pager.vue";
import Positions from "./Positions.vue";
import Paper from "./Paper.vue";
import Backtest from "./Backtest.vue";

const tab = ref<"real" | "paper" | "backtest">("real");
const desk = useDesk();
const code = String(useRoute().params.code || "");
const undoTarget = ref<PortfolioTradeDto | null>(null);

const overview = resource(() => api("getPortfolioOverview"));
const o = overview.data;

const {
  data,
  error,
  loading,
  page,
  pages,
  size,
  search,
  draft,
  reset,
  retry,
  query,
} = listing<PortfolioTradeDto>(
  { code, startDate: "", endDate: "", pnlFilter: "ALL" },
  (q) =>
    api("listPortfolioTrades", {
      ...q,
      pnlFilter: q.pnlFilter as "ALL" | "PROFIT" | "LOSS",
      page: Number(q.page),
      pageSize: Number(q.pageSize) as 50 | 200,
    }),
);

poll(45000, () => {
  if (tab.value === "real" && !overview.loading.value && !desk.trade)
    overview.retry();
});

watch(
  () => desk.revision,
  () => {
    overview.retry();
    retry();
  },
);

watch(o, (v, prev) => {
  if (v && !prev && code) {
    const p = v.positions.find((x) => x.code === code);
    desk.book(p ?? { code }, p?.sellableShares ? "SELL" : "BUY");
  }
});

function confirmUndo() {
  const t = undoTarget.value;
  if (!t) return;
  undoTarget.value = null;
  desk.act(async () => {
    await api("deletePortfolioTrade", { tradeId: t.id });
    desk.revision++;
    return "已撤销并重算持仓与资金";
  });
}

const pnlOptions = [
  { label: cn("ALL"), value: "ALL" },
  { label: cn("PROFIT"), value: "PROFIT" },
  { label: cn("LOSS"), value: "LOSS" },
];

const columns = computed<DataTableColumns<PortfolioTradeDto>>(() => [
  {
    title: "股票名称",
    key: "name",
    width: 155,
    fixed: "left",
    render: (t) =>
      h("div", { class: "font-semibold" }, [
        h("span", t.name),
        h("span", { class: "muted-text num ml-1 font-normal" }, t.code),
      ]),
  },
  {
    title: "成交日期",
    key: "tradeDate",
    width: 112,
    render: (t) => h("span", { class: "num" }, t.tradeDate),
  },
  {
    title: "方向",
    key: "side",
    width: 78,
    render: (t) =>
      h(
        NTag,
        {
          size: "tiny",
          type: t.side === "BUY" ? "error" : "success",
          bordered: false,
        },
        { default: () => cn(t.side) },
      ),
  },
  {
    title: "成交价 × 股数",
    key: "price",
    width: 145,
    render: (t) => h("span", { class: "num" }, `${t.price} × ${t.shares}`),
  },
  {
    title: "成交额",
    key: "grossAmount",
    width: 110,
    align: "right",
    render: (t) => h("span", { class: "num" }, t.grossAmount),
  },
  {
    title: "佣金 / 过户 / 印花税",
    key: "commission",
    width: 175,
    render: (t) =>
      h(
        "span",
        { class: "num muted-text" },
        `${t.commission} / ${t.transferFee} / ${t.stampDuty}`,
      ),
  },
  {
    title: "总税费",
    key: "totalFee",
    width: 92,
    align: "right",
    render: (t) => h("span", { class: "num" }, t.totalFee),
  },
  {
    title: "净盈亏",
    key: "realizedNetPnl",
    width: 105,
    align: "right",
    render: (t) =>
      h(
        "span",
        { class: ["num font-semibold", tone(t.realizedNetPnl)] },
        t.realizedNetPnl ?? "—",
      ),
  },
  {
    title: "备注",
    key: "note",
    minWidth: 120,
    ellipsis: { tooltip: true },
  },
  {
    title: "操作",
    key: "actions",
    width: 88,
    fixed: "right",
    render: (t) =>
      h(
        NButton,
        {
          size: "tiny",
          quaternary: true,
          type: "error",
          onClick: () => (undoTarget.value = t),
        },
        { icon: () => h(Trash2, { size: 12 }), default: () => "撤销" },
      ),
  },
]);
</script>

<template>
  <NTabs v-model:value="tab" type="segment" animated>
    <NTabPane name="real" tab="我的实盘账本">
      <State
        :loading="overview.loading.value"
        :error="overview.error.value"
        :retry="overview.retry"
      />

      <template v-if="o">
        <section class="bento-card grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
          <div
            v-for="(x, k) in {
              总本金: o.totalCapital,
              持仓市值: o.totalMarketValue,
              可用现金: o.availableCash,
              总浮盈亏: o.totalUnrealizedPnl,
              已实现净盈亏: o.totalRealizedNetPnl,
            }"
            :key="k"
            class="bento-inner"
          >
            <span class="metric-label">{{ k }}</span>
            <span
              class="metric-value num"
              :class="k.includes('盈亏') ? tone(x) : ''"
            >
              {{ x }}
              <span
                v-if="k === '总浮盈亏'"
                class="text-[12px] font-semibold ml-1"
                >{{ o.totalUnrealizedPnlPct }}%</span
              >
            </span>
          </div>

          <div
            class="bento-inner"
            :class="{
              'surface-warn':
                o.suggestedPosMaxPct != null && o.overPositionWarning,
            }"
          >
            <span class="metric-label">总仓位 / 建议上限</span>
            <span class="metric-value num">
              {{ o.positionRatioPct }}% /
              {{
                o.suggestedPosMaxPct == null ? "—" : o.suggestedPosMaxPct + "%"
              }}
            </span>
            <NTag
              v-if="o.suggestedPosMaxPct != null && o.overPositionWarning"
              size="tiny"
              type="warning"
              :bordered="false"
              class="mt-1"
            >
              仓位已超限
            </NTag>
          </div>
        </section>

        <Positions :items="o.positions" />
      </template>

      <h2 class="section-heading">
        <Wallet :size="18" class="brand-text" />
        <span>历史交割单</span>
      </h2>

      <section class="bento-card">
        <form class="row mb-4" @submit.prevent="search">
          <NInput
            v-model:value="draft.code"
            placeholder="股票代码"
            clearable
            size="small"
            style="width: 140px"
            :input-props="{ 'aria-label': '股票代码' }"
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
            :formatted-value="draft.startDate || null"
            placeholder="开始日期"
            style="width: 140px"
            @update:formatted-value="
              (v: string | null) => (draft.startDate = v ?? '')
            "
          />
          <NDatePicker
            type="date"
            size="small"
            clearable
            value-format="yyyy-MM-dd"
            :formatted-value="draft.endDate || null"
            placeholder="结束日期"
            style="width: 140px"
            @update:formatted-value="
              (v: string | null) => (draft.endDate = v ?? '')
            "
          />
          <NSelect
            v-model:value="draft.pnlFilter"
            :options="pnlOptions"
            size="small"
            style="width: 115px"
            aria-label="盈亏状态"
          />
          <NButton attr-type="submit" size="small" type="primary">查询</NButton>
          <NButton
            size="small"
            @click="
              reset();
              draft.code = '';
              search();
            "
          >
            <template #icon><RotateCcw :size="13" /></template>
            重置
          </NButton>
          <NButton
            size="small"
            @click="
              desk.act(async () =>
                download(
                  await api('exportPortfolioTrades', {
                    ...query,
                    pnlFilter: query.pnlFilter as 'ALL' | 'PROFIT' | 'LOSS',
                  }),
                  '历史交割单',
                ),
              )
            "
          >
            <template #icon><Download :size="13" /></template>
            导出
          </NButton>
        </form>

        <State :loading="loading" :error="error" :retry="retry" />

        <template v-if="data">
          <NEmpty v-if="!data.total" description="暂无交割单" />
          <template v-else>
            <div class="desktop-only">
              <NDataTable
                :columns="columns"
                :data="data.items"
                :row-key="(row: PortfolioTradeDto) => row.id"
                :scroll-x="1100"
                size="small"
                striped
              />
            </div>

            <div class="mobile-only flex flex-col gap-3">
              <article
                v-for="t in data.items"
                :key="'mt-' + t.id"
                class="bento-inner flex flex-col gap-2"
              >
                <div class="row justify-between">
                  <div class="row">
                    <NTag
                      size="tiny"
                      :type="t.side === 'BUY' ? 'error' : 'success'"
                      :bordered="false"
                    >
                      {{ cn(t.side) }}
                    </NTag>
                    <span class="font-bold">{{ t.name }}</span>
                    <span class="muted-text num">{{ t.code }}</span>
                  </div>
                  <span class="muted-text num text-[12px]">{{
                    t.tradeDate
                  }}</span>
                </div>
                <div class="grid grid-cols-3 gap-2 num text-[12px]">
                  <div>
                    <span class="metric-label">成交价 × 股数</span>
                    <span class="font-semibold"
                      >{{ t.price }} × {{ t.shares }}</span
                    >
                  </div>
                  <div>
                    <span class="metric-label">成交额 / 税费</span>
                    <span>{{ t.grossAmount }} / {{ t.totalFee }}</span>
                  </div>
                  <div class="text-right">
                    <span class="metric-label">净盈亏</span>
                    <span
                      class="font-bold"
                      :class="tone(t.realizedNetPnl)"
                      >{{ t.realizedNetPnl ?? "—" }}</span
                    >
                  </div>
                </div>
                <div class="row justify-between pt-2 border-t border-[var(--line)]">
                  <span class="muted-text text-[12px]">{{
                    t.note || "无备注"
                  }}</span>
                  <NButton
                    size="tiny"
                    quaternary
                    type="error"
                    @click="undoTarget = t"
                  >
                    撤销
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
          />
        </template>
      </section>
    </NTabPane>

    <NTabPane name="paper" tab="10 万系统模拟仓">
      <Paper v-if="tab === 'paper'" />
    </NTabPane>

    <NTabPane name="backtest" tab="历史策略回测">
      <Backtest v-if="tab === 'backtest'" />
    </NTabPane>
  </NTabs>

  <NModal
    :show="Boolean(undoTarget)"
    preset="dialog"
    type="warning"
    title="撤销交割单确认"
    positive-text="确认撤销"
    negative-text="取消"
    @positive-click="confirmUndo"
    @negative-click="undoTarget = null"
    @close="undoTarget = null"
  >
    <p v-if="undoTarget" class="m-0 leading-relaxed">
      确定删除该笔 {{ undoTarget.tradeDate }} {{ cn(undoTarget.side) }}
      {{ undoTarget.name }} {{ undoTarget.shares }} 股的记录？系统将自动重算对应持仓与资金。
    </p>
  </NModal>
</template>
