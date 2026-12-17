<script setup lang="ts">
import { ref, computed, watch, h } from "vue";
import {
  NButton,
  NInput,
  NSelect,
  NSwitch,
  NTag,
  NDataTable,
  NDatePicker,
  NProgress,
  NDrawer,
  NDrawerContent,
  NEmpty,
  type DataTableColumns,
} from "naive-ui";
import {
  Flame,
  Sprout,
  AlertTriangle,
  Sparkles,
  Download,
  Bookmark,
  BookmarkCheck,
  Eye,
  Search as SearchIcon,
  RotateCcw,
  Radio,
  X,
} from "@lucide/vue";
import { radarApi, resource, useDesk, date, download } from "../api";
import { listing } from "../list";
import {
  cn,
  tone,
  signed,
  crowdingStages,
  eventTiers,
  eventSources,
  crowdingTagType,
  radarPushLabel,
  timestamp,
} from "../labels";
import type {
  RadarEventSummaryDto,
  RadarEventDetailDto,
} from "../contract";
import State from "../State.vue";
import Pager from "../Pager.vue";
import RadarConductionCard from "./RadarConductionCard.vue";

const props = defineProps<{
  initialSector?: string;
}>();

const emit = defineEmits<{
  clearInitialSector: [];
}>();

const desk = useDesk();
const windowDays = ref<120 | 250>(120);

const crowdingRes = resource(() =>
  radarApi.listSectorCrowding({ windowDays: windowDays.value }),
);

