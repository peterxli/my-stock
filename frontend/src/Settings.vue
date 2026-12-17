<script setup lang="ts">
import { watch, ref, nextTick, computed } from "vue";
import {
  NButton,
  NInput,
  NSelect,
  NSwitch,
  NTimePicker,
  NTag,
  NModal,
  NAlert,
  NEmpty,
} from "naive-ui";
import {
  Settings as SettingsIcon,
  Save,
  RotateCcw,
  RefreshCw,
  Server,
  HardDrive,
  Sparkles,
  BellRing,
  Activity,
} from "@lucide/vue";
import { api, resource, useDesk, Fault } from "./api";
import {
  checkSettings,
  changes,
  briefs,
  webhookError,
  validUrl,
} from "./rules";
import { cn, labels } from "./labels";
import type { SettingsUpdateRequest as Form, SettingsDto } from "./contract";
import State from "./State.vue";
import RadarSettingsPanel from "./radar/RadarSettingsPanel.vue";
import V3SettingsPanel from "./V3SettingsPanel.vue";

type Field = [keyof Form, string, number?, number?];

const groups: { title: string; help?: string; fields: Field[] }[] = [
  {
    title: "资金与板块权限",
    help: "默认仅开启沪深主板（60/00，10% 涨跌停）；未勾选的板块将在选股第一步直接过滤，避免推出来买不了",
    fields: [
      ["totalCapital", "实盘总本金（元）", 0.01],
      ["maxSinglePositionPct", "单票仓位上限 %", 10, 50],
      ["boardMainEnabled", "沪深主板 60/00"],
      ["boardChinextEnabled", "创业板 300/301"],
      ["boardStarEnabled", "科创板 688"],
      ["boardBseEnabled", "北交所 8/9/4"],
    ],
  },
  {
    title: "交易纪律与费率",
    help: "费率按小数填写，万 2.5 填 0.00025",
    fields: [
      ["defaultStopLossPct", "默认止损幅度 %", 3, 15],
      ["minRrRatio", "最低预期盈亏比", 1.5, 5],
      ["trailingActivatePct", "移动止盈激活 %", 3, 30],
      ["trailingDrawdownPct", "回撤比例 %", 1, 10],
      ["timeStopTradingDays", "时间止损交易日", 5, 20],
      ["timeStopMinPnlPct", "滞涨下限 %", -100],
      ["timeStopMaxPnlPct", "滞涨上限 %", -100],
      ["commissionRate", "佣金率", 0, 1],
      ["minCommission", "最低佣金（元）", 0],
      ["transferFeeRate", "过户费率", 0, 1],
      ["stampDutyRate", "印花税率", 0, 1],
    ],
  },
  {
    title: "温度计、排雷与巡检",
    fields: [
      ["tempMaPeriod", "均线周期（日）", 5, 60],
      ["tempRedDropPct", "收盘红灯跌幅 %", 0, 100],
      ["tempIntradayRedDropPct", "盘中红灯跌幅 %", 0, 100],
      ["tempRedLimitDownCount", "红灯跌停家数", 5, 500],
      ["tempRedUpRatioPct", "红灯上涨占比 %", 0, 100],
      ["tempGreenUpRatioPct", "绿灯上涨占比 %", 0, 100],
      ["tempGreenTurnoverRatio", "绿灯成交额比 %", 0],
      ["minAvgTurnover20d", "最低日均成交额（元）", 0],
      ["minListingDays", "最低上市天数", 30, 1000],
      ["portfolioPollIntervalSec", "实盘巡检（秒）", 30, 60],
      ["watchlistPollIntervalSec", "观察池巡检（秒）", 60, 180],
      ["kronosModelTier", "预测模型档位"],
      ["kronosPredDays", "预测交易日", 5, 10],
    ],
  },
  {
    title: "行情与自建大模型",
    help: "支持填写任意 OpenAI 兼容协议的自建接口；密钥仅保存在本机私有配置中，绝不上传第三方",
    fields: [
      ["thsApiKeyPlain", "同花顺密钥"],
      ["llmBaseUrl", "大模型 Base URL"],
      ["llmApiKeyPlain", "大模型密钥"],
      ["llmModelName", "模型名称"],
      ["llmTimeoutSec", "超时（秒）", 5, 60],
    ],
  },
  {
    title: "钉钉与内网跳转",
    help: "清空机器人地址将同步关闭三份简报。密钥留空保留原值。",
    fields: [
      ["dingtalkWebhookUrl", "钉钉 Webhook URL"],
      ["dingtalkSecretPlain", "加签密钥"],
      ["intranetBaseUrl", "内网访问基础 URL"],
      ["briefPremarketEnabled", "盘前速览"],
      ["briefPremarketTime", "盘前时间"],
      ["briefCloseEnabled", "收盘小结"],
      ["briefCloseTime", "收盘时间"],
      ["briefPlanEnabled", "盘后选股"],
      ["briefPlanTime", "盘后时间"],
    ],
  },
  {
    title: "备份与恢复",
    fields: [
      ["backupRetentionDays", "本地保留天数", 7, 90],
      ["nasBackupDir", "家用 NAS 冷备份目录路径"],
    ],
  },
];

