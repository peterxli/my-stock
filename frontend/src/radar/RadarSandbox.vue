<script setup lang="ts">
import { ref, computed, h, onScopeDispose } from "vue";
import {
  NButton,
  NInput,
  NSwitch,
  NTag,
  NAlert,
  NProgress,
  NDataTable,
  NDatePicker,
  NDrawer,
  NDrawerContent,
  NModal,
  NEmpty,
  type DataTableColumns,
} from "naive-ui";
import {
  FlaskConical,
  Sparkles,
  Download,
  Trash2,
  Eye,
  Search as SearchIcon,
  RotateCcw,
  Cpu,
  Clock,
} from "@lucide/vue";
import { radarApi, useDesk, download } from "../api";
import { listing } from "../list";
import { checkSandboxInput } from "../rules";
import {
  cn,
  tone,
  signed,
  crowdingTagType,
  timestamp,
} from "../labels";
import type { RadarSandboxRecordDto } from "../contract";
import State from "../State.vue";
import Pager from "../Pager.vue";
import RadarConductionCard from "./RadarConductionCard.vue";

const desk = useDesk();

const inputText = ref("");
const onlyAllowedBoards = ref(true);
const foldRiskStocks = ref(true);
const inputError = ref("");
const analyzing = ref(false);
const stepIndex = ref(0);
const analyzeError = ref("");
const showFallbackBtn = ref(false);
const latestResult = ref<RadarSandboxRecordDto | null>(null);

const steps = [
  "1. 解析翻译事件",
  "2. 双向拆解产业链",
  "3. 锚定真实同花顺板块",
  "4. 执行 6 维度核心股体检",
];

let stepTimer: number | undefined;
onScopeDispose(() => {
  if (stepTimer) clearInterval(stepTimer);
});

const charCount = computed(() => inputText.value.trim().length);

async function runAnalyze(forceLocalFallback = false) {
  if (analyzing.value) return;
  const err = checkSandboxInput(inputText.value);
  inputError.value = err ?? "";
  if (err) return;

  analyzing.value = true;
  analyzeError.value = "";
  stepIndex.value = 1;
  stepTimer = window.setInterval(() => {
    if (stepIndex.value < 4) stepIndex.value++;
  }, 600);

  try {
    const res = await radarApi.analyzeSandbox({
      inputText: inputText.value.trim(),
      onlyAllowedBoards: onlyAllowedBoards.value,
      foldRiskStocks: foldRiskStocks.value,
      forceLocalFallback,
    });
    latestResult.value = res;
    showFallbackBtn.value = res.llmDegraded;
    desk.tell(
      res.llmDegraded
        ? "自建大模型暂未连通，已自动切换为本地关键词板块映射与 6 维度体检引擎"
        : `推演完成！已锚定 ${res.anchoredSectors.length} 个真实板块，筛出 ${res.coreCandidates.length} 只低位健康核心股（已自动折叠 ${res.riskFoldedCount} 只高位/暗雷风险股）`,
    );
    history.retry();
  } catch (e) {
    analyzeError.value = (e as Error).message || "沙盘推演失败，请重试";
    showFallbackBtn.value = true;
  } finally {
    if (stepTimer) clearInterval(stepTimer);
    stepIndex.value = 0;
    analyzing.value = false;
  }
}

// 历史推演台账
const history = listing<RadarSandboxRecordDto>(
  { startDate: "", endDate: "", keyword: "" },
  (q) =>
    radarApi.listSandboxHistory({
      ...q,
      page: Number(q.page),
      pageSize: Number(q.pageSize) as 50 | 200,
    }),
);

function exportExcel() {
  desk.act(async () => {
    const blob = await radarApi.exportSandboxHistory(history.query.value);
    return download(blob, "沙盘推演复盘台账");
  });
}

// 快照查看抽屉
const snapshotDrawer = ref(false);
const snapshot = ref<RadarSandboxRecordDto | null>(null);
const snapshotLoading = ref(false);
const snapshotError = ref("");
const activeSnapshotId = ref<number | null>(null);

