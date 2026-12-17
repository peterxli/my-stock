<script setup lang="ts">
import { computed, h, watch } from "vue";
import {
  NButton,
  NInput,
  NSelect,
  NSwitch,
  NTag,
  NDataTable,
  NEmpty,
  NTooltip,
  type DataTableColumns,
} from "naive-ui";
import {
  Globe,
  TrendingUp,
  TrendingDown,
  Minus,
  Cpu,
  Coins,
  Download,
  RefreshCw,
  Search as SearchIcon,
  RotateCcw,
  ArrowUpRight,
  Info,
} from "@lucide/vue";
import { radarApi, useDesk, download } from "../api";
import { listing } from "../list";
import {
  cn,
  tone,
  signed,
  macroRegimeLabel,
  resonanceLevels,
  commoditySources,
  resonanceTagType,
} from "../labels";
import type {
  RadarMacroSummaryDto,
  RadarCommoditySignalDto,
} from "../contract";
import State from "../State.vue";
import Pager from "../Pager.vue";

const props = defineProps<{
  macro: RadarMacroSummaryDto | null;
  refreshing?: boolean;
}>();

const emit = defineEmits<{
  jumpSector: [sector: string];
  refreshRadar: [];
}>();

const desk = useDesk();

const list = listing<RadarCommoditySignalDto>(
  {
    keyword: "",
    resonanceLevels: "",
    marketSources: "",
    holdingOnly: "",
  },
  ({ holdingOnly, ...q }) =>
    radarApi.listCommodities({
      ...q,
      holdingOnly: holdingOnly === "1" ? true : undefined,
      page: Number(q.page),
      pageSize: Number(q.pageSize) as 50 | 200,
    }),
);

const {
  data,
  loading,
  error,
  retry,
  draft,
  query,
  page,
  pages,
  size,
  search,
  reset,
} = list;

watch(
  () => props.refreshing,
  (val, prev) => {
    if (prev && !val) retry();
  },
);

const resonanceOptions = Object.entries(resonanceLevels).map(
  ([value, label]) => ({ value, label }),
);
const sourceOptions = Object.entries(commoditySources).map(
  ([value, label]) => ({ value, label }),
);

const resonanceOrder: Record<string, number> = {
  STRONG_RESONANCE: 0,
  DROP_WARN: 1,
  PRICE_WATCH: 2,
  DESTOCK_LURK: 3,
  NORMAL: 4,
};

const sortedItems = computed(() => {
  const items = [...(data.value?.items ?? [])];
  return items.sort((a, b) => {
    if (a.holdingRelated !== b.holdingRelated) return a.holdingRelated ? -1 : 1;
    const ra = resonanceOrder[a.resonanceLevel] ?? 9;
    const rb = resonanceOrder[b.resonanceLevel] ?? 9;
    if (ra !== rb) return ra - rb;
    return Number(b.change5dPct ?? -999) - Number(a.change5dPct ?? -999);
  });
});

function exportExcel() {
  desk.act(async () => {
    const { holdingOnly, ...rest } = query.value;
    const blob = await radarApi.exportCommodities({
      ...rest,
      holdingOnly: holdingOnly === "1" ? true : undefined,
    });
    return download(blob, "商品涨价去库雷达");
  });
}

const macroToneClass = computed(() => {
  if (!props.macro) return "surface-info";
  if (props.macro.regime === "TAILWIND") return "surface-down";
  if (props.macro.regime === "HEADWIND") return "surface-up";
  return "surface-info";
});

const cnhBadgeType = computed(() => {
  const d = props.macro?.cnhDirection;
  if (d === "APPRECIATION") return "success";
  if (d === "DEPRECIATION") return "error";
  return "default";
});

