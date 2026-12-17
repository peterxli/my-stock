<script setup lang="ts">
import { computed, ref, reactive, watch, h, resolveComponent } from "vue";
import {
  NButton,
  NInput,
  NSelect,
  NDatePicker,
  NTag,
  NDataTable,
  NModal,
  NEmpty,
  type DataTableColumns,
} from "naive-ui";
import {
  BellRing,
  Download,
  RotateCcw,
  Search as SearchIcon,
  Eye,
  RefreshCw,
  VolumeX,
  Play,
  Pause,
} from "@lucide/vue";
import { api, resource, useDesk, poll, date, download } from "./api";
import {
  timestamp,
  cn,
  signals,
  pushes,
  levels,
  queues,
  queueLabel,
} from "./labels";
import type { AlertItemDto, SentinelControlRequest } from "./contract";
import { listing } from "./list";
import Sentinel from "./Sentinel.vue";
import Pager from "./Pager.vue";
import Filter from "./Filter.vue";
import State from "./State.vue";

const desk = useDesk();
const card = ref<AlertItemDto | null>(null);
const confirmDialog = ref<{
  title: string;
  body: string;
  onConfirm: () => void;
} | null>(null);

const status = resource(() => api("getSentinelStatus"));
const s = status.data;

watch(s, (val) => {
  if (val) desk.syncHeader(undefined, val);
});

const signalNames = reactive<Record<string, string>>({ ...signals });
const filters = computed(() => {
  const groups = new Map<string, string[]>();
  for (const [code, label] of Object.entries(signalNames)) {
    const codes = groups.get(label) ?? [];
    codes.push(code);
    groups.set(label, codes);
  }
  return {
    levels,
    signalTypes: Object.fromEntries(
      [...groups].map(([label, codes]) => [codes.join(","), label]),
    ),
    pushStatuses: pushes,
  };
});

const queueOptions = Object.entries(queues).map(([value, label]) => ({
  value,
  label,
}));

const {
  data,
  retry,
  loading,
  error,
  page,
  pages,
  size,
  draft,
  headers,
  query,
  search,
  reset,
  conflict,
} = listing<AlertItemDto>(
  {
    keyword: "",
    startDate: date(-6),
    endDate: date(),
    levels: "",
    signalTypes: "",
    pushStatuses: "",
    queueTypes: "",
  },
  (q) =>
    api("listAlerts", {
      ...q,
      page: Number(q.page),
      pageSize: Number(q.pageSize) as 50 | 200,
    }),
);

watch(data, (d) => {
  for (const a of d?.items ?? [])
    if (
      !Object.hasOwn(signalNames, a.signalType) &&
      /^[A-Z_0-9]+$/.test(a.signalType)
    )
      signalNames[a.signalType] = cn(a.signalType);
});

poll(30000, () => {
  if (!loading.value && !status.loading.value) {
    status.retry();
    retry();
  }
});

function executeControl(action: SentinelControlRequest["action"]) {
  desk.act(async () => {
    s.value = await api("controlSentinel", { body: { action } });
    retry();
    return s.value.statusText;
  });
}

function control(action: SentinelControlRequest["action"]) {
  if (action === "PAUSE") {
    executeControl(action);
    return;
  }
  confirmDialog.value = {
    title: "确认执行巡检操作",
    body: "巡检可能触发真实钉钉推送，确认继续？",
    onConfirm: () => {
      confirmDialog.value = null;
      executeControl(action);
    },
  };
}

function mute(code: string, muted: boolean, name?: string | null) {
  desk.act(async () => {
    await api("setDailyMute", { code, body: { muted } });
    status.retry();
    retry();
    return muted
      ? "已暂停「" + (name || code) + "」今日钉钉推送，次一交易日将自动恢复"
      : "已解除静默";
  });
}