async function openSnapshot(rec: RadarSandboxRecordDto) {
  activeSnapshotId.value = rec.id;
  snapshot.value = rec;
  snapshotDrawer.value = true;
  snapshotLoading.value = true;
  snapshotError.value = "";
  try {
    snapshot.value = await radarApi.getSandboxDetail(rec.id);
  } catch (e) {
    snapshotError.value = (e as Error).message || "加载推演快照失败";
  } finally {
    snapshotLoading.value = false;
  }
}

// 删除二次确认弹窗
const deleteTarget = ref<RadarSandboxRecordDto | null>(null);

function confirmDelete() {
  const target = deleteTarget.value;
  if (!target) return;
  deleteTarget.value = null;
  desk.act(async () => {
    await radarApi.deleteSandboxRun(target.id);
    if (latestResult.value?.id === target.id) latestResult.value = null;
    history.retry();
    return "已删除该条推演记录";
  });
}

function renderReturnCell(
  days: number,
  sectorVal?: string | null,
  top3Val?: string | null,
) {
  if (sectorVal == null && top3Val == null) {
    return h(
      NTag,
      { size: "tiny", bordered: false },
      { default: () => `待满 ${days} 日` },
    );
  }
  return h("div", { class: "flex flex-col text-[12px] num" }, [
    h(
      "span",
      { class: ["font-semibold", tone(sectorVal)] },
      `板 ${signed(sectorVal, "%")}`,
    ),
    h(
      "span",
      { class: tone(top3Val) },
      `股 ${signed(top3Val, "%")}`,
    ),
  ]);
}

const columns = computed<DataTableColumns<RadarSandboxRecordDto>>(() => [
  {
    title: "推演时间",
    key: "createdAt",
    width: 148,
    fixed: "left",
    render: (row) =>
      h("div", { class: "flex flex-col num" }, [
        h("span", { class: "font-semibold" }, row.createdTradeDate),
        h(
          "span",
          { class: "muted-text text-[11px]" },
          timestamp(row.createdAt),
        ),
      ]),
  },
  {
    title: "输入摘要与锚定板块",
    key: "inputPreview",
    minWidth: 240,
    render: (row) =>
      h("div", { class: "flex flex-col gap-1" }, [
        h("span", { class: "font-medium leading-snug" }, row.inputPreview),
        h("div", { class: "flex flex-wrap gap-1" }, [
          ...row.anchoredSectors.map((s) =>
            h(
              NTag,
              { size: "tiny", type: "info", bordered: false },
              { default: () => s },
            ),
          ),
          h(
            NTag,
            {
              size: "tiny",
              type: crowdingTagType(row.crowdingStage),
              bordered: false,
            },
            { default: () => row.crowdingLabel || cn(row.crowdingStage) },
          ),
        ]),
      ]),
  },
  {
    title: "核心股 Top3",
    key: "top3Stocks",
    width: 150,
    render: (row) =>
      row.top3Stocks.length
        ? h("span", { class: "text-[12px]" }, row.top3Stocks.join("、"))
        : h("span", { class: "muted-text" }, "—"),
  },
  {
    title: "1 日复盘",
    key: "ret1d",
    width: 98,
    render: (row) => renderReturnCell(1, row.ret1dSector, row.ret1dTop3),
  },
  {
    title: "3 日复盘",
    key: "ret3d",
    width: 98,
    render: (row) => renderReturnCell(3, row.ret3dSector, row.ret3dTop3),
  },
  {
    title: "5 日复盘",
    key: "ret5d",
    width: 98,
    render: (row) => renderReturnCell(5, row.ret5dSector, row.ret5dTop3),
  },
  {
    title: "10 日复盘",
    key: "ret10d",
    width: 102,
    render: (row) => renderReturnCell(10, row.ret10dSector, row.ret10dTop3),
  },
  {
    title: "操作",
    key: "actions",
    width: 148,
    fixed: "right",
    render: (row) =>
      h("div", { class: "flex items-center gap-1.5" }, [
        h(
          NButton,
          {
            size: "tiny",
            secondary: true,
            type: "primary",
            onClick: () => openSnapshot(row),
          },
          {
            icon: () => h(Eye, { size: 12 }),
            default: () => "快照",
          },
        ),
        h(
          NButton,
          {
            size: "tiny",
            quaternary: true,
            type: "error",
            onClick: () => (deleteTarget.value = row),
          },
          {
            icon: () => h(Trash2, { size: 12 }),
            default: () => "删除",
          },
        ),
      ]),
  },
]);
</script>

