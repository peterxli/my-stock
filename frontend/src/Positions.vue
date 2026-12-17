<script setup lang="ts">
import { NButton, NTag, NTooltip, NEmpty } from "naive-ui";
import {
  AlertTriangle,
  ShieldCheck,
  ShieldAlert,
  TrendingUp,
  SlidersHorizontal,
  ArrowUpRight,
  Coins,
} from "@lucide/vue";
import { useDesk } from "./api";
import type { PortfolioPositionDto } from "./contract";
import { tone, signed, badgeTagType } from "./labels";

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
  const values = prices.filter(Boolean).map(Number);
  const min = Math.min(...values);
  const span = Math.max(...values) - min || 1;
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
  <h2 class="section-heading">
    <span>我的实盘持仓</span>
    <NTag size="small" round :bordered="false" class="num"
      >{{ items.length }} 只</NTag
    >
  </h2>

  <div v-if="!items.length" class="bento-card">
    <NEmpty
      description="当前空仓 / 看到合适低吸机会在手机券商买完后，点「+ 5 秒记一笔实盘」即可开启自动止盈止损盯盘"
    />
  </div>

  <div v-else class="bento-grid">
    <article
      v-for="p in items"
      :key="p.code"
      class="bento-card flex flex-col gap-3"
      :class="{
        'position-warning':
          p.nearStopLossWarning ||
          (p.latestPrice && +p.latestPrice < +p.stopLossPrice * 1.02),
      }"
    >
      <div class="row justify-between">
        <div class="row">
          <h3 class="m-0 text-[16px] font-bold">{{ p.name }}</h3>
          <span class="muted-text num">{{ p.code }}</span>
          <NTag
            v-if="
              p.nearStopLossWarning ||
              (p.latestPrice && +p.latestPrice < +p.stopLossPrice * 1.02)
            "
            size="tiny"
            type="error"
            :bordered="false"
          >
            <template #icon><AlertTriangle :size="11" /></template>
            临近止损
          </NTag>
        </div>
        <span class="muted-text num"
          >持仓 {{ p.holdingTradingDays }} 个交易日</span
        >
      </div>

      <div class="bento-inner grid grid-cols-2 gap-3">
        <div>
          <span class="metric-label">现价 · 今日</span>
          <span class="metric-value num" :class="tone(p.dayChangePct)">
            {{ p.latestPrice ?? "—" }}
            <span class="text-[13px] font-semibold ml-1">{{
              signed(p.dayChangePct, "%")
            }}</span>
          </span>
        </div>
        <div class="text-right">
          <span class="metric-label">累计浮盈亏</span>
          <span class="metric-value num" :class="tone(p.unrealizedPnl)">
            {{ signed(p.unrealizedPnl) }}
            <span class="text-[13px] font-semibold ml-1">{{
              signed(p.unrealizedPnlPct, "%")
            }}</span>
          </span>
        </div>
      </div>

      <div class="row">
        <span class="font-semibold num">{{ p.totalShares }} 股</span>
        <NTag size="small" :bordered="false" class="num">
          今日可卖 {{ p.sellableShares }} 股 / T+1 冻结 {{ p.frozenShares }} 股
        </NTag>
      </div>

      <div>
        <div class="track">
          <i
            v-for="m in markers(p)"
            :key="m.label"
            :title="m.label + ' ' + m.x"
            :style="{ left: m.left }"
            :class="{ now: m.label === '现价', guard: m.label === '保护' }"
          />
        </div>
        <div class="flex items-center justify-between flex-wrap gap-2 mt-1">
          <div v-for="m in markers(p)" :key="m.label" class="text-center">
            <span class="metric-label !mb-0">{{ m.label }}</span>
            <span class="font-semibold text-[13px] num">{{ m.x }}</span>
          </div>
        </div>
      </div>

      <div class="row">
        <NTag
          v-if="p.trailingActivated"
          size="small"
          type="warning"
          :bordered="false"
        >
          <template #icon><ShieldCheck :size="13" /></template>
          移动止盈守护中（保护价 {{ p.trailingStopPrice ?? "—" }}）
        </NTag>
        <span v-else class="muted-text">
          {{ p.trailingEnabled ? "移动止盈待激活" : "移动止盈已关闭" }}
        </span>
      </div>

      <!-- V2.0 非侵入联动：行业风向与暗雷徽章行 -->
      <div
        v-if="(p.radarBadges && p.radarBadges.length) || p.upstreamCommodityHint"
        class="bento-inner flex flex-col gap-1.5"
      >
        <div
          v-if="p.upstreamCommodityHint"
          class="flex items-center gap-1.5 text-[12px]"
        >
          <Coins :size="13" class="brand-text shrink-0" />
          <span class="font-medium">{{ p.upstreamCommodityHint }}</span>
        </div>
        <div v-if="p.radarBadges && p.radarBadges.length" class="row">
          <NTooltip
            v-for="b in p.radarBadges"
            :key="b.key + b.label"
            :disabled="!b.detail"
          >
            <template #trigger>
              <NTag
                size="tiny"
                :type="badgeTagType(b.tone)"
                :bordered="false"
              >
                <template #icon>
                  <ShieldAlert v-if="b.tone === 'DANGER'" :size="11" />
                  <AlertTriangle v-else-if="b.tone === 'WARNING'" :size="11" />
                  <TrendingUp v-else-if="b.tone === 'POSITIVE'" :size="11" />
                  <ShieldCheck v-else :size="11" />
                </template>
                {{ b.label }}
              </NTag>
            </template>
            {{ b.detail }}
          </NTooltip>
        </div>
      </div>

      <div class="row pt-3 mt-auto border-t border-[var(--line)]">
        <NButton
          size="small"
          :disabled="!p.sellableShares"
          @click="desk.book(p, 'SELL')"
        >
          卖出记账
        </NButton>
        <NButton size="small" @click="desk.book(p)">加仓</NButton>
        <NButton size="small" @click="desk.book(p, 'risk')">
          <template #icon><SlidersHorizontal :size="13" /></template>
          调止损线
        </NButton>
        <RouterLink :to="'/stock/' + p.code" class="link-anchor ml-auto text-[13px]">
          看详情
          <ArrowUpRight :size="14" />
        </RouterLink>
      </div>
    </article>
  </div>
</template>
