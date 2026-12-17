<script setup lang="ts">
import { ref, watch } from "vue";
import { NTabs, NTabPane, NTag, NButton, NTooltip } from "naive-ui";
import {
  Radar,
  RefreshCw,
  Globe,
  Flame,
  FlaskConical,
  CheckCircle2,
  AlertTriangle,
  Clock,
} from "@lucide/vue";
import { radarApi, resource, useDesk, poll } from "../api";
import { cn, timestamp } from "../labels";
import State from "../State.vue";
import RadarMacroCommodities from "./RadarMacroCommodities.vue";
import RadarEventsCrowding from "./RadarEventsCrowding.vue";
import RadarSandbox from "./RadarSandbox.vue";

const desk = useDesk();
const activeTab = ref<"macro" | "events" | "sandbox">("macro");
const selectedSector = ref("");
const running = ref(false);

const {
  data: overview,
  loading,
  error,
  retry,
} = resource(() => radarApi.getOverview());

watch(
  () => overview.value?.latestRun?.status,
  (st) => {
    running.value = st === "RUNNING";
  },
);

poll(3000, async () => {
  if (!running.value) return;
  try {
    const r = await radarApi.getLatestRun();
    if (r && r.status !== "RUNNING") {
      running.value = false;
      retry();
      desk.tell(
        `产业雷达扫描 · ${cn(r.status)}（降噪 ${r.noiseReductionPct}% · 新增催化 ${r.eventsCreatedCount} 条）`,
      );
    }
  } catch {
    running.value = false;
  }
});

function triggerRefresh() {
  if (running.value) return;
  desk.act(async () => {
    const run = await radarApi.triggerRun({ mode: "FULL", useExternal: true });
    running.value = run.status === "RUNNING";
    retry();
    return `产业雷达任务 · ${cn(run.status)}`;
  });
}

function handleJumpSector(sector: string) {
  selectedSector.value = sector;
  activeTab.value = "events";
}

function healthTagType(status: string) {
  if (status === "UP") return "success";
  if (status === "DEGRADED") return "warning";
  return "default";
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <!-- 顶部雷达总控与数据源健康状态条 -->
    <section class="bento-card">
      <div class="row justify-between">
        <div class="row">
          <Radar :size="19" class="brand-text" />
          <span class="font-bold text-[15px]">全球视野 · 产业风口雷达总览</span>
          <template v-if="overview?.latestRun">
            <NTag
              size="small"
              :bordered="false"
              :type="
                overview.latestRun.status === 'SUCCESS'
                  ? 'success'
                  : overview.latestRun.status === 'RUNNING'
                    ? 'info'
                    : 'warning'
              "
            >
              {{ cn(overview.latestRun.mode) }} · {{ cn(overview.latestRun.status) }}
            </NTag>
            <span class="muted-text num">
              初筛降噪 {{ overview.latestRun.noiseReductionPct }}% · 催化
              {{ overview.latestRun.eventsCreatedCount }} 条
            </span>
            <span v-if="overview.latestRun.finishedAt" class="muted-text num">
              更新于 {{ timestamp(overview.latestRun.finishedAt) }}
            </span>
          </template>
          <span v-else class="muted-text">尚未执行过雷达扫描</span>
        </div>

        <NButton
          size="small"
          type="primary"
          :loading="running"
          :disabled="desk.busy || running"
          @click="triggerRefresh"
        >
          <template #icon><RefreshCw :size="14" /></template>
          {{ running ? "雷达扫描中…" : "立即刷新雷达" }}
        </NButton>
      </div>

      <!-- 多源健康灯 -->
      <div
        v-if="overview?.sourceHealth?.length"
        class="row mt-3 pt-3 border-t border-[var(--line)]"
      >
        <span class="muted-text text-[12px]">数据源健康：</span>
        <NTooltip
          v-for="src in overview.sourceHealth"
          :key="src.sourceKey"
          :disabled="!src.message"
        >
          <template #trigger>
            <NTag
              size="small"
              round
              :bordered="false"
              :type="healthTagType(src.status)"
            >
              <template #icon>
                <CheckCircle2 v-if="src.status === 'UP'" :size="12" />
                <AlertTriangle v-else-if="src.status === 'DEGRADED'" :size="12" />
                <Clock v-else :size="12" />
              </template>
              {{ src.displayName }} · {{ cn(src.status) }}
            </NTag>
          </template>
          {{ src.message }}
        </NTooltip>
      </div>
    </section>

    <State :loading="loading && !overview" :error="error" :retry="retry" />

    <!-- 三子页签 -->
    <NTabs v-model:value="activeTab" type="line" animated>
      <NTabPane name="macro">
        <template #tab>
          <span class="inline-flex items-center gap-1.5">
            <Globe :size="15" />
            全球风向与商品链
          </span>
        </template>
        <RadarMacroCommodities
          :macro="overview?.macro ?? null"
          :refreshing="running"
          @jump-sector="handleJumpSector"
          @refresh-radar="triggerRefresh"
        />
      </NTabPane>

      <NTabPane name="events">
        <template #tab>
          <span class="inline-flex items-center gap-1.5">
            <Flame :size="15" />
            风口榜单与催化流
          </span>
        </template>
        <RadarEventsCrowding
          :initial-sector="selectedSector"
          @clear-initial-sector="selectedSector = ''"
        />
      </NTabPane>

      <NTabPane name="sandbox">
        <template #tab>
          <span class="inline-flex items-center gap-1.5">
            <FlaskConical :size="15" />
            交互式《投研推演沙盘》
          </span>
        </template>
        <RadarSandbox />
      </NTabPane>
    </NTabs>
  </div>
</template>
