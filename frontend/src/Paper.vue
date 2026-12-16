<script setup lang="ts">
import { api, resource, useDesk, date } from "./api";
import { listing } from "./list";
import { cn, tone, signed } from "./labels";
import Pager from "./Pager.vue";
import Performance from "./Performance.vue";
import State from "./State.vue";
const desk = useDesk();
const overview = resource(() => api("getPaperOverview")),
  account = overview.data;
const { data, page, size, pages, loading, error, retry } = listing({}, (q) =>
  api("listPaperTrades", q),
);
function reset() {
  if (
    !confirm(
      "确定重置『10 万系统模拟仓』？清空历史模拟记录后将重新从 100,000 元起跑，不影响你的实盘账本。",
    )
  )
    return;
  desk.act(async () => {
    account.value = await api("resetPaperAccount", {
      body: { confirmed: true },
    });
    data.value = undefined;
    page.value = 1;
    retry();
    overview.retry();
    return "模拟仓已重置";
  });
}
</script>
<template>
  <State
    :loading="overview.loading.value"
    :error="overview.error.value"
    :retry="overview.retry"
  />
  <template v-if="account">
    <section class="panel">
      <div class="row justify-between mb-4">
        <h3>收益对照</h3>
        <button
          class="up"
          :disabled="desk.busy || overview.loading.value"
          @click="reset"
        >
          重置 10 万模拟仓
        </button>
      </div>
      <Performance :data="account" />
    </section>
    <h2>模拟持仓 · {{ account.positions.length }}</h2>
    <p class="panel" v-if="!account.positions.length">
      {{
        account.totalClosedTrades
          ? "当前空仓"
          : "10万模拟仓正在等待首个符合低吸与温度计条件的交易信号自动建仓"
      }}
    </p>
    <article class="panel mb-3" v-for="p in account.positions" :key="p.code">
      <div class="row">
        <router-link :to="'/stock/' + p.code"
          >{{ p.name }} {{ p.code }}</router-link
        ><b>{{ p.totalShares }} 股</b>
        <span class="tag"
          >{{ p.buyDate }} 买入 · T+1{{
            p.buyDate === date() ? " 今日冻结" : ""
          }}</span
        ><b class="tag ORANGE" v-if="p.pendingLimitDownSell">跌停待卖</b>
      </div>
      <div class="grid grid-cols-3 md:grid-cols-6 mt-3 gap-2">
        <div
          v-for="(value, key) in {
            含税成本: p.avgCostInclFee,
            最新价: p.latestPrice,
            浮盈亏: signed(p.unrealizedPnlPct, '%'),
            止损价: p.stopLossPrice,
            目标价: p.targetProfitPrice,
            移动止盈线: p.trailingActivated ? p.trailingStopPrice : '未激活',
          }"
        >
          <small>{{ key }}</small><b
            :class="key === '浮盈亏' ? tone(p.unrealizedPnlPct) : ''"
            >{{ value ?? "—" }}</b
          >
        </div>
      </div>
    </article>
  </template>
  <h2>自动交割</h2>
  <section class="panel">
    <State :loading :error :retry />
    <template v-if="data && !error && !loading">
      <p v-if="!data.total">暂无自动交割</p>
      <div
        class="line pb-3 grid gap-2 grid-cols-2 lg:grid-cols-5"
        v-for="t in data.items"
        :key="t.id"
      >
        <div>
          <b>{{ t.name }} {{ t.code }}</b
          ><small>{{ t.tradeDate }}</small>
        </div>
        <div>
          {{ cn(t.side) }} · {{ cn(t.triggerReason)
          }}<small>{{ cn(t.matchMode) }}</small>
        </div>
        <div>
          成交 {{ t.price }}<small>{{ t.shares }} 股</small>
        </div>
        <div>
          金额 {{ t.grossAmount }}<small>税费 {{ t.totalFee }}</small>
        </div>
        <div>
          净盈亏
          <b :class="tone(t.realizedNetPnl)">{{
            signed(t.realizedNetPnl)
          }}</b><small :class="tone(t.returnPct)">{{
            signed(t.returnPct, "%")
          }}</small>
        </div>
      </div>
      <Pager
        v-model:page="page"
        v-model:size="size"
        :pages
        :total="data.total"
      />
    </template>
  </section>
</template>
