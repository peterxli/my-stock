<script setup lang="ts">
import { useDesk } from "./api";
import type { PortfolioPositionDto } from "./contract";
import { tone, signed } from "./labels";
defineProps<{ items: PortfolioPositionDto[] }>();
const desk = useDesk();
function markers(p: PortfolioPositionDto) {
  const prices = [
    p.stopLossPrice,
    p.avgCostInclFee,
    p.latestPrice,
    p.targetProfitPrice,
    p.trailingActivated ? p.trailingStopPrice : null,
  ];
  const values = prices.filter(Boolean).map(Number),
    min = Math.min(...values),
    span = Math.max(...values) - min || 1;
  return prices
    .map((x, i) => ({
      label: ["止损", "含税成本", "现价", "目标", "保护"][i],
      x,
      left: (100 * (Number(x) - min)) / span + "%",
    }))
    .filter((v) => v.x)
    .sort((a, b) => Number(a.x) - Number(b.x));
}
</script>
<template>
  <h2>
    我的实盘持仓 <small>{{ items.length }} 只</small>
  </h2>
  <p class="panel" v-if="!items.length">
    当前空仓 / 看到合适低吸机会在手机券商买完后，点「+ 5
    秒记一笔实盘」即可开启自动止盈止损盯盘
  </p>
  <div class="cards">
    <article
      v-for="p in items"
      :key="p.code"
      :class="{
        warning:
          p.nearStopLossWarning ||
          (p.latestPrice && +p.latestPrice < +p.stopLossPrice * 1.02),
      }"
    >
      <div class="row">
        <h3>{{ p.name }}</h3>
        <small>{{ p.code }}</small
        ><small class="ml-auto">持仓 {{ p.holdingTradingDays }} 个交易日</small>
      </div>
      <div class="row justify-between">
        <div :class="tone(p.dayChangePct)">
          <small>现价 · 今日</small
          ><strong
            >{{ p.latestPrice ?? "—" }}
            <em>{{ signed(p.dayChangePct, "%") }}</em></strong
          >
        </div>
        <div class="text-right" :class="tone(p.unrealizedPnl)">
          <small>累计浮盈亏</small
          ><strong
            >{{ signed(p.unrealizedPnl) }}
            <em>{{ signed(p.unrealizedPnlPct, "%") }}</em></strong
          >
        </div>
      </div>
      <div class="row">
        <b>{{ p.totalShares }} 股</b
        ><span class="tag"
          >今日可卖 {{ p.sellableShares }} 股 / T+1 冻结
          {{ p.frozenShares }} 股</span
        >
      </div>
      <div class="track">
        <i
          v-for="m in markers(p)"
          :key="m.label"
          :title="m.label + m.x"
          :style="{ left: m.left }"
          :class="{ now: m.label === '现价', guard: m.label === '保护' }"
        />
      </div>
      <div class="row justify-between">
        <div v-for="m in markers(p)" :key="m.label">
          <small>{{ m.label }}</small
          ><b>{{ m.x }}</b>
        </div>
      </div>
      <div>
        <span v-if="p.trailingActivated" class="tag ORANGE"
          >移动止盈守护中（保护价 {{ p.trailingStopPrice ?? "—" }}）</span
        ><small v-else>{{
          p.trailingEnabled ? "移动止盈待激活" : "移动止盈已关闭"
        }}</small>
      </div>
      <div class="row actions">
        <button @click="desk.book(p, 'SELL')" :disabled="!p.sellableShares">
          卖出记账</button
        ><button @click="desk.book(p)">加仓</button
        ><button @click="desk.book(p, 'risk')">调止损线</button
        ><RouterLink :to="'/stock/' + p.code">看详情</RouterLink>
      </div>
    </article>
  </div>
</template>