function resend(alertId: number) {
  confirmDialog.value = {
    title: "确认重发钉钉卡片",
    body: "确认向钉钉群重发此卡片？",
    onConfirm: () => {
      confirmDialog.value = null;
      desk.act(async () => {
        const a = await api("resendAlert", { alertId });
        retry();
        return pushes[a.pushStatus];
      });
    },
  };
}

function levelTagType(lvl: string) {
  if (lvl === "RED") return "error";
  if (lvl === "ORANGE") return "warning";
  if (lvl === "GREEN") return "success";
  return "info";
}

const columns = computed<DataTableColumns<AlertItemDto>>(() => [
  {
    title: "标的 / 时间",
    key: "triggeredAt",
    width: 165,
    fixed: "left",
    render: (a) =>
      h("div", { class: "flex flex-col gap-0.5" }, [
        a.code
          ? h(
              resolveComponent("RouterLink"),
              { to: "/stock/" + a.code, class: "link-anchor" },
              { default: () => `${a.name ?? ""} ${a.code}` },
            )
          : h("span", { class: "font-semibold" }, a.title || "系统/市场警报"),
        h("span", { class: "muted-text num text-[11px]" }, timestamp(a.triggeredAt)),
      ]),
  },
  {
    title: () =>
      h(Filter, {
        title: "警报级别",
        options: filters.value.levels,
        modelValue: headers.value.levels,
        "onUpdate:modelValue": (v: string[] | undefined) =>
          (headers.value.levels = v ?? []),
        onApply: search,
      }),
    key: "level",
    width: 150,
    render: (a) =>
      h(
        NTag,
        { size: "small", type: levelTagType(a.level), bordered: false },
        { default: () => levels[a.level] || cn(a.level) },
      ),
  },
  {
    title: () =>
      h(Filter, {
        title: "信号类型",
        options: filters.value.signalTypes,
        modelValue: headers.value.signalTypes,
        "onUpdate:modelValue": (v: string[] | undefined) =>
          (headers.value.signalTypes = v ?? []),
        onApply: search,
      }),
    key: "signalType",
    width: 160,
    render: (a) => cn(a.signalType),
  },
  {
    title: () =>
      h(Filter, {
        title: "推送状态",
        options: filters.value.pushStatuses,
        modelValue: headers.value.pushStatuses,
        "onUpdate:modelValue": (v: string[] | undefined) =>
          (headers.value.pushStatuses = v ?? []),
        onApply: search,
      }),
    key: "pushStatus",
    width: 135,
    render: (a) =>
      h(
        NTag,
        {
          size: "tiny",
          type:
            a.pushStatus === "FAILED"
              ? "error"
              : a.pushStatus === "DELIVERED"
                ? "success"
                : "default",
          bordered: false,
        },
        { default: () => pushes[a.pushStatus] || cn(a.pushStatus) },
      ),
  },
  {
    title: "队列",
    key: "queueType",
    width: 98,
    render: (a) =>
      h(
        NTag,
        {
          size: "tiny",
          type: a.queueType === "RADAR" ? "info" : "default",
          bordered: false,
        },
        { default: () => queueLabel(a.queueType) },
      ),
  },
  {
    title: "现价 / 参考线",
    key: "triggerPrice",
    width: 130,
    render: (a) =>
      h(
        "span",
        { class: "num" },
        `${a.triggerPrice ?? "—"} / ${a.referencePrice ?? "—"}`,
      ),
  },
  {
    title: "操作建议",
    key: "plainAdvice",
    minWidth: 220,
    render: (a) =>
      h("div", { class: "flex flex-col gap-0.5 text-[13px]" }, [
        h("span", a.plainAdvice),
        a.t1SellableShares != null
          ? h(
              "span",
              { class: "muted-text num text-[11px]" },
              `今日可卖 ${a.t1SellableShares} · 冻结 ${a.t1FrozenShares}`,
            )
          : null,
      ]),
  },
  {
    title: "操作",
    key: "actions",
    width: 220,
    fixed: "right",
    render: (a) =>
      h("div", { class: "row" }, [
        h(
          NButton,
          { size: "tiny", secondary: true, onClick: () => (card.value = a) },
          { icon: () => h(Eye, { size: 12 }), default: () => "完整卡片" },
        ),
        a.pushStatus === "FAILED"
          ? h(
              NButton,
              {
                size: "tiny",
                type: "error",
                secondary: true,
                onClick: () => resend(a.id),
              },
              { default: () => "手动重发" },
            )
          : null,
        a.code && !s.value?.mutedCodesToday.includes(a.code)
          ? h(
              NButton,
              {
                size: "tiny",
                quaternary: true,
                onClick: () => mute(a.code!, true, a.name),
              },
              { default: () => "今日静默" },
            )
          : null,
      ]),
  },
]);
</script>

