<script setup lang="ts">
import { NTag, NAlert, NEmpty, NProgress, NTooltip } from "naive-ui";
import {
  Radar,
  Coins,
  Cpu,
  ShieldCheck,
  ShieldAlert,
  AlertTriangle,
  CalendarClock,
  Flame,
  Sprout,
  Sparkles,
  CheckCircle2,
  Radio,
} from "@lucide/vue";
import { radarApi, resource } from "../api";
import {
  cn,
  tone,
  signed,
  badgeTagType,
  crowdingTagType,
  resonanceTagType,
  timestamp,
} from "../labels";
import State from "../State.vue";

const props = defineProps<{ code: string }>();

const { data, loading, error, retry } = resource(() =>
  radarApi.getStockCheckup(props.code),
);
</script>

<template>
  <section class="bento-card mt-4">
    <div class="row justify-between mb-3">
      <div class="row">
        <Radar :size="18" class="brand-text" />
        <h3 class="m-0 text-[16px] font-bold">V2.0 行业风向与暗雷体检</h3>
      </div>
      <div v-if="data" class="row">
        <NTag
          v-for="sec in data.sectors"
          :key="sec"
          size="small"
          type="info"
          :bordered="false"
        >
          {{ sec }}
        </NTag>
        <NTag
          v-if="!data.calendarSourceOk"
          size="small"
          :bordered="false"
        >
          <template #icon><CalendarClock :size="12" /></template>
          解禁/财报日历暂缺
        </NTag>
      </div>
    </div>

    <State :loading="loading && !data" :error="error" :retry="retry" />

    <template v-if="data">
      <!-- 日历暂缺灰标警示（绝不误报无风险） -->
      <NAlert
        v-if="!data.calendarSourceOk"
        type="warning"
        class="mb-3"
      >
        <template #icon><CalendarClock :size="16" /></template>
        <div class="row">
          <NTag size="small" :bordered="false">解禁/财报日历暂缺</NTag>
          <span>
            {{
              data.calendarNote ||
              "外部日历源暂未返回数据，请以交易所/券商 App 最新公告为准，切勿默认为无风险"
            }}
          </span>
        </div>
      </NAlert>

      <div class="bento-grid-2">
        <!-- 左栏：5 项暗雷与加分体检清单 -->
        <div class="bento-inner flex flex-col gap-2.5">
          <div class="row">
            <ShieldCheck :size="16" class="brand-text" />
            <h4 class="m-0 text-[14px] font-bold">暗雷与加分体检清单</h4>
          </div>

          <NEmpty
            v-if="!data.checkupItems.length && !data.badges.length"
            :description="
              data.calendarSourceOk
                ? '体检通过：近 30 天无大额解禁/减持预警，暂未进入财报盲盒期'
                : '解禁/财报日历暂缺，请以交易所公告为准'
            "
            size="small"
          />

          <div v-else class="flex flex-col gap-2">
            <div
              v-for="item in data.checkupItems.length ? data.checkupItems : data.badges"
              :key="item.key + item.label"
              class="p-2.5 rounded-lg bg-[var(--paper)] border border-[var(--line)] flex items-start gap-2.5"
            >
              <NTag
                size="small"
                :type="badgeTagType(item.tone)"
                :bordered="false"
                class="shrink-0"
              >
                <template #icon>
                  <ShieldAlert v-if="item.tone === 'DANGER'" :size="12" />
                  <AlertTriangle
                    v-else-if="item.tone === 'WARNING'"
                    :size="12"
                  />
                  <CheckCircle2
                    v-else-if="item.tone === 'POSITIVE'"
                    :size="12"
                  />
                  <CalendarClock v-else :size="12" />
                </template>
                {{ item.label }}
              </NTag>
              <span v-if="item.detail" class="muted-text text-[12px] leading-relaxed">
                {{ item.detail }}
              </span>
            </div>
          </div>
        </div>

        <!-- 右栏：所属板块拥挤度 + 上游商品共振 + 美股映射 -->
        <div class="flex flex-col gap-3">
          <!-- 所属板块拥挤度 -->
          <div class="bento-inner flex flex-col gap-2">
            <div class="row justify-between">
              <div class="row">
                <Flame :size="15" class="up" />
                <h4 class="m-0 text-[14px] font-bold">所属板块拥挤度周期</h4>
              </div>
              <NTag
                v-if="data.sectorCrowding"
                size="small"
                :type="crowdingTagType(data.sectorCrowding.crowdingStage)"
                :bordered="false"
              >
                <template #icon>
                  <Sprout
                    v-if="data.sectorCrowding.crowdingStage === 'LURKING'"
                    :size="12"
                  />
                  <AlertTriangle
                    v-else-if="data.sectorCrowding.crowdingStage === 'OVERHEATED'"
                    :size="12"
                  />
                  <Sparkles v-else :size="12" />
                </template>
                {{
                  data.sectorCrowding.crowdingLabel ||
                  cn(data.sectorCrowding.crowdingStage)
                }}
              </NTag>
            </div>

            <template v-if="data.sectorCrowding">
              <div class="row justify-between num text-[13px]">
                <span class="font-semibold">{{
                  data.sectorCrowding.sectorName
                }}</span>
                <span :class="tone(data.sectorCrowding.change1dPct)">
                  当日 {{ signed(data.sectorCrowding.change1dPct, "%") }}
                </span>
                <span class="muted-text">
                  成交占比 {{ data.sectorCrowding.turnoverSharePct }}%
                </span>
                <span class="muted-text">
                  分位
                  {{
                    data.sectorCrowding.activePercentile != null
                      ? data.sectorCrowding.activePercentile + "%"
                      : "暂无"
                  }}
                </span>
              </div>
              <NProgress
                v-if="data.sectorCrowding.activePercentile != null"
                type="line"
                :percentage="
                  Math.min(
                    100,
                    Math.max(0, Number(data.sectorCrowding.activePercentile)),
                  )
                "
                :show-indicator="false"
                :height="6"
                :status="
                  data.sectorCrowding.crowdingStage === 'OVERHEATED'
                    ? 'error'
                    : data.sectorCrowding.crowdingStage === 'LURKING'
                      ? 'success'
                      : 'warning'
                "
              />
            </template>
            <span v-else class="muted-text">暂无所属板块拥挤度快照</span>
          </div>

          <!-- 上游商品涨价与去库共振 -->
          <div class="bento-inner flex flex-col gap-2">
            <div class="row">
              <Coins :size="15" class="brand-text" />
              <h4 class="m-0 text-[14px] font-bold">上游商品涨价 / 去库动态</h4>
            </div>
            <span v-if="!data.upstreamCommodities.length" class="muted-text">
              该标的暂无直接绑定的上游大宗商品品种
            </span>
            <div v-else class="flex flex-col gap-2">
              <div
                v-for="c in data.upstreamCommodities"
                :key="c.id"
                class="row justify-between p-2 rounded-lg bg-[var(--paper)] border border-[var(--line)] num text-[12px]"
              >
                <div class="row">
                  <NTag
                    size="tiny"
                    :type="resonanceTagType(c.resonanceLevel)"
                    :bordered="false"
                  >
                    {{ c.resonanceLabel || cn(c.resonanceLevel) }}
                  </NTag>
                  <span class="font-semibold">{{ c.name }}</span>
                </div>
                <div class="row">
                  <span :class="tone(c.change1dPct)">
                    日 {{ signed(c.change1dPct, "%") }}
                  </span>
                  <span :class="tone(c.change5dPct)">
                    5 日 {{ signed(c.change5dPct, "%") }}
                  </span>
                  <span v-if="c.receipt5dChangePct != null" class="muted-text">
                    仓单 {{ signed(c.receipt5dChangePct, "%") }}
                  </span>
                </div>
              </div>
            </div>
          </div>

          <!-- 美股科技映射 -->
          <div v-if="data.usTechMappings.length" class="bento-inner flex flex-col gap-2">
            <div class="row">
              <Cpu :size="15" class="brand-text" />
              <h4 class="m-0 text-[14px] font-bold">关联美股科技映射</h4>
            </div>
            <div class="row">
              <NTooltip
                v-for="u in data.usTechMappings"
                :key="u.symbol"
              >
                <template #trigger>
                  <NTag size="small" :bordered="false" class="num">
                    {{ u.symbol }} {{ u.name }}
                    <span :class="['ml-1 font-bold', tone(u.changePct)]">
                      {{ signed(u.changePct, "%") }}
                    </span>
                  </NTag>
                </template>
                映射板块：{{ u.mappedSectors.join(" / ") || "科技产业链" }}
              </NTooltip>
            </div>
          </div>
        </div>
      </div>

      <!-- 近期行业催化快讯 -->
      <div v-if="data.recentEvents.length" class="mt-3 pt-3 border-t border-[var(--line)]">
        <div class="row mb-2">
          <Radio :size="15" class="brand-text" />
          <h4 class="m-0 text-[14px] font-bold">近 3 日关联行业催化快讯</h4>
        </div>
        <div class="flex flex-col gap-2">
          <div
            v-for="ev in data.recentEvents"
            :key="ev.id"
            class="bento-inner row justify-between"
          >
            <div class="row">
              <NTag
                size="tiny"
                :type="ev.tier === 'S' ? 'error' : ev.tier === 'A' ? 'warning' : 'info'"
                :bordered="false"
              >
                {{ ev.tier }} 级
              </NTag>
              <span class="font-medium text-[13px]">{{ ev.zhTitle }}</span>
            </div>
            <span class="muted-text num text-[11px]">{{
              timestamp(ev.publishedAt)
            }}</span>
          </div>
        </div>
      </div>
    </template>
  </section>
</template>
