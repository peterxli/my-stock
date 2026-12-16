<script setup lang="ts">
import { ref, watch } from "vue";
import { useRoute } from "vue-router";
import { api, useDesk, resource, download, poll } from "./api";
import { listing } from "./list";
import { cn, tone } from "./labels";
import type { PortfolioTradeDto } from "./contract";
import State from "./State.vue";
import Pager from "./Pager.vue";
import Positions from "./Positions.vue";
const tab = ref(0),
  desk = useDesk(),
  code = String(useRoute().params.code || "");
const overview = resource(() => api("getPortfolioOverview")),
  o = overview.data;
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
} = listing({ code, startDate: "", endDate: "", pnlFilter: "ALL" }, (q) =>
  api("listPortfolioTrades", q),
);
poll(45000, () => {
  if (!tab.value && !overview.loading.value && !desk.trade) overview.retry();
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
function undo(t: PortfolioTradeDto) {
  if (
    confirm(
      "确定删除该笔 " +
        t.tradeDate +
        " " +
        cn(t.side) +
        " " +
        t.name +
        " " +
        t.shares +
        " 股的记录？系统将自动重算对应持仓与资金。",
    )
  )
    desk.act(async () => {
      await api("deletePortfolioTrade", { tradeId: t.id });
      desk.revision++;
      return "已撤销并重算持仓与资金";
    });
}
import Paper from "./Paper.vue";
import Backtest from "./Backtest.vue";
</script>
<template>
  <div class="row mb-4">
    <button
      v-for="(title, i) in ['我的实盘账本', '10 万系统模拟仓', '历史策略回测']"
      :class="{ primary: tab === i }"
      @click="tab = i"
    >
      {{ title }}
    </button>
  </div>
  <template v-if="tab === 0"
    ><State
      :loading="overview.loading.value"
      :error="overview.error.value"
      :retry="overview.retry" />
    <template v-if="o"
      ><section class="panel row justify-between">
        <div
          v-for="(x, k) in {
            总本金: o.totalCapital,
            持仓市值: o.totalMarketValue,
            可用现金: o.availableCash,
            总浮盈亏: o.totalUnrealizedPnl,
            已实现净盈亏: o.totalRealizedNetPnl,
          }"
        >
          <small>{{ k }}</small><strong
            :class="k.includes('盈亏') ? tone(x) : ''"
            >{{ x }}
            <em v-if="k === '总浮盈亏'"
              >{{ o.totalUnrealizedPnlPct }}%</em
            ></strong
          >
        </div>
        <div
          :class="{
            hint: o.suggestedPosMaxPct != null && o.overPositionWarning,
          }"
        >
          <small>总仓位 / 建议上限</small
          ><strong
            >{{ o.positionRatioPct }}% /
            {{
              o.suggestedPosMaxPct == null ? "—" : o.suggestedPosMaxPct + "%"
            }}</strong
          >{{
            o.suggestedPosMaxPct != null && o.overPositionWarning
              ? "仓位已超限"
              : ""
          }}
        </div>
      </section>
      <Positions :items="o.positions"
    /></template>
    <h2>历史交割单</h2>
    <section class="panel">
      <form @submit.prevent="search" class="row">
        <input
          placeholder="股票代码"
          aria-label="股票代码"
          v-model="draft.code"
        /><input
          type="date"
          aria-label="开始日期"
          v-model="draft.startDate"
        /><input type="date" aria-label="结束日期" v-model="draft.endDate" />
        <select v-model="draft.pnlFilter" aria-label="盈亏状态">
          <option v-for="k in ['ALL', 'PROFIT', 'LOSS']" :value="k">
            {{ cn(k) }}
          </option></select
        ><button class="primary">查询</button
        ><button
          type="button"
          @click="
            reset();
            draft.code = '';
            search();
          "
        >
          重置</button
        ><button
          type="button"
          @click="
            desk.act(async () =>
              download(await api('exportPortfolioTrades', query), '历史交割单'),
            )
          "
        >
          导出
        </button>
      </form>
      <State :loading :error :retry />
      <template v-if="data"
        ><div class="scroll">
          <table>
            <thead>
              <tr>
                <th>股票名称</th>
                <th>成交日期</th>
                <th>方向</th>
                <th>成交价 × 股数</th>
                <th>成交额</th>
                <th>佣金 / 过户 / 印花税</th>
                <th>总税费</th>
                <th>净盈亏</th>
                <th>备注</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="t in data.items" :key="t.id">
                <td data-label="股票">{{ t.name }} {{ t.code }}</td>
                <td data-label="日期">{{ t.tradeDate }}</td>
                <td data-label="方向">{{ cn(t.side) }}</td>
                <td data-label="成交价×股数">{{ t.price }} × {{ t.shares }}</td>
                <td data-label="成交额">{{ t.grossAmount }}</td>
                <td data-label="佣金/过户/印花税">
                  {{ t.commission }} / {{ t.transferFee }} / {{ t.stampDuty }}
                </td>
                <td data-label="总税费">{{ t.totalFee }}</td>
                <td data-label="净盈亏" :class="tone(t.realizedNetPnl)">
                  {{ t.realizedNetPnl ?? "—" }}
                </td>
                <td data-label="备注">{{ t.note }}</td>
                <td data-label="操作">
                  <button @click="undo(t)">撤销</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="!data.total">暂无交割单</p>
        <Pager
          v-model:page="page"
          v-model:size="size"
          :pages
          :total="data.total"
      /></template></section
  ></template>
  <Paper v-if="tab === 1" /><Backtest v-if="tab === 2" />
</template>