const kronosTierOptions = [
  { label: cn("mini"), value: "mini" },
  { label: cn("small"), value: "small" },
  { label: cn("base"), value: "base" },
];

const { data, loading, error, retry } = resource(() => api("getSettings"));

// 100% 保留 DO-2026-0005 全量任务名中文映射，并扩展 V2.0 雷达任务名
const jobNames: Record<string, string> = {
  calendar_sync: "交易日历同步",
  ex_dividend_adjust: "除权折算",
  brief_premarket: "盘前速览",
  sentinel_portfolio: "持仓巡检",
  sentinel_watch: "观察池巡检",
  brief_close: "收盘小结",
  paper_close: "模拟仓收盘校准与净值",
  eod_sync: "日线同步",
  temperature_eod: "市场温度",
  funnel_eod: "盘后选股",
  brief_plan: "作战清单",
  daily_backup: "每日自动备份",
  manual_backup: "手动执行备份",
  sentinel_heartbeat: "盘中巡检心跳",
  paper_pending: "模拟仓跌停待卖登记",
  paper_reconcile: "模拟仓收盘校准与净值",
  news_sync: "公告同步",
  backtest_run: "历史回测",
  // V2.0 Industry Catalyst Radar Jobs
  radar_premarket: "盘前全球视野映射",
  radar_postmarket: "盘后产业风口复盘",
  radar_intraday: "盘中产业雷达轻巡检",
  radar_full: "全量产业雷达扫描",
  radar_sandbox_backfill: "沙盘推演复盘回填",
  radar_calendar_sync: "解禁与财报日历同步",
  radar_commodity_sync: "内外盘商品与仓单同步",
  radar_crowding_calc: "板块拥挤度周期计算",
  // V3.0 Two-Stage AI Committee Jobs
  v3_funnel_eod: "V3.0 盘后两级 AI 选股",
  v3_screener_eod: "V3.0 盘后两级 AI 选股",
  v3_style_recalc: "作战风格即时重算",
};

function jobTitle(key: string) {
  const normalized = key.trim().toLowerCase().replace(/^job_/, "");
  if (Object.hasOwn(jobNames, normalized)) return jobNames[normalized];
  const heartbeat = normalized.match(/^sentinel_heartbeat_([a-z0-9.]+)$/);
  if (heartbeat) return `盘中巡检心跳（${heartbeat[1].toUpperCase()}）`;
  const pending = normalized.match(/^paper_pending_([a-z0-9.]+)$/);
  if (pending) return `模拟仓跌停待卖登记（${pending[1].toUpperCase()}）`;
  if (normalized.startsWith("radar_")) return "产业雷达任务";
  return /[\u4e00-\u9fa5]/.test(key) ? key : "系统任务";
}