<template>
  <State
    :loading="status.loading.value"
    :error="status.error.value"
    :retry="status.retry"
  />

  <section v-if="s" class="bento-card mb-4">
    <Sentinel :s="s" />
    <div class="row mt-3 pt-3 border-t border-[var(--line)]">
      <NTag size="small" :bordered="false" class="num">
        实盘 {{ s.portfolioCount }} · 观察 {{ s.watchlistCount }}
      </NTag>
      <NButton
        size="small"
        @click="control(s.isPaused ? 'RESUME' : 'PAUSE')"
      >
        <template #icon>
          <Play v-if="s.isPaused" :size="13" />
          <Pause v-else :size="13" />
        </template>
        {{ s.isPaused ? "恢复" : "暂停" }}巡检
      </NButton>
      <NButton size="small" type="primary" secondary @click="control('POLL_NOW')">
        <template #icon><RefreshCw :size="13" /></template>
        立即巡检
      </NButton>
      <NButton
        v-for="code in s.mutedCodesToday"
        :key="code"
        size="small"
        type="warning"
        secondary
        @click="mute(code, false)"
      >
        <template #icon><VolumeX :size="13" /></template>
        解除静默 {{ code }}
      </NButton>
    </div>
  </section>

  <h2 class="section-heading">
    <BellRing :size="18" class="brand-text" />
    <span>警报与推送流水</span>
    <NTag
      v-if="data?.items.some((a) => a.pushStatus === 'FAILED')"
      size="small"
      type="error"
      :bordered="false"
    >
      存在未送达警报
    </NTag>
  </h2>

  <section class="bento-card">
    <form class="row mb-4" @submit.prevent="search">
      <NDatePicker
        type="date"
        size="small"
        clearable
        value-format="yyyy-MM-dd"
        :formatted-value="draft.startDate || null"
        placeholder="起始日期"
        style="width: 140px"
        @update:formatted-value="
          (v: string | null) => (draft.startDate = v ?? '')
        "
      />
      <NDatePicker
        type="date"
        size="small"
        clearable
        value-format="yyyy-MM-dd"
        :formatted-value="draft.endDate || null"
        placeholder="截止日期"
        style="width: 140px"
        @update:formatted-value="
          (v: string | null) => (draft.endDate = v ?? '')
        "
      />
      <NInput
        v-model:value="draft.keyword"
        placeholder="代码 / 名称 / 建议"
        clearable
        size="small"
        style="width: 190px"
        :input-props="{ 'aria-label': '关键字' }"
      >
        <template #prefix><SearchIcon :size="14" class="muted-text" /></template>
      </NInput>
      <!-- V2.0 新增队列筛选（含 RADAR 产业雷达） -->
      <NSelect
        :value="draft.queueTypes || null"
        :options="queueOptions"
        placeholder="全部队列（含产业雷达）"
        clearable
        size="small"
        style="width: 175px"
        aria-label="队列归属"
        @update:value="
          (v: string | null) => {
            draft.queueTypes = v ?? '';
            search();
          }
        "
      />
      <NButton attr-type="submit" size="small" type="primary">查询</NButton>
      <NButton size="small" @click="reset">
        <template #icon><RotateCcw :size="13" /></template>
        重置
      </NButton>
      <NButton
        size="small"
        :disabled="conflict"
        @click="
          desk.act(async () =>
            download(await api('exportAlerts', query), '警报流水'),
          )
        "
      >
        <template #icon><Download :size="13" /></template>
        导出
      </NButton>
    </form>

    <State :loading="loading" :error="error" :retry="retry" />

    <template v-if="data">
      <NEmpty
        v-if="!data.total"
        description="选定时间范围内暂无警报记录 / 盘中触发止损、止盈、公告、产业雷达或低吸信号时会实时汇总在这里"
      />

      <template v-else>
        <div class="desktop-only">
          <NDataTable
            :columns="columns"
            :data="data.items"
            :row-key="(row: AlertItemDto) => row.id"
            :scroll-x="1180"
            size="small"
            striped
          />
        </div>

        <div class="mobile-only flex flex-col gap-3">
          <article
            v-for="a in data.items"
            :key="'ma-' + a.id"
            class="bento-inner flex flex-col gap-2"
          >
            <div class="row justify-between">
              <div class="row">
                <NTag
                  size="tiny"
                  :type="levelTagType(a.level)"
                  :bordered="false"
                >
                  {{ levels[a.level] || cn(a.level) }}
                </NTag>
                <NTag size="tiny" :bordered="false">
                  {{ queueLabel(a.queueType) }}
                </NTag>
              </div>
              <span class="muted-text num text-[11px]">{{
                timestamp(a.triggeredAt)
              }}</span>
            </div>

            <div class="row justify-between">
              <RouterLink
                v-if="a.code"
                :to="'/stock/' + a.code"
                class="link-anchor"
              >
                {{ a.name }} {{ a.code }}
              </RouterLink>
              <span v-else class="font-semibold">{{ a.title }}</span>
              <span class="muted-text text-[12px]">{{ cn(a.signalType) }}</span>
            </div>

            <div class="text-[13px] leading-snug">{{ a.plainAdvice }}</div>

            <div class="row justify-between num text-[12px] muted-text">
              <span>现价/参考 {{ a.triggerPrice ?? "—" }} / {{ a.referencePrice ?? "—" }}</span>
              <span :class="{ up: a.pushStatus === 'FAILED' }">{{
                pushes[a.pushStatus] || cn(a.pushStatus)
              }}</span>
            </div>

            <div class="row pt-2 border-t border-[var(--line)]">
              <NButton size="tiny" secondary @click="card = a">
                查看完整卡片
              </NButton>
              <NButton
                v-if="a.pushStatus === 'FAILED'"
                size="tiny"
                type="error"
                secondary
                @click="resend(a.id)"
              >
                手动重发
              </NButton>
              <NButton
                v-if="a.code && !s?.mutedCodesToday.includes(a.code)"
                size="tiny"
                quaternary
                @click="mute(a.code, true, a.name)"
              >
                今日静默
              </NButton>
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

  <!-- 完整钉钉卡片预览 Modal -->
  <NModal
    :show="Boolean(card)"
    preset="card"
    :title="card?.title || '警报完整卡片'"
    style="width: min(600px, 94vw)"
    @update:show="(v: boolean) => !v && (card = null)"
  >
    <pre class="card-pre">{{ card?.markdownPayload }}</pre>
    <template #footer>
      <div class="row justify-end">
        <NButton size="small" @click="card = null">关闭</NButton>
      </div>
    </template>
  </NModal>

  <!-- 操作确认 Modal -->
  <NModal
    :show="Boolean(confirmDialog)"
    preset="dialog"
    type="warning"
    :title="confirmDialog?.title || '操作确认'"
    positive-text="确认继续"
    negative-text="取消"
    @positive-click="confirmDialog?.onConfirm()"
    @negative-click="confirmDialog = null"
    @close="confirmDialog = null"
  >
    <p class="m-0">{{ confirmDialog?.body }}</p>
  </NModal>
</template>