<template>
  <div class="flex flex-col gap-4">
    <!-- 上部：实时推演输入区 -->
    <section class="bento-card">
      <div class="row justify-between mb-3">
        <div class="row">
          <FlaskConical :size="18" class="brand-text" />
          <h3 class="m-0 text-[15px] font-bold">交互式《投研推演沙盘》</h3>
          <span class="muted-text"
            >粘贴中英文新闻、SEC 8-K 公告或输入大白话想法，零幻觉锚定真实板块与低位核心股</span
          >
        </div>
        <span
          class="muted-text num"
          :class="{ up: charCount > 3000 }"
        >
          {{ charCount }} / 3000 字
        </span>
      </div>

      <div class="field-item" :class="{ invalid: inputError }">
        <NInput
          v-model:value="inputText"
          type="textarea"
          :rows="4"
          :disabled="analyzing"
          placeholder="例如：氧化铝价格大涨且仓库去库利好谁、利空谁？或粘贴英文 SEC 8-K 算力扩建公告原文（10–3000 字）…"
          :status="inputError ? 'error' : undefined"
          :input-props="{ 'aria-label': '新闻文本或大白话想法' }"
          @update:value="inputError = ''"
        />
        <span v-if="inputError" class="field-error" role="alert">{{
          inputError
        }}</span>
      </div>

      <div class="row justify-between mt-3">
        <div class="row">
          <div class="row">
            <NSwitch
              v-model:value="onlyAllowedBoards"
              size="small"
              :disabled="analyzing"
            />
            <span class="text-[13px]">仅展示已开启板块权限标的</span>
          </div>
          <div class="row ml-2">
            <NSwitch
              v-model:value="foldRiskStocks"
              size="small"
              :disabled="analyzing"
            />
            <span class="text-[13px]">强制折叠高位爆炒与解禁暗雷票</span>
          </div>
        </div>

        <div class="row">
          <NButton
            v-if="showFallbackBtn"
            size="small"
            secondary
            type="warning"
            :disabled="analyzing"
            @click="runAnalyze(true)"
          >
            <template #icon><Cpu :size="14" /></template>
            按本地关键词匹配板块
          </NButton>
          <NButton
            type="primary"
            :loading="analyzing"
            :disabled="analyzing"
            @click="runAnalyze(false)"
          >
            <template #icon><Sparkles :size="15" /></template>
            {{ analyzing ? "推演进行中…" : "开始实时推演" }}
          </NButton>
        </div>
      </div>

      <!-- 分段进度条 -->
      <div v-if="analyzing" class="bento-inner mt-3" role="status">
        <div class="row justify-between mb-2">
          <span class="font-semibold text-[13px]">{{
            steps[Math.max(0, stepIndex - 1)]
          }}</span>
          <span class="muted-text num">{{ stepIndex * 25 }}%</span>
        </div>
        <NProgress
          type="line"
          :percentage="stepIndex * 25"
          :show-indicator="false"
          processing
        />
        <div class="row mt-2">
          <NTag
            v-for="(s, idx) in steps"
            :key="s"
            size="tiny"
            :type="idx + 1 <= stepIndex ? 'primary' : 'default'"
            :bordered="false"
          >
            {{ s }}
          </NTag>
        </div>
      </div>

      <!-- 错误提示与本地降级入口 -->
      <NAlert v-if="analyzeError" type="warning" class="mt-3" role="alert">
        <div class="row justify-between">
          <span>{{ analyzeError }}</span>
          <NButton
            size="tiny"
            type="warning"
            secondary
            :disabled="analyzing"
            @click="runAnalyze(true)"
          >
            按本地关键词匹配板块
          </NButton>
        </div>
      </NAlert>
    </section>

    <!-- 实时推演结果区（复用双向传导卡） -->
    <RadarConductionCard
      v-if="latestResult"
      :zh-title="latestResult.zhTitle"
      :plain-essence="latestResult.plainEssence"
      :benefit-chain="latestResult.benefitChain"
      :pressure-chain="latestResult.pressureChain"
      :anchored-sectors="latestResult.anchoredSectors"
      :crowding-stage="latestResult.crowdingStage"
      :crowding-label="latestResult.crowdingLabel"
      :benchmark-leaders="latestResult.benchmarkLeaders"
      :core-candidates="latestResult.coreCandidates"
      :risk-folded-candidates="latestResult.riskFoldedCandidates"
      :risk-folded-count="latestResult.riskFoldedCount"
      :llm-degraded="latestResult.llmDegraded"
      :hide-unallowed="latestResult.onlyAllowedBoards"
    />

    <!-- 下部：历史推演记录与 1/3/5/10 日事后复盘台账 -->
    <section class="bento-card">
      <div class="row justify-between mb-3">
        <div class="row">
          <Clock :size="18" class="brand-text" />
          <h3 class="m-0 text-[15px] font-bold">
            历史推演记录与 1/3/5/10 日事后涨跌复盘台账
          </h3>
          <NTag size="small" :bordered="false" class="num">
            共 {{ history.data.value?.total ?? 0 }} 条
          </NTag>
        </div>

        <NButton size="small" :disabled="desk.busy" @click="exportExcel">
          <template #icon><Download :size="14" /></template>
          导出 Excel
        </NButton>
      </div>

      <form class="row mb-4" @submit.prevent="history.search">
        <NDatePicker
          type="date"
          size="small"
          clearable
          value-format="yyyy-MM-dd"
          :formatted-value="history.draft.value.startDate || null"
          placeholder="开始日期"
          style="width: 140px"
          @update:formatted-value="
            (v: string | null) => (history.draft.value.startDate = v ?? '')
          "
        />
        <NDatePicker
          type="date"
          size="small"
          clearable
          value-format="yyyy-MM-dd"
          :formatted-value="history.draft.value.endDate || null"
          placeholder="结束日期"
          style="width: 140px"
          @update:formatted-value="
            (v: string | null) => (history.draft.value.endDate = v ?? '')
          "
        />
        <NInput
          v-model:value="history.draft.value.keyword"
          placeholder="搜索历史推演摘要 / 板块"
          clearable
          size="small"
          style="width: 210px"
          :input-props="{ 'aria-label': '沙盘历史关键字' }"
        >
          <template #prefix><SearchIcon :size="14" class="muted-text" /></template>
        </NInput>
        <NButton attr-type="submit" size="small" type="primary">查询</NButton>
        <NButton size="small" @click="history.reset">
          <template #icon><RotateCcw :size="13" /></template>
          重置
        </NButton>
      </form>

      <State
        :loading="history.loading.value && !history.data.value"
        :error="history.error.value"
        :retry="history.retry"
      />

      <template v-if="history.data.value">
        <NEmpty
          v-if="!history.data.value.items.length"
          description="还没有保存过推演记录 / 在上方粘贴一段新闻或输入一句大白话试试，系统会自动帮你锚定真实受益股并追踪事后涨跌"
        />

        <template v-else>
          <div class="desktop-only">
            <NDataTable
              :columns="columns"
              :data="history.data.value.items"
              :row-key="(row: RadarSandboxRecordDto) => row.id"
              :scroll-x="1040"
              size="small"
              striped
            />
          </div>

          <div class="mobile-only flex flex-col gap-3">
            <article
              v-for="rec in history.data.value.items"
              :key="'mrec-' + rec.id"
              class="bento-inner flex flex-col gap-2"
            >
              <div class="row justify-between">
                <span class="font-bold num">{{ rec.createdTradeDate }}</span>
                <NTag
                  size="tiny"
                  :type="crowdingTagType(rec.crowdingStage)"
                  :bordered="false"
                >
                  {{ rec.crowdingLabel || cn(rec.crowdingStage) }}
                </NTag>
              </div>
              <div class="font-medium text-[13px]">{{ rec.inputPreview }}</div>
              <div class="row">
                <NTag
                  v-for="s in rec.anchoredSectors"
                  :key="s"
                  size="tiny"
                  type="info"
                  :bordered="false"
                >
                  {{ s }}
                </NTag>
              </div>
              <div class="grid grid-cols-4 gap-1.5 text-[11px] num">
                <div
                  v-for="[d, secV, topV] in [
                    [1, rec.ret1dSector, rec.ret1dTop3],
                    [3, rec.ret3dSector, rec.ret3dTop3],
                    [5, rec.ret5dSector, rec.ret5dTop3],
                    [10, rec.ret10dSector, rec.ret10dTop3],
                  ] as const"
                  :key="d"
                  class="p-1.5 rounded bg-[var(--paper)] border border-[var(--line)]"
                >
                  <div class="muted-text">{{ d }} 日</div>
                  <template v-if="secV == null && topV == null">
                    <span class="muted-text">待满 {{ d }} 日</span>
                  </template>
                  <template v-else>
                    <div :class="tone(secV)">板 {{ signed(secV, "%") }}</div>
                    <div :class="tone(topV)">股 {{ signed(topV, "%") }}</div>
                  </template>
                </div>
              </div>
              <div class="row justify-end pt-2 border-t border-[var(--line)]">
                <NButton
                  size="tiny"
                  secondary
                  type="primary"
                  @click="openSnapshot(rec)"
                >
                  <template #icon><Eye :size="12" /></template>
                  查看快照
                </NButton>
                <NButton
                  size="tiny"
                  quaternary
                  type="error"
                  @click="deleteTarget = rec"
                >
                  <template #icon><Trash2 :size="12" /></template>
                  删除
                </NButton>
              </div>
            </article>
          </div>
        </template>

        <Pager
          v-model:page="history.page.value"
          v-model:size="history.size.value"
          :pages="history.pages.value"
          :total="history.data.value.total"
        />
      </template>
    </section>

    <!-- 历史推演快照抽屉 -->
    <NDrawer
      v-model:show="snapshotDrawer"
      :width="'min(880px, 100vw)'"
      placement="right"
    >
      <NDrawerContent title="历史推演完整快照" closable>
        <State
          :loading="snapshotLoading"
          :error="snapshotError"
          :retry="() => snapshot && openSnapshot(snapshot)"
        />
        <RadarConductionCard
          v-if="snapshot && !snapshotLoading"
          :zh-title="snapshot.zhTitle"
          :original-snippet="snapshot.inputText"
          :published-at="timestamp(snapshot.createdAt)"
          :plain-essence="snapshot.plainEssence"
          :benefit-chain="snapshot.benefitChain"
          :pressure-chain="snapshot.pressureChain"
          :anchored-sectors="snapshot.anchoredSectors"
          :crowding-stage="snapshot.crowdingStage"
          :crowding-label="snapshot.crowdingLabel"
          :benchmark-leaders="snapshot.benchmarkLeaders"
          :core-candidates="snapshot.coreCandidates"
          :risk-folded-candidates="snapshot.riskFoldedCandidates"
          :risk-folded-count="snapshot.riskFoldedCount"
          :llm-degraded="snapshot.llmDegraded"
          :hide-unallowed="snapshot.onlyAllowedBoards"
        />
      </NDrawerContent>
    </NDrawer>

    <!-- 删除推演记录二次确认弹窗 -->
    <NModal
      :show="Boolean(deleteTarget)"
      preset="dialog"
      type="warning"
      title="删除推演记录确认"
      positive-text="确认删除"
      negative-text="取消"
      @positive-click="confirmDelete"
      @negative-click="deleteTarget = null"
      @close="deleteTarget = null"
    >
      <p v-if="deleteTarget" class="m-0 leading-relaxed">
        确定删除 {{ deleteTarget.createdTradeDate }} 的这条沙盘推演记录？删除后不可恢复。
      </p>
    </NModal>
  </div>
</template>