const summaryEnums: Record<string, string> = Object.fromEntries(
  Object.entries(labels).filter(
    ([k]) =>
      /^[A-Z][A-Z0-9_]{2,}$/.test(k) &&
      !["LLM", "EOD", "ALL", "RED", "BLUE", "MAIN", "STAR", "BSE", "RSS"].includes(
        k,
      ),
  ),
);

const summaryEnumPattern = new RegExp(
  `\\b(?:${Object.keys(summaryEnums)
    .sort((a, b) => b.length - a.length)
    .join("|")})\\b`,
  "g",
);

function formatJobSummary(summary?: string | null) {
  if (!summary) return "";
  return summary.replace(
    summaryEnumPattern,
    (token) => summaryEnums[token] ?? token,
  );
}

const jobs = resource(() => api("listSystemJobs", { days: 7 }));
const health = computed(() => jobs.data.value?.health);

const lastBackup = computed(
  () =>
    jobs.data.value?.jobs
      .filter((j) => j.localPath || j.nasStatus || /backup/i.test(j.jobName))
      .sort((a, b) => b.createdAt.localeCompare(a.createdAt))[0],
);

const desk = useDesk();
const s = ref<Form>({});
const original = ref<Form>({});
const errors = ref<Record<string, string>>({});
const feedback = ref<Record<number, string>>({});
const masks = ref<Record<string, string>>({});
const confirmModal = ref<{
  title: string;
  body: string;
  onConfirm: () => void;
} | null>(null);

function populate(dto: SettingsDto) {
  const { thsApiKey, llmApiKey, dingtalkSecret, dingtalkWebhookUrl, ...rest } =
    dto;
  for (const [k, v] of Object.entries({
    thsApiKey,
    llmApiKey,
    dingtalkSecret,
  })) {
    masks.value[k + "Plain"] = v.configured
      ? v.maskedPreview.slice(0, 4) + "••••" + v.maskedPreview.slice(-4)
      : "未配置";
  }
  masks.value.dingtalkWebhookUrl = dingtalkWebhookUrl
    ? "已配置，留空保留"
    : "未配置";
  s.value = { ...rest, dingtalkWebhookUrl: undefined };
  original.value = { ...s.value };
  errors.value = {};
}

watch(data, (d) => {
  if (d) populate(d);
});

function edit(k: keyof Form, raw: string) {
  if (k.endsWith("Plain") && raw === "__CLEAR__") {
    Object.assign(s.value, { [k]: "" });
    errors.value[k] = "该值为保留指令";
    return;
  }
  const v =
    typeof original.value[k] === "number"
      ? raw === ""
        ? NaN
        : Number(raw)
      : raw;
  Object.assign(s.value, { [k]: v });
  if (k === "dingtalkWebhookUrl" && !raw) {
    for (const b of briefs) s.value[b] = false;
  }
  delete errors.value[k];
}

function current() {
  return {
    ...s.value,
    dingtalkWebhookUrl:
      s.value.dingtalkWebhookUrl ?? data.value?.dingtalkWebhookUrl,
  };
}

function focus() {
  nextTick(() =>
    document.querySelector<HTMLInputElement>(".invalid input")?.focus(),
  );
}

const nasError = "该 NAS 备份目录不存在或无写入权限，请检查挂载状态";
async function nas() {
  return (
    await api("checkNasPath", {
      body: { nasBackupDir: s.value.nasBackupDir ?? "" },
    })
  ).ok;
}

