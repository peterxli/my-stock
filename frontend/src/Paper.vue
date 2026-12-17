<script setup lang="ts">
import { ref } from "vue";
import { NButton, NTag, NModal, NEmpty } from "naive-ui";
import { RotateCcw } from "@lucide/vue";
import { api, resource, useDesk, date } from "./api";
import { listing } from "./list";
import { cn, tone, signed } from "./labels";
import type { PaperTradeDto } from "./contract";
import Pager from "./Pager.vue";
import Performance from "./Performance.vue";
import State from "./State.vue";

const desk = useDesk();
const resetModal = ref(false);
const overview = resource(() => api("getPaperOverview"));
const account = overview.data;

const { data, page, size, pages, loading, error, retry } = listing<PaperTradeDto>(
  {},
  (q) =>
    api("listPaperTrades", {
      page: Number(q.page),
      pageSize: Number(q.pageSize) as 50 | 200,
    }),
);

function confirmReset() {
  resetModal.value = false;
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
    <section class="bento-card">
      <div class="row justify-between mb-4">
        <h3 class="m-0 text-[16px] font-bold">收益对照</h3>
        <NButton
          size="small"
          type="error"
          secondary
          :disabled="desk.busy || overview.loading.value"
          @click="resetModal = true"
        >
          <template #icon><RotateCcw :size="13" /></template>
          重置 10 万模拟仓
        </NButton>
      </div>
      <Performance :data="account" />
    </section>

    <h2 class="section-heading">
      <span>模拟持仓</span>
      <NTag size="small" round :bordered="false" class="num">{{
        account.positions.length
      }}</NTag>
    </h2>

    <div v-if="!account.positions.length" class="bento-card">
      <NEmpty
        :description="
          account.totalClosedTrades
            ? '当前空仓'
            : '10万模拟仓正在等待首个符合低吸与温度计条件的交易信号自动建仓'
        "
      />
    </div>

    <div v-else class="flex flex-col gap-3">
      <article
        v-for="p in account.positions"
        :key="p.code"
        class="bento-card flex flex-col gap-3"
      >
        <div class="row">
          <RouterLink :to="'/stock/' + p.code" class="link-anchor">
            {{ p.name }}
            <span class="num muted-text font-normal">{{ p.code }}</span>
          </RouterLink>
          <span class="font-bold num">{{ p.totalShares }} 股</span>
          <NTag size="small" :bordered="false" class="num">
            {{ p.buyDate }} 买入 · T+1{{
              p.buyDate === date() ? " 今日冻结" : ""
            }}
          </NTag>
          <NTag
            v-if="p.pendingLimitDownSell"
            size="small"
            type="warning"
            :bordered="false"
          >
            跌停待卖
          </NTag>
        </div>

        <div class="grid grid-cols-2 md:grid-cols-6 gap-2.5 num">
          <div
            v-for="(value, key) in {
              含税成本: p.avgCostInclFee,
              最新价: p.latestPrice,
              浮盈亏: signed(p.unrealizedPnlPct, '%'),
              止损价: p.stopLossPrice,
              目标价: p.targetProfitPrice,
              移动止盈线: p.trailingActivated ? p.trailingStopPrice : '未激活',
            }"
            :key="key"
            class="bento-inner"
          >
            <span class="metric-label">{{ key }}</span>
            <span
              class="font-bold text-[15px]"
              :class="key === '浮盈亏' ? tone(p.unrealizedPnlPct) : ''"
            >
              {{ value ?? "—" }}
            </span>
          </div>
        </div>
      </article>
    </div>
  </template>

  <h2 class="section-heading">自动交割</h2>
  <section class="bento-card">
    <State :loading="loading" :error="error" :retry="retry" />
    <template v-if="data && !error && !loading">
      <NEmpty v-if="!data.total" description="暂无自动交割" />
      <div v-else class="flex flex-col gap-2.5">
        <div
          v-for="t in data.items"
          :key="t.id"
          class="bento-inner grid gap-2 grid-cols-2 lg:grid-cols-5 num"
        >
          <div>
            <div class="font-bold">{{ t.name }} {{ t.code }}</div>
            <div class="muted-text">{{ t.tradeDate }}</div>
          </div>
          <div>
            <div class="font-medium">
              {{ cn(t.side) }} · {{ cn(t.triggerReason) }}
            </div>
            <div class="muted-text">{{ cn(t.matchMode) }}</div>
          </div>
          <div>
            <div>成交 {{ t.price }}</div>
            <div class="muted-text">{{ t.shares }} 股</div>
          </div>
          <div>
            <div>金额 {{ t.grossAmount }}</div>
            <div class="muted-text">税费 {{ t.totalFee }}</div>
          </div>
          <div>
            <div>
              净盈亏
              <span class="font-bold" :class="tone(t.realizedNetPnl)">{{
                signed(t.realizedNetPnl)
              }}</span>
            </div>
            <div class="muted-text" :class="tone(t.returnPct)">
              {{ signed(t.returnPct, "%") }}
            </div>
          </div>
        </div>
      </div>

      <Pager
        v-model:page="page"
        v-model:size="size"
        :pages="pages"
        :total="data.total"
      />
    </template>
  </section>

  <NModal
    :show="resetModal"
    preset="dialog"
    type="warning"
    title="重置 10 万系统模拟仓"
    positive-text="确认重置"
    negative-text="取消"
    @positive-click="confirmReset"
    @negative-click="resetModal = false"
    @close="resetModal = false"
  >
    <p class="m-0 leading-relaxed">
      确定重置『10 万系统模拟仓』？清空历史模拟记录后将重新从 100,000 元起跑，不影响你的实盘账本。
    </p>
  </NModal>
</template>