const columns = computed<DataTableColumns<RadarCommoditySignalDto>>(() => [
  {
    title: "共振等级",
    key: "resonanceLevel",
    width: 112,
    fixed: "left",
    render: (row) =>
      h(
        NTag,
        {
          size: "small",
          type: resonanceTagType(row.resonanceLevel),
          bordered: false,
        },
        { default: () => row.resonanceLabel || cn(row.resonanceLevel) },
      ),
  },
  {
    title: "商品名称",
    key: "name",
    width: 170,
    fixed: "left",
    render: (row) =>
      h("div", { class: "flex flex-col gap-1" }, [
        h("div", { class: "flex items-center gap-1.5 flex-wrap" }, [
          h("span", { class: "font-semibold" }, row.name),
          row.holdingRelated
            ? h(
                NTag,
                { size: "tiny", type: "info", bordered: false },
                { default: () => "持仓相关" },
              )
            : null,
          row.dataDelayed
            ? h(
                NTag,
                { size: "tiny", type: "warning", bordered: false },
                { default: () => "数据延迟" },
              )
            : null,
        ]),
        h("span", { class: "muted-text num" }, row.symbol),
      ]),
  },
  {
    title: "市场来源",
    key: "marketSource",
    width: 112,
    render: (row) => row.marketSourceLabel || cn(row.marketSource),
  },
  {
    title: "最新价",
    key: "latestPrice",
    width: 100,
    align: "right",
    render: (row) =>
      h(
        "span",
        { class: "num font-semibold" },
        row.latestPrice ? `${row.latestPrice}${row.unit ? " " + row.unit : ""}` : "—",
      ),
  },
  {
    title: "当日涨跌",
    key: "change1dPct",
    width: 96,
    align: "right",
    sorter: (a, b) => Number(a.change1dPct ?? 0) - Number(b.change1dPct ?? 0),
    render: (row) =>
      h(
        "span",
        { class: ["num font-semibold", tone(row.change1dPct)] },
        signed(row.change1dPct, "%"),
      ),
  },
  {
    title: "近 5 日",
    key: "change5dPct",
    width: 96,
    align: "right",
    sorter: (a, b) => Number(a.change5dPct ?? 0) - Number(b.change5dPct ?? 0),
    render: (row) =>
      h(
        "span",
        { class: ["num font-semibold", tone(row.change5dPct)] },
        signed(row.change5dPct, "%"),
      ),
  },
  {
    title: "60 日位置",
    key: "is60dHigh",
    width: 94,
    render: (row) =>
      row.is60dHigh
        ? h(
            NTag,
            { size: "tiny", type: "error", bordered: false },
            { default: () => "创 60 日新高" },
          )
        : h("span", { class: "muted-text" }, "常规区间"),
  },
  {
    title: "仓单 5 日变化",
    key: "receipt5dChangePct",
    width: 112,
    align: "right",
    render: (row) =>
      h(
        "span",
        {
          class: [
            "num font-semibold",
            row.receipt5dChangePct && Number(row.receipt5dChangePct) <= -5
              ? "up"
              : "muted-text",
          ],
        },
        signed(row.receipt5dChangePct, "%"),
      ),
  },
  {
    title: "基差状态",
    key: "basisStatus",
    width: 100,
    render: (row) => row.basisLabel || cn(row.basisStatus),
  },
  {
    title: "关联受益 / 承压板块",
    key: "benefitSectors",
    minWidth: 210,
    render: (row) =>
      h("div", { class: "flex flex-wrap gap-1" }, [
        ...row.benefitSectors.map((sec) =>
          h(
            NButton,
            {
              size: "tiny",
              secondary: true,
              type: "success",
              onClick: () => emit("jumpSector", sec),
            },
            { default: () => `受益·${sec}` },
          ),
        ),
        ...row.pressureSectors.map((sec) =>
          h(
            NTag,
            { size: "tiny", type: "warning", bordered: false },
            { default: () => `承压·${sec}` },
          ),
        ),
      ]),
  },
]);
</script>