function save() {
  if (Object.values(errors.value).includes("该值为保留指令")) return focus();
  errors.value = checkSettings(current());
  if (data.value?.llmApiKey.configured && !s.value.llmBaseUrl)
    errors.value.llmBaseUrl = "请输入合法的大模型 Base URL";
  for (const group of groups)
    for (const [k, , min, max] of group.fields) {
      const x = s.value[k];
      if (
        min != null &&
        !errors.value[k] &&
        ((typeof x === "string" && !/^-?\d+(\.\d+)?$/.test(x)) ||
          x === "" ||
          !Number.isFinite(Number(x)) ||
          Number(x) < min ||
          Number(x) > (max ?? Infinity) ||
          (typeof x === "number" && !Number.isInteger(x)))
      )
        errors.value[k] =
          "请输入 " + min + (max ? " 至 " + max : " 以上") + " 的有效数值";
      if (k.endsWith("Time") && !x) errors.value[k] = "请选择简报时间";
    }
  if (Object.keys(errors.value).length) return focus();
  desk.act(async () => {
    if (s.value.nasBackupDir && !(await nas())) {
      errors.value.nasBackupDir = nasError;
      focus();
      return nasError;
    }
    try {
      data.value = await api("updateSettings", {
        body: changes(s.value, original.value),
      });
      return "配置已保存";
    } catch (e) {
      if (e instanceof Fault) {
        errors.value = e.fields;
        focus();
      }
      throw e;
    }
  });
}

function test(i: number, fn: () => Promise<string>) {
  desk.act(async () => {
    feedback.value[i] = "正在执行…";
    try {
      return (feedback.value[i] = await fn());
    } catch (e) {
      feedback.value[i] = (e as Error).message;
      throw e;
    }
  });
}

async function llm() {
  const { llmBaseUrl, llmApiKeyPlain, llmModelName, llmTimeoutSec } = s.value;
  if (!validUrl(llmBaseUrl ?? "")) return "请输入合法的大模型 Base URL";
  const r = await api("testLlm", {
    body: {
      llmBaseUrl,
      llmApiKeyPlain: llmApiKeyPlain || undefined,
      llmModelName,
      llmTimeoutSec,
    },
  });
  return r.ok
    ? "连接成功！模型「" +
        llmModelName +
        "」响应正常（耗时 " +
        r.latencyMs / 1000 +
        " 秒）"
    : "连接失败：模型未响应。未修好前系统将自动使用规则白话模板，不影响选股与盯盘";
}

function ding() {
  if (!validUrl(current().dingtalkWebhookUrl ?? "", true)) {
    errors.value.dingtalkWebhookUrl = webhookError;
    focus();
    return;
  }
  confirmModal.value = {
    title: "发送钉钉测试消息",
    body: "将向钉钉群发送真实测试消息，确认发送？",
    onConfirm: () => {
      confirmModal.value = null;
      test(4, async () => {
        const { dingtalkWebhookUrl, dingtalkSecretPlain, intranetBaseUrl } =
          s.value;
        const r = await api("testDingtalk", {
          body: {
            dingtalkWebhookUrl,
            dingtalkSecretPlain: dingtalkSecretPlain || undefined,
            intranetBaseUrl,
          },
        });
        return r.ok
          ? "测试消息已发送至钉钉群，请在钉钉中确认卡片与内网链接是否正常"
          : "发送失败，请检查配置";
      });
    },
  };
}

async function backup() {
  const r = await api("triggerBackupNow");
  jobs.retry();
  return !r.localOk
    ? "本地备份失败"
    : "备份完成：本地已保存至 " +
        r.localPath +
        "（NAS 同步：" +
        cn(r.nasStatus) +
        "）";
}

async function inspect() {
  const r = await api("testDatasource");
  return (
    "同花顺 " +
    (r.thsOk ? "正常" : "异常") +
    " · 东财 " +
    (r.akshareOk ? "正常" : "异常") +
    " · 最近同步 " +
    (r.latestDailySyncAt ?? "暂无")
  );
}

function restore() {
  confirmModal.value = {
    title: "恢复推荐阈值",
    body: "恢复推荐阈值并重新加载设置？未保存的修改将丢失。",
    onConfirm: () => {
      confirmModal.value = null;
      desk.act(async () => {
        data.value = await api("resetThresholdDefaults");
      });
    },
  };
}
</script>