const list = listing<RadarEventSummaryDto>(
  {
    startDate: date(-2),
    endDate: date(),
    keyword: "",
    tiers: "",
    sourceTypes: "",
    crowdingStages: "",
    sectorName: props.initialSector || "",
    holdingOnly: "",
    bookmarkedOnly: "",
  },
  ({ holdingOnly, bookmarkedOnly, ...q }) =>
    radarApi.listEvents({
      ...q,
      holdingOnly: holdingOnly === "1" ? true : undefined,
      bookmarkedOnly: bookmarkedOnly === "1" ? true : undefined,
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
  () => props.initialSector,
  (sec) => {
    if (sec && sec !== draft.value.sectorName) {
      draft.value.sectorName = sec;
      search();
    }
  },
);

function selectSector(sectorName: string) {
  if (draft.value.sectorName === sectorName) {
    draft.value.sectorName = "";
    emit("clearInitialSector");
  } else {
    draft.value.sectorName = sectorName;
  }
  search();
}

function clearSectorFilter() {
  draft.value.sectorName = "";
  emit("clearInitialSector");
  search();
}

const tierOptions = Object.entries(eventTiers).map(([value, label]) => ({
  value,
  label,
}));
const sourceTypeOptions = Object.entries(eventSources).map(
  ([value, label]) => ({ value, label }),
);
const crowdingOptions = Object.entries(crowdingStages).map(
  ([value, label]) => ({ value, label }),
);

function tierTagType(t: string) {
  if (t === "S") return "error";
  if (t === "A") return "warning";
  return "info";
}

function exportExcel() {
  desk.act(async () => {
    const { holdingOnly, bookmarkedOnly: _b, ...rest } = query.value;
    const blob = await radarApi.exportEvents({
      ...rest,
      holdingOnly: holdingOnly === "1" ? true : undefined,
    });
    return download(blob, "产业催化事件流");
  });
}

function toggleBookmark(ev: RadarEventSummaryDto) {
  desk.act(async () => {
    const next = !ev.bookmarked;
    await radarApi.toggleEventBookmark(ev.id, next);
    retry();
    if (detail.value?.id === ev.id) {
      detail.value = { ...detail.value, bookmarked: next };
    }
    return next ? "已收藏该催化事件" : "已取消收藏";
  });
}

// Drawer detail state
const drawerOpen = ref(false);
const activeEventId = ref<number | null>(null);
const hideUnallowed = ref(false);
const detail = ref<RadarEventDetailDto | null>(null);
const detailLoading = ref(false);
const detailError = ref("");

async function loadDetail(eventId: number, hide = hideUnallowed.value) {
  activeEventId.value = eventId;
  drawerOpen.value = true;
  detailLoading.value = true;
  detailError.value = "";
  try {
    detail.value = await radarApi.getEventDetail(eventId, hide);
  } catch (e) {
    detailError.value = (e as Error).message || "加载催化详情失败";
  } finally {
    detailLoading.value = false;
  }
}

watch(hideUnallowed, (val) => {
  if (drawerOpen.value && activeEventId.value != null) {
    void loadDetail(activeEventId.value, val);
  }
});

const columns = computed<DataTableColumns<RadarEventSummaryDto>>(() => [
  {
    title: "时间 / 等级",
    key: "publishedAt",
    width: 148,
    fixed: "left",
    render: (row) =>
      h("div", { class: "flex flex-col gap-1" }, [
        h("div", { class: "flex items-center gap-1.5" }, [
          h(
            NTag,
            { size: "tiny", type: tierTagType(row.tier), bordered: false },
            { default: () => eventTiers[row.tier] || row.tier },
          ),
          row.holdingRelated
            ? h(
                NTag,
                { size: "tiny", type: "info", bordered: false },
                { default: () => "持仓相关" },
              )
            : null,
        ]),
        h("span", { class: "muted-text num text-[11px]" }, timestamp(row.publishedAt)),
      ]),
  },
  {
    title: "催化事件（白话直译）",
    key: "zhTitle",
    minWidth: 260,
    render: (row) =>
      h("div", { class: "flex flex-col gap-1" }, [
        h("span", { class: "font-semibold leading-snug" }, row.zhTitle),
        h("div", { class: "flex items-center gap-2 flex-wrap muted-text text-[11px]" }, [
          h("span", row.sourceTypeLabel || cn(row.sourceType)),
          row.sourceName ? h("span", row.sourceName) : null,
          row.llmDegraded
            ? h(
                NTag,
                { size: "tiny", type: "warning", bordered: false },
                { default: () => "规则引擎生成" },
              )
            : null,
        ]),
      ]),
  },
  {
    title: "锚定板块",
    key: "anchoredSectors",
    width: 170,
    render: (row) =>
      h(
        "div",
        { class: "flex flex-wrap gap-1" },
        row.anchoredSectors.map((sec) =>
          h(
            NTag,
            { size: "tiny", type: "info", bordered: false },
            { default: () => sec },
          ),
        ),
      ),
  },
  {
    title: "拥挤度阶段",
    key: "crowdingStage",
    width: 155,
    render: (row) =>
      h(
        NTag,
        {
          size: "small",
          type: crowdingTagType(row.crowdingStage),
          bordered: false,
        },
        { default: () => row.crowdingLabel || cn(row.crowdingStage) },
      ),
  },
  {
    title: "推送状态",
    key: "pushStatus",
    width: 118,
    render: (row) =>
      h("span", { class: "muted-text text-[12px]" }, radarPushLabel(row.pushStatus)),
  },
  {
    title: "操作",
    key: "actions",
    width: 165,
    fixed: "right",
    render: (row) =>
      h("div", { class: "flex items-center gap-1.5" }, [
        h(
          NButton,
          {
            size: "tiny",
            type: "primary",
            secondary: true,
            onClick: () => loadDetail(row.id),
          },
          {
            icon: () => h(Eye, { size: 12 }),
            default: () => "传导卡",
          },
        ),
        h(
          NButton,
          {
            size: "tiny",
            quaternary: true,
            type: row.bookmarked ? "warning" : "default",
            "aria-label": row.bookmarked ? "取消收藏" : "收藏复盘",
            onClick: () => toggleBookmark(row),
          },
          {
            icon: () =>
              h(row.bookmarked ? BookmarkCheck : Bookmark, { size: 14 }),
          },
        ),
      ]),
  },
]);
</script>

<template>
  <div class="flex flex-col gap-4">
    <!-- 上部：当日热门风口拥挤度周期榜单 -->
    <section class="bento-card">
      <div class="row justify-between mb-3">
        <div class="row">
          <Flame :size="18" class="up" />
          <h3 class="m-0 text-[15px] font-bold">当日热门风口拥挤度周期榜单</h3>
          <span class="muted-text"
            >点击风口卡片可联动筛选下方催化事件流</span
          >
        </div>
        <div class="row">
          <NButton
            size="tiny"
            :type="windowDays === 120 ? 'primary' : 'default'"
            :secondary="windowDays !== 120"
            @click="windowDays = 120"
          >
            120 日分位
          </NButton>
          <NButton
            size="tiny"
            :type="windowDays === 250 ? 'primary' : 'default'"
            :secondary="windowDays !== 250"
            @click="windowDays = 250"
          >
            250 日分位
          </NButton>
        </div>
      </div>

      <State
        :loading="crowdingRes.loading.value && !crowdingRes.data.value"
        :error="crowdingRes.error.value"
        :retry="crowdingRes.retry"
      />

      <template v-if="crowdingRes.data.value">
        <NEmpty
          v-if="!crowdingRes.data.value.items.length"
          description="暂无板块拥挤度数据"
          size="small"
        />
        <div
          v-else
          class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-3"
        >
          <div
            v-for="sec in crowdingRes.data.value.items"
            :key="sec.sectorCode"
            class="bento-inner flex flex-col gap-2 cursor-pointer transition-colors"
            :class="{
              'border-[var(--brand)] ring-1 ring-[var(--brand)]':
                draft.sectorName === sec.sectorName,
            }"
            role="button"
            tabindex="0"
            @click="selectSector(sec.sectorName)"
            @keydown.enter.prevent="selectSector(sec.sectorName)"
          >
            <div class="row justify-between">
              <span class="font-bold text-[14px]">{{ sec.sectorName }}</span>
              <span
                class="font-bold text-[14px] num"
                :class="tone(sec.change1dPct)"
              >
                {{ signed(sec.change1dPct, "%") }}
              </span>
            </div>

            <div>
              <NTag
                size="tiny"
                :type="crowdingTagType(sec.crowdingStage)"
                :bordered="false"
              >
                <template #icon>
                  <Sprout v-if="sec.crowdingStage === 'LURKING'" :size="11" />
                  <Flame
                    v-else-if="sec.crowdingStage === 'MAIN_DIVERGENCE'"
                    :size="11"
                  />
                  <AlertTriangle
                    v-else-if="sec.crowdingStage === 'OVERHEATED'"
                    :size="11"
                  />
                  <Sparkles v-else :size="11" />
                </template>
                {{ sec.crowdingLabel || cn(sec.crowdingStage) }}
              </NTag>
            </div>

            <div class="flex flex-col gap-1 num text-[12px]">
              <div class="row justify-between muted-text">
                <span>成交占比 {{ sec.turnoverSharePct }}%</span>
                <span>
                  {{
                    sec.activePercentile != null
                      ? `分位 ${sec.activePercentile}%`
                      : "暂无分位"
                  }}
                </span>
              </div>
              <NProgress
                v-if="sec.activePercentile != null"
                type="line"
                :percentage="Math.min(100, Math.max(0, Number(sec.activePercentile)))"
                :show-indicator="false"
                :height="6"
                :status="
                  sec.crowdingStage === 'OVERHEATED'
                    ? 'error'
                    : sec.crowdingStage === 'LURKING'
                      ? 'success'
                      : 'warning'
                "
              />
            </div>

            <div class="row justify-between muted-text text-[11px] num">
              <span>催化事件 {{ sec.catalystCount }} 条</span>
              <span v-if="sec.volumeRatio5To20"
                >量比 {{ sec.volumeRatio5To20 }}x</span
              >
            </div>
          </div>
        </div>
      </template>
    </section>

    <!-- 中部：全渠道催化事件流（7 要素齐全） -->
    <section class="bento-card">
      <div class="row justify-between mb-3">
        <div class="row">
          <Radio :size="18" class="brand-text" />
          <h3 class="m-0 text-[15px] font-bold">全渠道催化事件流</h3>
          <NTag size="small" :bordered="false" class="num">
            共 {{ data?.total ?? 0 }} 条
          </NTag>
          <NTag
            v-if="draft.sectorName"
            size="small"
            type="primary"
            closable
            @close="clearSectorFilter"
          >
            已筛板块：{{ draft.sectorName }}
          </NTag>
        </div>

        <NButton size="small" :disabled="desk.busy" @click="exportExcel">
          <template #icon><Download :size="14" /></template>
          导出 Excel
        </NButton>
      </div>

      <!-- 筛选栏 -->
      <form class="row mb-4" @submit.prevent="search">
        <NDatePicker
          type="date"
          size="small"
          clearable
          value-format="yyyy-MM-dd"
          :formatted-value="draft.startDate || null"
          placeholder="开始日期"
          style="width: 140px"
          @update:formatted-value="(v: string | null) => (draft.startDate = v ?? '')"
        />
        <NDatePicker
          type="date"
          size="small"
          clearable
          value-format="yyyy-MM-dd"
          :formatted-value="draft.endDate || null"
          placeholder="结束日期"
          style="width: 140px"
          @update:formatted-value="(v: string | null) => (draft.endDate = v ?? '')"
        />
        <NInput
          v-model:value="draft.keyword"
          placeholder="关键字 / 板块 / 标的"
          clearable
          size="small"
          style="width: 185px"
          :input-props="{ 'aria-label': '催化关键字' }"
        >
          <template #prefix><SearchIcon :size="14" class="muted-text" /></template>
        </NInput>
        <NSelect
          :value="draft.tiers || null"
          :options="tierOptions"
          placeholder="事件等级"
          clearable
          size="small"
          style="width: 120px"
          @update:value="(v: string | null) => (draft.tiers = v ?? '')"
        />
        <NSelect
          :value="draft.sourceTypes || null"
          :options="sourceTypeOptions"
          placeholder="来源渠道"
          clearable
          size="small"
          style="width: 145px"
          @update:value="(v: string | null) => (draft.sourceTypes = v ?? '')"
        />
        <NSelect
          :value="draft.crowdingStages || null"
          :options="crowdingOptions"
          placeholder="拥挤度周期"
          clearable
          size="small"
          style="width: 165px"
          @update:value="(v: string | null) => (draft.crowdingStages = v ?? '')"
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
          <span class="text-[13px]">仅看持仓</span>
        </div>
        <div class="row">
          <NSwitch
            :value="draft.bookmarkedOnly === '1'"
            size="small"
            @update:value="
              (v: boolean) => {
                draft.bookmarkedOnly = v ? '1' : '';
                search();
              }
            "
          />
          <span class="text-[13px]">仅看收藏</span>
        </div>

        <NButton attr-type="submit" size="small" type="primary">查询</NButton>
        <NButton
          size="small"
          @click="
            reset();
            emit('clearInitialSector');
          "
        >
          <template #icon><RotateCcw :size="13" /></template>
          重置
        </NButton>
      </form>

      <State :loading="loading && !data" :error="error" :retry="retry" />

      <template v-if="data">
        <NEmpty
          v-if="!data.items.length"
          description="选定范围内暂无高价值催化事件 / 系统已自动过滤无关噪音，也可前往「投研推演沙盘」手动输入新闻推演"
        />

        <template v-else>
          <!-- 桌面表格 -->
          <div class="desktop-only">
            <NDataTable
              :columns="columns"
              :data="data.items"
              :row-key="(row: RadarEventSummaryDto) => row.id"
              :scroll-x="980"
              size="small"
              striped
            />
          </div>

          <!-- 手机结构化卡片 -->
          <div class="mobile-only flex flex-col gap-3">
            <article
              v-for="ev in data.items"
              :key="'mev-' + ev.id"
              class="bento-inner flex flex-col gap-2"
            >
              <div class="row justify-between">
                <div class="row">
                  <NTag
                    size="tiny"
                    :type="tierTagType(ev.tier)"
                    :bordered="false"
                  >
                    {{ eventTiers[ev.tier] || ev.tier }}
                  </NTag>
                  <NTag
                    size="tiny"
                    :type="crowdingTagType(ev.crowdingStage)"
                    :bordered="false"
                  >
                    {{ ev.crowdingLabel || cn(ev.crowdingStage) }}
                  </NTag>
                  <NTag
                    v-if="ev.holdingRelated"
                    size="tiny"
                    type="info"
                    :bordered="false"
                  >
                    持仓相关
                  </NTag>
                </div>
                <span class="muted-text num text-[11px]">{{
                  timestamp(ev.publishedAt)
                }}</span>
              </div>

              <div class="font-semibold leading-snug">{{ ev.zhTitle }}</div>

              <div class="row">
                <span class="muted-text text-[12px]">
                  {{ ev.sourceTypeLabel || cn(ev.sourceType) }}
                </span>
                <NTag
                  v-for="sec in ev.anchoredSectors"
                  :key="sec"
                  size="tiny"
                  type="info"
                  :bordered="false"
                >
                  {{ sec }}
                </NTag>
              </div>

              <div class="row justify-between pt-2 border-t border-[var(--line)]">
                <span class="muted-text text-[12px]">
                  {{ radarPushLabel(ev.pushStatus) }}
                </span>
                <div class="row">
                  <NButton
                    size="tiny"
                    quaternary
                    :type="ev.bookmarked ? 'warning' : 'default'"
                    @click="toggleBookmark(ev)"
                  >
                    <template #icon>
                      <BookmarkCheck v-if="ev.bookmarked" :size="13" />
                      <Bookmark v-else :size="13" />
                    </template>
                    {{ ev.bookmarked ? "已收藏" : "收藏" }}
                  </NButton>
                  <NButton
                    size="tiny"
                    type="primary"
                    secondary
                    @click="loadDetail(ev.id)"
                  >
                    <template #icon><Eye :size="13" /></template>
                    展开传导卡
                  </NButton>
                </div>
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

    <!-- 展开详情抽屉：零幻觉双向产业链传导与核心股卡片 -->
    <NDrawer
      v-model:show="drawerOpen"
      :width="'min(880px, 100vw)'"
      placement="right"
    >
      <NDrawerContent closable>
        <template #header>
          <div class="row">
            <span class="font-bold">零幻觉双向产业链传导与核心股卡片</span>
            <NTag
              v-if="detail"
              size="small"
              :type="tierTagType(detail.tier)"
              :bordered="false"
            >
              {{ eventTiers[detail.tier] || detail.tier }}
            </NTag>
          </div>
        </template>

        <State
          :loading="detailLoading"
          :error="detailError"
          :retry="() => activeEventId != null && loadDetail(activeEventId)"
        />

        <RadarConductionCard
          v-if="detail && !detailLoading"
          v-model:hide-unallowed="hideUnallowed"
          :zh-title="detail.zhTitle"
          :original-title="detail.originalTitle"
          :original-snippet="detail.originalSnippet"
          :source-name="detail.sourceName"
          :source-type-label="detail.sourceTypeLabel || cn(detail.sourceType)"
          :published-at="timestamp(detail.publishedAt)"
          :source-url="detail.sourceUrl"
          :plain-essence="detail.plainEssence"
          :benefit-chain="detail.benefitChain"
          :pressure-chain="detail.pressureChain"
          :anchored-sectors="detail.anchoredSectors"
          :crowding-stage="detail.crowdingStage"
          :crowding-label="detail.crowdingLabel"
          :benchmark-leaders="detail.benchmarkLeaders"
          :core-candidates="detail.coreCandidates"
          :risk-folded-candidates="detail.riskFoldedCandidates"
          :risk-folded-count="detail.riskFoldedCount"
          :llm-degraded="detail.llmDegraded"
        />

        <template #footer>
          <NButton size="small" @click="drawerOpen = false">
            <template #icon><X :size="14" /></template>
            关闭抽屉
          </NButton>
        </template>
      </NDrawerContent>
    </NDrawer>
  </div>
</template>