<template>
  <div class="flex flex-col gap-4">
    <!-- 顶部 1：汇率与全球资金总水龙头 Bento 卡 -->
    <section class="bento-card">
      <div class="row justify-between mb-3">
        <div class="row">
          <Globe :size="18" class="brand-text" />
          <h3 class="m-0 text-[15px] font-bold">汇率与全球资金总水龙头</h3>
          <span v-if="macro?.capturedAt" class="muted-text num">
            采集于 {{ macro.capturedAt }}
          </span>
          <NTag
            v-if="macro?.usMarketClosed"
            size="tiny"
            type="warning"
            :bordered="false"
          >
            美股昨夜休市
          </NTag>
        </div>
        <NTooltip>
          <template #trigger>
            <span class="muted-text inline-flex items-center gap-1 cursor-help">
              <Info :size="13" />
              CNH 方向说明
            </span>
          </template>
          说明：离岸人民币 CNH 数值下降代表人民币升值（利好外资回流），数值上升代表贬值
        </NTooltip>
      </div>

      <NEmpty
        v-if="!macro"
        description="暂未采集全球隔夜风向数据，可点击右上角「一键刷新雷达」立即获取"
        size="small"
      />

      <template v-else>
        <div class="grid grid-cols-1 lg:grid-cols-12 gap-3 items-stretch">
          <!-- 左侧顺逆风大色块 -->
          <div
            class="lg:col-span-4 rounded-xl border p-4 flex flex-col justify-between gap-2"
            :class="macroToneClass"
          >
            <div class="row justify-between">
              <div class="row">
                <TrendingUp v-if="macro.regime === 'TAILWIND'" :size="20" />
                <TrendingDown
                  v-else-if="macro.regime === 'HEADWIND'"
                  :size="20"
                />
                <Minus v-else :size="20" />
                <span class="text-[20px] font-bold">
                  {{ macro.regimeLabel || macroRegimeLabel(macro.regime) }}
                </span>
              </div>
              <NTag size="small" :bordered="false" class="num">
                综合分 {{ signed(macro.totalScore) }}
              </NTag>
            </div>
            <p class="m-0 text-[13px] leading-relaxed text-[var(--ink)]">
              {{ macro.plainSummary }}
            </p>
            <div class="muted-text text-[11px]">
              说明：离岸人民币 CNH 数值下降代表人民币升值（利好外资回流），数值上升代表贬值
            </div>
          </div>

          <!-- 右侧 4 指标小卡 -->
          <div class="lg:col-span-8 bento-grid-4">
            <div class="bento-inner flex flex-col justify-between gap-1.5">
              <span class="metric-label">离岸人民币 CNH=X</span>
              <span class="metric-value num">{{ macro.cnhRate ?? "—" }}</span>
              <div class="row">
                <span class="num text-[12px] muted-text">{{
                  signed(macro.cnhChangePct, "%")
                }}</span>
                <NTag size="tiny" :type="cnhBadgeType" :bordered="false">
                  {{ macro.cnhDirectionLabel || cn(macro.cnhDirection) }}
                </NTag>
              </div>
            </div>

            <div class="bento-inner flex flex-col justify-between gap-1.5">
              <span class="metric-label">10Y 美债 ^TNX</span>
              <span class="metric-value num">
                {{ macro.tnxYield ? macro.tnxYield + "%" : "—" }}
              </span>
              <span
                class="num text-[12px] font-semibold"
                :class="
                  macro.tnxChangeBp && Number(macro.tnxChangeBp) <= -5
                    ? 'down'
                    : macro.tnxChangeBp && Number(macro.tnxChangeBp) >= 8
                      ? 'up'
                      : 'muted-text'
                "
              >
                {{ signed(macro.tnxChangeBp, " bp") }}
              </span>
            </div>

            <div class="bento-inner flex flex-col justify-between gap-1.5">
              <span class="metric-label">金龙 / 恒科</span>
              <div class="flex flex-col gap-0.5 num">
                <span class="text-[15px] font-bold" :class="tone(macro.hxcChangePct)">
                  金龙 {{ signed(macro.hxcChangePct, "%") }}
                </span>
                <span
                  class="text-[13px] font-semibold"
                  :class="tone(macro.hstechChangePct)"
                >
                  恒科 {{ signed(macro.hstechChangePct, "%") }}
                </span>
              </div>
            </div>

            <div class="bento-inner flex flex-col justify-between gap-1.5">
              <span class="metric-label">费城半导体 ^SOX</span>
              <span
                class="metric-value num"
                :class="tone(macro.soxChangePct)"
              >
                {{ signed(macro.soxChangePct, "%") }}
              </span>
              <span class="muted-text text-[11px]">全球算力/芯片风向标</span>
            </div>
          </div>
        </div>
      </template>
    </section>

    <!-- 顶部 2：美股 9 大科技映射标杆条 -->
    <section class="bento-card">
      <div class="row justify-between mb-3">
        <div class="row">
          <Cpu :size="18" class="brand-text" />
          <h3 class="m-0 text-[15px] font-bold">美股 9 大科技映射标杆条</h3>
          <span class="muted-text"
            >单日 |涨跌幅| ≥ 3% 自动高亮，点击映射板块直达催化流</span
          >
        </div>
      </div>

      <NEmpty
        v-if="!macro?.usTechBenchmarks?.length"
        description="暂无美股科技标杆隔夜行情"
        size="small"
      />

      <div
        v-else
        class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5"
      >
        <div
          v-for="item in macro.usTechBenchmarks"
          :key="item.symbol"
          class="bento-inner flex flex-col gap-2"
          :class="{
            'border-[var(--red)] bg-[var(--red-soft)]':
              (item.highlight || Math.abs(Number(item.changePct ?? 0)) >= 3) &&
              Number(item.changePct ?? 0) > 0,
            'border-[var(--green)] bg-[var(--green-soft)]':
              (item.highlight || Math.abs(Number(item.changePct ?? 0)) >= 3) &&
              Number(item.changePct ?? 0) < 0,
          }"
        >
          <div class="row justify-between">
            <div>
              <span class="font-bold text-[14px]">{{ item.symbol }}</span>
              <span class="muted-text ml-1.5">{{ item.name }}</span>
            </div>
            <div class="row num">
              <span v-if="item.latestPrice" class="muted-text">{{
                item.latestPrice
              }}</span>
              <span
                class="font-bold text-[15px]"
                :class="tone(item.changePct)"
              >
                {{ signed(item.changePct, "%") }}
              </span>
            </div>
          </div>

          <div v-if="item.mappedSectors.length" class="row">
            <NButton
              v-for="sec in item.mappedSectors"
              :key="sec"
              size="tiny"
              secondary
              type="primary"
              @click="emit('jumpSector', sec)"
            >
              {{ sec }}
              <template #icon><ArrowUpRight :size="12" /></template>
            </NButton>
          </div>
        </div>
      </div>
    </section>

    <!-- 主体：内外盘商品涨价与去库雷达表（7 要素齐全） -->
    <section class="bento-card">
      <div class="row justify-between mb-3">
        <div class="row">
          <Coins :size="18" class="brand-text" />
          <h3 class="m-0 text-[15px] font-bold">内外盘商品涨价与去库雷达</h3>
          <NTag size="small" :bordered="false" class="num">
            共 {{ data?.total ?? 0 }} 品种
          </NTag>
        </div>
        <div class="row">
          <NButton size="small" :disabled="desk.busy" @click="exportExcel">
            <template #icon><Download :size="14" /></template>
            导出 Excel
          </NButton>
          <NButton
            size="small"
            type="primary"
            :loading="refreshing"
            :disabled="desk.busy || refreshing"
            @click="emit('refreshRadar')"
          >
            <template #icon><RefreshCw :size="14" /></template>
            {{ refreshing ? "雷达刷新中…" : "一键刷新雷达" }}
          </NButton>
        </div>
      </div>

      <!-- 筛选栏 -->
      <form class="row mb-4" @submit.prevent="search">
        <NInput
          v-model:value="draft.keyword"
          placeholder="搜索品种名 / 关联板块"
          clearable
          size="small"
          style="width: 200px"
          :input-props="{ 'aria-label': '商品关键字' }"
        >
          <template #prefix><SearchIcon :size="14" class="muted-text" /></template>
        </NInput>

        <NSelect
          :value="draft.resonanceLevels || null"
          :options="resonanceOptions"
          placeholder="共振等级"
          clearable
          size="small"
          style="width: 145px"
          @update:value="(v: string | null) => (draft.resonanceLevels = v ?? '')"
        />

        <NSelect
          :value="draft.marketSources || null"
          :options="sourceOptions"
          placeholder="市场来源"
          clearable
          size="small"
          style="width: 150px"
          @update:value="(v: string | null) => (draft.marketSources = v ?? '')"
        />

        <div class="row">
          <NSwitch
            :value="draft.holdingOnly === '1'"
            size="small"
            @update:value="
              (v: boolean) => {
                draft.holdingOnly = v ? '1' : '';
                search();
              }
            "
          />
          <span class="text-[13px]">仅看持仓相关</span>
        </div>

        <NButton attr-type="submit" size="small" type="primary">查询</NButton>
        <NButton size="small" @click="reset">
          <template #icon><RotateCcw :size="13" /></template>
          重置
        </NButton>
      </form>

      <State :loading="loading && !data" :error="error" :retry="retry" />

      <template v-if="data">
        <NEmpty
          v-if="!sortedItems.length"
          description="今日内外盘大宗商品整体平稳，暂无触发涨价或去库共振的异动品种"
        />
        <template v-else>
          <!-- 桌面 NDataTable -->
          <div class="desktop-only">
            <NDataTable
              :columns="columns"
              :data="sortedItems"
              :row-key="(row: RadarCommoditySignalDto) => row.id"
              :scroll-x="1120"
              size="small"
              striped
            />
          </div>

          <!-- 手机结构化卡片 -->
          <div class="mobile-only flex flex-col gap-3">
            <article
              v-for="item in sortedItems"
              :key="'m-' + item.id"
              class="bento-inner flex flex-col gap-2"
            >
              <div class="row justify-between">
                <div class="row">
                  <NTag
                    size="tiny"
                    :type="resonanceTagType(item.resonanceLevel)"
                    :bordered="false"
                  >
                    {{ item.resonanceLabel || cn(item.resonanceLevel) }}
                  </NTag>
                  <span class="font-bold">{{ item.name }}</span>
                  <NTag
                    v-if="item.holdingRelated"
                    size="tiny"
                    type="info"
                    :bordered="false"
                  >
                    持仓相关
                  </NTag>
                </div>
                <span class="muted-text text-[12px]">
                  {{ item.marketSourceLabel || cn(item.marketSource) }}
                </span>
              </div>

              <div class="grid grid-cols-3 gap-2 num">
                <div>
                  <span class="metric-label">最新价</span>
                  <span class="font-bold">{{ item.latestPrice ?? "—" }}</span>
                </div>
                <div>
                  <span class="metric-label">当日 / 5 日</span>
                  <span class="font-bold" :class="tone(item.change1dPct)">
                    {{ signed(item.change1dPct, "%") }}
                  </span>
                  <span class="muted-text ml-1">
                    / {{ signed(item.change5dPct, "%") }}
                  </span>
                </div>
                <div>
                  <span class="metric-label">仓单 5 日 / 基差</span>
                  <span class="font-semibold">
                    {{ signed(item.receipt5dChangePct, "%") }}
                  </span>
                  <span class="muted-text ml-1">
                    {{ item.basisLabel || cn(item.basisStatus) }}
                  </span>
                </div>
              </div>

              <div
                v-if="item.benefitSectors.length || item.pressureSectors.length"
                class="row"
              >
                <NButton
                  v-for="sec in item.benefitSectors"
                  :key="sec"
                  size="tiny"
                  secondary
                  type="success"
                  @click="emit('jumpSector', sec)"
                >
                  受益·{{ sec }}
                </NButton>
                <NTag
                  v-for="sec in item.pressureSectors"
                  :key="sec"
                  size="tiny"
                  type="warning"
                  :bordered="false"
                >
                  承压·{{ sec }}
                </NTag>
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
  </div>
</template>