<template>
  <State :loading="loading" :error="error" :retry="retry" />

  <form v-if="data" autocomplete="off" novalidate @submit.prevent="save">
    <div class="bento-grid settings">
      <article
        v-for="(g, i) in groups"
        :key="g.title"
        class="bento-card flex flex-col gap-3"
      >
        <div>
          <div class="row">
            <SettingsIcon v-if="i < 3" :size="16" class="brand-text" />
            <Sparkles v-else-if="i === 3" :size="16" class="brand-text" />
            <BellRing v-else-if="i === 4" :size="16" class="brand-text" />
            <HardDrive v-else :size="16" class="brand-text" />
            <h3 class="m-0 text-[15px] font-bold">{{ g.title }}</h3>
          </div>
          <p v-if="g.help" class="muted-text mt-1 mb-0">{{ g.help }}</p>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div
            v-for="[k, label, min] in g.fields"
            :key="k"
            class="field-item"
            :class="{ invalid: errors[k] }"
          >
            <template v-if="typeof original[k] === 'boolean'">
              <div class="row pt-2">
                <NSwitch
                  :value="!!s[k]"
                  size="small"
                  :disabled="desk.busy"
                  @update:value="(v: boolean) => Object.assign(s, { [k]: v })"
                />
                <span class="text-[13px]">{{ label }}</span>
              </div>
            </template>

            <template v-else-if="k === 'kronosModelTier'">
              <span class="field-label">{{ label }}</span>
              <NSelect
                v-model:value="s.kronosModelTier"
                :options="kronosTierOptions"
                :disabled="desk.busy"
                size="small"
              />
            </template>

            <template v-else-if="k.endsWith('Time')">
              <span class="field-label">{{ label }}</span>
              <NTimePicker
                :formatted-value="String(s[k] ?? '') || null"
                format="HH:mm"
                value-format="HH:mm"
                size="small"
                :disabled="desk.busy"
                @update:formatted-value="
                  (v: string | null) => edit(k, v ?? '')
                "
              />
            </template>

            <template v-else>
              <span class="field-label">{{ label }}</span>
              <NInput
                size="small"
                :type="masks[k] ? 'password' : 'text'"
                :show-password-on="masks[k] ? 'click' : undefined"
                :placeholder="masks[k] || ''"
                :maxlength="k === 'llmModelName' ? 80 : undefined"
                :disabled="desk.busy"
                :status="errors[k] ? 'error' : undefined"
                :value="s[k] == null || Number.isNaN(s[k]) ? '' : String(s[k])"
                :input-props="{
                  name: k,
                  autocomplete: masks[k] ? 'new-password' : 'off',
                  inputmode: min != null ? 'decimal' : undefined,
                }"
                @update:value="(v: string) => edit(k, v)"
              />
            </template>

            <span v-if="errors[k]" class="field-error">{{ errors[k] }}</span>
          </div>
        </div>

        <div class="row pt-2 mt-auto border-t border-[var(--line)]">
          <NButton v-if="i === 2" size="small" @click="restore">
            <template #icon><RotateCcw :size="13" /></template>
            恢复推荐默认值
          </NButton>

          <template v-if="i === 3">
            <NButton size="small" secondary @click="test(i, inspect)">
              <template #icon><Activity :size="13" /></template>
              立即体检
            </NButton>
            <NButton size="small" secondary type="primary" @click="test(i, llm)">
              一键测试大模型连通性
            </NButton>
            <span v-if="health?.llmStatus !== 'OK'" class="muted-text">
              当前将自动降级为规则白话模板，不影响选股与盯盘主流程
            </span>
          </template>

          <template v-if="i === 4">
            <NButton
              size="small"
              quaternary
              @click="
                edit('dingtalkWebhookUrl', '');
                feedback[i] = '保存后将关闭全部简报并清空地址';
              "
            >
              清空地址并关闭简报
            </NButton>
            <NButton size="small" secondary type="primary" @click="ding">
              一键发测试消息
            </NButton>
          </template>

          <template v-if="i === 5">
            <span v-if="lastBackup" class="muted-text num">
              最近备份 {{ lastBackup.createdAt }} · {{ cn(lastBackup.status) }} ·
              NAS
              {{ lastBackup.nasStatus ? cn(lastBackup.nasStatus) : "暂无记录" }}
            </span>
            <span v-else class="muted-text">近 7 天暂无备份记录</span>
            <NButton
              size="small"
              secondary
              @click="
                test(i, async () => ((await nas()) ? '目录可写' : nasError))
              "
            >
              校验目录可写性
            </NButton>
            <NButton size="small" type="primary" secondary @click="test(i, backup)">
              立即执行一次备份
            </NButton>
          </template>
        </div>

        <p v-if="feedback[i]" role="status" class="muted-text m-0">
          {{ feedback[i] }}
        </p>
      </article>
    </div>

    <div class="save-bar save row">
      <NButton attr-type="submit" type="primary" :disabled="desk.busy">
        <template #icon><Save :size="14" /></template>
        保存配置
      </NButton>
      <span class="muted-text">{{
        desk.busy ? "正在处理…" : "密钥留空保留原值"
      }}</span>
    </div>
  </form>

  <!-- V3.0 扩展：两级 AI 投委会与双风格引擎配置 Bento 卡片 -->
  <V3SettingsPanel />

  <!-- V2.0 非侵入联动：全球视野与风口雷达配置 Bento 卡片 -->
  <RadarSettingsPanel />

  <h2 class="section-heading">
    <Server :size="18" class="brand-text" />
    <span>主机健康与近 7 天任务</span>
    <NButton size="tiny" secondary @click="jobs.retry">
      <template #icon><RefreshCw :size="12" /></template>
      刷新
    </NButton>
  </h2>

  <State
    :loading="jobs.loading.value"
    :error="jobs.error.value"
    :retry="jobs.retry"
  />

  <section v-if="health" class="bento-card panel">
    <div class="row mb-3 pb-3 border-b border-[var(--line)] num">
      <NTag
        size="small"
        :type="health.status === 'UP' ? 'success' : 'warning'"
        :bordered="false"
      >
        {{ cn(health.status) }} · {{ health.residentMemoryMb }} MB
      </NTag>
      <NTag size="small" type="info" :bordered="false">
        {{ cn(health.kronosDevice) }}
      </NTag>
      <NTag size="small" :bordered="false">
        开机自启{{ health.launchdAutoStart ? "已启用" : "未开启" }}
      </NTag>
      <NTag size="small" :bordered="false">
        {{ cn(health.quoteSourceState) }}
      </NTag>
      <span class="muted-text">
        最近同步 {{ health.latestDailySyncAt ?? "暂无" }}
      </span>
    </div>

    <NEmpty v-if="!jobs.data.value?.jobs.length" description="暂无任务记录" size="small" />
    <div v-else class="flex flex-col gap-2">
      <p
        v-for="j in jobs.data.value?.jobs"
        :key="j.id"
        class="bento-inner line m-0 text-[13px] num"
      >
        {{ j.createdAt }} · <b>{{ jobTitle(j.jobName) }}</b> ·
        {{ cn(j.status) }} · {{ j.durationMs }} 毫秒 ·
        {{ formatJobSummary(j.summary) }}
        <span v-if="j.localPath" class="muted-text ml-2"
          >本地备份 · {{ j.localPath }}</span
        >
        <span v-if="j.nasStatus" class="font-semibold ml-2"
          >NAS {{ cn(j.nasStatus) }}</span
        >
      </p>
    </div>
  </section>

  <NModal
    :show="Boolean(confirmModal)"
    preset="dialog"
    type="warning"
    :title="confirmModal?.title || '确认操作'"
    positive-text="确认"
    negative-text="取消"
    @positive-click="confirmModal?.onConfirm()"
    @negative-click="confirmModal = null"
    @close="confirmModal = null"
  >
    <p class="m-0">{{ confirmModal?.body }}</p>
  </NModal>
</template>
