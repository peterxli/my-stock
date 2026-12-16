<script setup lang="ts">
import { computed, ref, nextTick, reactive, watch } from "vue";
import { api, resource, useDesk, poll, date, download } from "./api";
import { timestamp, cn, signals, pushes, levels } from "./labels";
import type { AlertItemDto, SentinelControlRequest } from "./contract";
import { listing } from "./list";
import Sentinel from "./Sentinel.vue";
import Pager from "./Pager.vue";
import Filter from "./Filter.vue";
import State from "./State.vue";
const desk = useDesk(),
  card = ref<AlertItemDto>(),
  dialog = ref<HTMLDialogElement>();
const status = resource(() => api("getSentinelStatus")),
  s = status.data;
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
  }),
  titles = {
    levels: "警报级别",
    signalTypes: "信号类型",
    pushStatuses: "推送状态",
  };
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
} = listing(
  {
    keyword: "",
    startDate: date(-6),
    endDate: date(),
    levels: "",
    signalTypes: "",
    pushStatuses: "",
  },
  (q) => api("listAlerts", q),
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
function control(action: SentinelControlRequest["action"]) {
  if (action !== "PAUSE" && !confirm("巡检可能触发真实钉钉推送，确认继续？"))
    return;
  desk.act(async () => {
    s.value = await api("controlSentinel", { body: { action } });
    retry();
    return s.value.statusText;
  });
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
  if (confirm("确认向钉钉群重发此卡片？"))
    desk.act(async () => {
      const a = await api("resendAlert", { alertId });
      retry();
      return pushes[a.pushStatus];
    });
}
function preview(a: AlertItemDto) {
  card.value = a;
  nextTick(() => dialog.value?.showModal());
}
</script>
<template>
  <State
    :loading="status.loading.value"
    :error="status.error.value"
    :retry="status.retry"
  />
  <section v-if="s" class="panel">
    <Sentinel :s />
    <div class="row mt-3">
      <small>实盘 {{ s.portfolioCount }} · 观察 {{ s.watchlistCount }}</small>
      <button @click="control(s.isPaused ? 'RESUME' : 'PAUSE')">
        {{ s.isPaused ? "恢复" : "暂停" }}巡检</button
      ><button @click="control('POLL_NOW')">立即巡检</button>
      <button v-for="code in s.mutedCodesToday" @click="mute(code, false)">
        解除静默 {{ code }}
      </button>
    </div>
  </section>
  <h2>
    警报与推送流水
    <span
      v-if="data?.items.some((a) => a.pushStatus === 'FAILED')"
      class="tag RED"
      >存在未送达警报</span
    >
  </h2>
  <section class="panel">
    <form class="row" @submit.prevent="search">
      <input
        type="date"
        v-model="draft.startDate"
        aria-label="起始日期"
      /><input
        type="date"
        v-model="draft.endDate"
        aria-label="截止日期"
      /><input
        v-model="draft.keyword"
        placeholder="代码 / 名称 / 建议"
        aria-label="关键字"
      />
      <button class="primary">查询</button
      ><button type="button" @click="reset">重置</button
      ><button
        type="button"
        :disabled="conflict"
        @click="
          desk.act(async () =>
            download(await api('exportAlerts', query), '警报流水'),
          )
        "
      >
        导出
      </button>
    </form>
    <State :loading :error :retry />
    <div class="scroll">
      <table>
        <thead>
          <tr>
            <th>标的 / 时间</th>
            <th v-for="(opts, k) in filters">
              <Filter
                :title="titles[k]"
                :options="opts"
                v-model="headers[k]"
                @apply="search"
              />
            </th>
            <th>队列</th>
            <th>现价 / 参考线</th>
            <th>操作建议</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="a in data?.items" :key="a.id">
            <td data-label="标的">
              <RouterLink v-if="a.code" :to="'/stock/' + a.code"
                >{{ a.name }} {{ a.code }}</RouterLink
              ><small>{{ timestamp(a.triggeredAt) }}</small>
            </td>
            <td data-label="级别">
              <span :class="['tag', a.level]">{{ levels[a.level] }}</span>
            </td>
            <td data-label="信号">{{ cn(a.signalType) }}</td>
            <td data-label="推送" :class="{ up: a.pushStatus === 'FAILED' }">
              {{ pushes[a.pushStatus] }}
            </td>
            <td data-label="队列">
              {{
                a.queueType === "WATCHLIST"
                  ? "观察池"
                  : a.queueType === "SYSTEM"
                    ? "系统"
                    : cn(a.queueType)
              }}
            </td>
            <td data-label="现价/参考线">
              {{ a.triggerPrice ?? "—" }} / {{ a.referencePrice ?? "—" }}
            </td>
            <td data-label="建议" class="advice">
              {{ a.plainAdvice
              }}<small v-if="a.t1SellableShares != null"
                >今日可卖 {{ a.t1SellableShares }} · 冻结
                {{ a.t1FrozenShares }}</small
              >
            </td>
            <td data-label="操作">
              <div class="row">
                <button @click="preview(a)">查看完整卡片</button
                ><button v-if="a.pushStatus === 'FAILED'" @click="resend(a.id)">
                  手动重发</button
                ><button
                  v-if="a.code && !s?.mutedCodesToday.includes(a.code)"
                  @click="mute(a.code, true, a.name)"
                >
                  今日静默
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="data && !data.total">
      选定时间范围内暂无警报记录 /
      盘中触发止损、止盈、公告或低吸信号时会实时汇总在这里
    </p>
    <Pager
      v-if="data"
      v-model:page="page"
      v-model:size="size"
      :pages
      :total="data.total"
    />
  </section>
  <dialog ref="dialog">
    <button @click="dialog?.close()">关闭</button>
    <h2>{{ card?.title }}</h2>
    <pre>{{ card?.markdownPayload }}</pre>
  </dialog>
</template>
