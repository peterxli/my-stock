<script setup lang="ts">
import { ref, watch, reactive } from "vue";
import {
  NButton,
  NInput,
  NInputNumber,
  NSwitch,
  NSelect,
  NTag,
  NModal,
  NAlert,
  NTimePicker,
} from "naive-ui";
import {
  Radar,
  RefreshCw,
  Plus,
  Trash2,
  RotateCcw,
  CheckCircle2,
  AlertTriangle,
  Clock,
  Activity,
  Save,
} from "@lucide/vue";
import { radarApi, resource, useDesk, Fault } from "../api";
import { checkRadarSettings, checkRssSource } from "../rules";
import { cn, radarSourceKeys } from "../labels";
import type {
  RadarSettingsDto,
  RadarSettingsUpdateRequest,
  RadarRssSourceDto,
  RadarSourceTestRequest,
} from "../contract";
import State from "../State.vue";

const desk = useDesk();
const { data, loading, error, retry } = resource(() => radarApi.getSettings());

const form = ref<RadarSettingsUpdateRequest>({
  yahooEnabled: true,
  secEnabled: true,
  secUserAgent: "",
  rssEnabled: true,
  akshareEnabled: true,
  usTechSymbols: [],
  premarketBatchTime: "08:45",
  postmarketBatchTime: "15:45",
  intradayIntervalMin: 15,
  sTierPushEnabled: true,
  sTierDailyLimit: 3,
  commodity1dPctThreshold: "2.5",
  commodity5dPctThreshold: "5.0",
  receipt5dDropThreshold: "-5.0",
  crowdingOverheatPct: 85,
  crowdingWindowDays: 120,
  highPos10dPct: 20,
  highPos20dPct: 35,
  unlockRatioThresholdPct: "5.0",
  earningsBlindboxDays: 5,
});

const errors = ref<Record<string, string>>({});
const newSymbol = ref("");
const testFeedback = reactive<Record<string, { ok: boolean; text: string }>>({});
const testingSource = reactive<Record<string, boolean>>({});
const resetModalOpen = ref(false);

// RSS 管理状态
const rssForm = ref({ name: "", url: "", category: "财经科技" });
const rssErrors = ref<Record<string, string>>({});
const deleteRssTarget = ref<RadarRssSourceDto | null>(null);

function populate(dto: RadarSettingsDto) {
  form.value = {
    yahooEnabled: dto.yahooEnabled,
    secEnabled: dto.secEnabled,
    secUserAgent: dto.secUserAgent ?? "",
    rssEnabled: dto.rssEnabled,
    akshareEnabled: dto.akshareEnabled,
    usTechSymbols: [...(dto.usTechSymbols ?? [])],
    premarketBatchTime: dto.premarketBatchTime || "08:45",
    postmarketBatchTime: dto.postmarketBatchTime || "15:45",
    intradayIntervalMin: dto.intradayIntervalMin ?? 15,
    sTierPushEnabled: dto.sTierPushEnabled,
    sTierDailyLimit: dto.sTierDailyLimit ?? 3,
    commodity1dPctThreshold: String(dto.commodity1dPctThreshold ?? "2.5"),
    commodity5dPctThreshold: String(dto.commodity5dPctThreshold ?? "5.0"),
    receipt5dDropThreshold: String(dto.receipt5dDropThreshold ?? "-5.0"),
    crowdingOverheatPct: dto.crowdingOverheatPct ?? 85,
    crowdingWindowDays: dto.crowdingWindowDays === 250 ? 250 : 120,
    highPos10dPct: dto.highPos10dPct ?? 20,
    highPos20dPct: dto.highPos20dPct ?? 35,
    unlockRatioThresholdPct: String(dto.unlockRatioThresholdPct ?? "5.0"),
    earningsBlindboxDays: dto.earningsBlindboxDays ?? 5,
  };
  errors.value = {};
}

watch(data, (dto) => {
  if (dto) populate(dto);
});

function healthFor(key: string) {
  return data.value?.sourceHealth?.find(
    (s) => s.sourceKey.toUpperCase() === key.toUpperCase(),
  );
}

function healthType(status?: string) {
  if (status === "UP") return "success";
  if (status === "DEGRADED") return "warning";
  return "default";
}

async function runSourceTest(
  source: RadarSourceTestRequest["source"],
  rssId?: number,
) {
  const key = rssId ? `RSS_${rssId}` : source;
  testingSource[key] = true;
  try {
    const res = await radarApi.testSource({
      source,
      rssId: rssId ?? null,
      secUserAgent: source === "SEC_EDGAR" ? form.value.secUserAgent || null : null,
    });
    const label = radarSourceKeys[source] || source;
    const text = res.ok
      ? `连通正常！${label} 响应耗时 ${(res.latencyMs / 1000).toFixed(2)} 秒（样本 ${res.sampleCount} 条）`
      : `连接异常：${res.message || "请求失败"}（不影响 V1.0 核心选股与实盘盯盘）`;
    testFeedback[key] = { ok: res.ok, text };
    desk.tell(text);
  } catch (e) {
    const text = `连接异常：${(e as Error).message}（不影响 V1.0 核心选股与实盘盯盘）`;
    testFeedback[key] = { ok: false, text };
    desk.tell(text);
  } finally {
    testingSource[key] = false;
  }
}

function addUsSymbol() {
  const sym = newSymbol.value.trim().toUpperCase();
  if (!sym) return;
  const list = form.value.usTechSymbols ?? [];
  if (!list.includes(sym)) {
    form.value.usTechSymbols = [...list, sym];
  }
  newSymbol.value = "";
}

function removeUsSymbol(sym: string) {
  form.value.usTechSymbols = (form.value.usTechSymbols ?? []).filter(
    (s) => s !== sym,
  );
}

function saveRadarSettings() {
  const errs = checkRadarSettings(form.value);
  errors.value = errs;
  if (Object.keys(errs).length) {
    desk.tell("请核对 V2.0 雷达配置中的红框校验项");
    return;
  }
  desk.act(async () => {
    try {
      data.value = await radarApi.updateSettings(form.value);
      return "V2.0 雷达配置已保存";
    } catch (e) {
      if (e instanceof Fault) errors.value = e.fields;
      throw e;
    }
  });
}

function confirmResetDefaults() {
  resetModalOpen.value = false;
  desk.act(async () => {
    data.value = await radarApi.resetSettings();
    return "V2.0 雷达阈值与配置已恢复推荐默认值";
  });
}

function addRssSource() {
  const existingUrls = (data.value?.rssSources ?? []).map((r) => r.url);
  const errs = checkRssSource(rssForm.value, existingUrls);
  rssErrors.value = errs;
  if (Object.keys(errs).length) return;
  desk.act(async () => {
    await radarApi.createRssSource({
      name: rssForm.value.name.trim(),
      url: rssForm.value.url.trim(),
      category: rssForm.value.category.trim() || "自定义",
      enabled: true,
    });
    rssForm.value = { name: "", url: "", category: "财经科技" };
    rssErrors.value = {};
    retry();
    return "已添加自定义 RSS 源";
  });
}

function toggleRssEnabled(rss: RadarRssSourceDto, enabled: boolean) {
  desk.act(async () => {
    await radarApi.updateRssSource(rss.id, { enabled });
    retry();
    return enabled ? `已开启 RSS 源「${rss.name}」` : `已停用 RSS 源「${rss.name}」`;
  });
}

function confirmDeleteRss() {
  const target = deleteRssTarget.value;
  if (!target) return;
  deleteRssTarget.value = null;
  desk.act(async () => {
    await radarApi.deleteRssSource(target.id);
    retry();
    return `已移除 RSS 源「${target.name}」`;
  });
}

const windowOptions = [
  { label: "120 个交易日（默认）", value: 120 },
  { label: "250 个交易日（约 1 年）", value: 250 },
];
</script>

<template>
  <section class="bento-card mt-6">
    <div class="row justify-between mb-4">
      <div class="row">
        <Radar :size="19" class="brand-text" />
        <h2 class="m-0 text-[17px] font-bold">V2.0 全球视野与风口雷达配置</h2>
      </div>
      <div class="row">
        <NButton
          size="small"
          :disabled="desk.busy"
          @click="resetModalOpen = true"
        >
          <template #icon><RotateCcw :size="13" /></template>
          恢复推荐默认值
        </NButton>
        <NButton
          size="small"
          type="primary"
          :disabled="desk.busy"
          @click="saveRadarSettings"
        >
          <template #icon><Save :size="13" /></template>
          保存 V2.0 雷达配置
        </NButton>
      </div>
    </div>

    <State :loading="loading && !data" :error="error" :retry="retry" />

    <div v-if="data" class="flex flex-col gap-5">
      <!-- 1. 四大外部源独立开关 + 实时健康灯 + 连通体检 -->
      <div class="bento-inner flex flex-col gap-3">
        <div class="row">
          <Activity :size="16" class="brand-text" />
          <h3 class="m-0 text-[14px] font-bold">
            国内外免费免 Key 数据源开关与连通体检
          </h3>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div
            v-for="item in [
              {
                key: 'YAHOO' as const,
                field: 'yahooEnabled' as const,
                title: 'Yahoo Finance 全球行情',
                desc: '外盘商品、美股科技标杆、CNH 汇率与 10Y 美债',
              },
              {
                key: 'SEC_EDGAR' as const,
                field: 'secEnabled' as const,
                title: 'SEC EDGAR Form 8-K',
                desc: '美股巨头一手重大公告，未填邮箱时静默暂停不报错',
              },
              {
                key: 'RSS' as const,
                field: 'rssEnabled' as const,
                title: '全球权威财经与科技 RSS',
                desc: 'CNBC / PR Newswire / Business Wire / 巨头官网',
              },
              {
                key: 'AKSHARE' as const,
                field: 'akshareEnabled' as const,
                title: 'AKShare 现货与日历补充',
                desc: '30 天限售股解禁日历、预计定期财报日历与细分现货',
              },
            ]"
            :key="item.key"
            class="p-3 rounded-lg bg-[var(--paper)] border border-[var(--line)] flex flex-col gap-2"
          >
            <div class="row justify-between">
              <div class="row">
                <NSwitch v-model:value="form[item.field]" size="small" />
                <span class="font-semibold text-[14px]">{{ item.title }}</span>
              </div>
              <NTag
                size="tiny"
                round
                :bordered="false"
                :type="healthType(healthFor(item.key)?.status)"
              >
                <template #icon>
                  <CheckCircle2
                    v-if="healthFor(item.key)?.status === 'UP'"
                    :size="11"
                  />
                  <AlertTriangle
                    v-else-if="healthFor(item.key)?.status === 'DEGRADED'"
                    :size="11"
                  />
                  <Clock v-else :size="11" />
                </template>
                {{ cn(healthFor(item.key)?.status || "PAUSED") }}
              </NTag>
            </div>
            <div class="muted-text text-[12px]">{{ item.desc }}</div>
            <div class="row justify-between">
              <span class="muted-text text-[11px] num">
                {{ healthFor(item.key)?.message || "点击右侧立即检测连通性" }}
              </span>
              <NButton
                size="tiny"
                secondary
                :loading="testingSource[item.key]"
                @click="runSourceTest(item.key)"
              >
                <template #icon><RefreshCw :size="11" /></template>
                立即连通体检
              </NButton>
            </div>
            <NAlert
              v-if="testFeedback[item.key]"
              :type="testFeedback[item.key].ok ? 'success' : 'warning'"
              :bordered="false"
            >
              {{ testFeedback[item.key].text }}
            </NAlert>
          </div>
        </div>

        <!-- SEC 合规 User-Agent -->
        <div class="field-item mt-1" :class="{ invalid: errors.secUserAgent }">
          <span class="field-label">
            SEC EDGAR 合规 User-Agent（应用名 + 联系邮箱，如 GuanLanRadar/2.0 (you@example.com)）
          </span>
          <NInput
            v-model:value="form.secUserAgent"
            placeholder="例如：GuanLanRadar/2.0 (contact@example.com)"
            :status="errors.secUserAgent ? 'error' : undefined"
            :input-props="{ 'aria-label': 'SEC 合规 User-Agent' }"
            @update:value="delete errors.secUserAgent"
          />
          <span v-if="errors.secUserAgent" class="field-error" role="alert">
            {{ errors.secUserAgent }}
          </span>
          <span class="muted-text text-[11px]">
            按美国证监会 EDGAR 官方要求，免 Key 抓取须提供应用名与联系邮箱作为请求标识并自动限速（≤ 5 次/秒）
          </span>
        </div>
      </div>

      <!-- 2. 美股 9 大科技映射标杆管理 -->
      <div class="bento-inner flex flex-col gap-3">
        <div class="row justify-between">
          <h3 class="m-0 text-[14px] font-bold">美股科技映射标杆清单</h3>
          <div class="row">
            <NInput
              v-model:value="newSymbol"
              size="small"
              placeholder="新增代码如 AVGO / AMD"
              style="width: 180px"
              :input-props="{ 'aria-label': '新增美股标杆代码' }"
              @keydown.enter.prevent="addUsSymbol"
            />
            <NButton size="small" secondary type="primary" @click="addUsSymbol">
              <template #icon><Plus :size="13" /></template>
              添加标杆
            </NButton>
          </div>
        </div>
        <div class="row">
          <NTag
            v-for="sym in form.usTechSymbols"
            :key="sym"
            closable
            :bordered="false"
            type="info"
            class="num"
            @close="removeUsSymbol(sym)"
          >
            {{ sym }}
          </NTag>
          <span v-if="!form.usTechSymbols?.length" class="muted-text">
            暂无配置标杆
          </span>
        </div>
      </div>

      <!-- 3. 调度与克制推送 + 6 大维度阈值 -->
      <div class="bento-grid-2">
        <div class="bento-inner flex flex-col gap-3">
          <h3 class="m-0 text-[14px] font-bold">调度节奏与 S 级克制推送</h3>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div class="field-item" :class="{ invalid: errors.premarketBatchTime }">
              <span class="field-label">盘前全球映射批处理时间</span>
              <NTimePicker
                :formatted-value="form.premarketBatchTime || null"
                format="HH:mm"
                value-format="HH:mm"
                size="small"
                @update:formatted-value="
                  (v: string | null) => (form.premarketBatchTime = v ?? '')
                "
              />
              <span v-if="errors.premarketBatchTime" class="field-error">
                {{ errors.premarketBatchTime }}
              </span>
            </div>

            <div class="field-item" :class="{ invalid: errors.postmarketBatchTime }">
              <span class="field-label">盘后深度风口复盘时间</span>
              <NTimePicker
                :formatted-value="form.postmarketBatchTime || null"
                format="HH:mm"
                value-format="HH:mm"
                size="small"
                @update:formatted-value="
                  (v: string | null) => (form.postmarketBatchTime = v ?? '')
                "
              />
              <span v-if="errors.postmarketBatchTime" class="field-error">
                {{ errors.postmarketBatchTime }}
              </span>
            </div>

            <div class="field-item" :class="{ invalid: errors.intradayIntervalMin }">
              <span class="field-label">盘中轻量巡检间隔（5–30 分钟）</span>
              <NInputNumber
                v-model:value="form.intradayIntervalMin"
                size="small"
                :status="errors.intradayIntervalMin ? 'error' : undefined"
                @update:value="delete errors.intradayIntervalMin"
              />
              <span v-if="errors.intradayIntervalMin" class="field-error">
                {{ errors.intradayIntervalMin }}
              </span>
            </div>

            <div class="field-item" :class="{ invalid: errors.sTierDailyLimit }">
              <span class="field-label">S 级每日推送上限（1–10 条）</span>
              <NInputNumber
                v-model:value="form.sTierDailyLimit"
                size="small"
                :status="errors.sTierDailyLimit ? 'error' : undefined"
                @update:value="delete errors.sTierDailyLimit"
              />
              <span v-if="errors.sTierDailyLimit" class="field-error">
                {{ errors.sTierDailyLimit }}
              </span>
            </div>
          </div>

          <div class="row">
            <NSwitch v-model:value="form.sTierPushEnabled" size="small" />
            <span class="text-[13px]"
              >开启全市场 S 级重磅催化盘中钉钉推送（持仓暗雷预警独立豁免）</span
            >
          </div>
        </div>

        <div class="bento-inner flex flex-col gap-3">
          <h3 class="m-0 text-[14px] font-bold">6 大金融维度阈值微调</h3>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div class="field-item" :class="{ invalid: errors.commodity1dPctThreshold }">
              <span class="field-label">商品单日涨价阈值 %</span>
              <NInput
                v-model:value="form.commodity1dPctThreshold"
                size="small"
                :status="errors.commodity1dPctThreshold ? 'error' : undefined"
                :input-props="{ inputmode: 'decimal' }"
                @update:value="delete errors.commodity1dPctThreshold"
              />
              <span v-if="errors.commodity1dPctThreshold" class="field-error">
                {{ errors.commodity1dPctThreshold }}
              </span>
            </div>

            <div class="field-item" :class="{ invalid: errors.commodity5dPctThreshold }">
              <span class="field-label">商品 5 日涨价阈值 %</span>
              <NInput
                v-model:value="form.commodity5dPctThreshold"
                size="small"
                :status="errors.commodity5dPctThreshold ? 'error' : undefined"
                :input-props="{ inputmode: 'decimal' }"
                @update:value="delete errors.commodity5dPctThreshold"
              />
              <span v-if="errors.commodity5dPctThreshold" class="field-error">
                {{ errors.commodity5dPctThreshold }}
              </span>
            </div>

            <div class="field-item" :class="{ invalid: errors.receipt5dDropThreshold }">
              <span class="field-label">仓单 5 日去库阈值 %（负数）</span>
              <NInput
                v-model:value="form.receipt5dDropThreshold"
                size="small"
                :status="errors.receipt5dDropThreshold ? 'error' : undefined"
                :input-props="{ inputmode: 'decimal' }"
                @update:value="delete errors.receipt5dDropThreshold"
              />
              <span v-if="errors.receipt5dDropThreshold" class="field-error">
                {{ errors.receipt5dDropThreshold }}
              </span>
            </div>

            <div class="field-item" :class="{ invalid: errors.crowdingOverheatPct }">
              <span class="field-label">拥挤度过热分位阈值（70%–95%）</span>
              <NInputNumber
                v-model:value="form.crowdingOverheatPct"
                size="small"
                :status="errors.crowdingOverheatPct ? 'error' : undefined"
                @update:value="delete errors.crowdingOverheatPct"
              />
              <span v-if="errors.crowdingOverheatPct" class="field-error">
                {{ errors.crowdingOverheatPct }}
              </span>
            </div>

            <div class="field-item">
              <span class="field-label">拥挤度历史分位窗口</span>
              <NSelect
                v-model:value="form.crowdingWindowDays"
                size="small"
                :options="windowOptions"
              />
            </div>

            <div class="field-item" :class="{ invalid: errors.highPos10dPct }">
              <span class="field-label">高位防追高 10 日涨幅上限 %（10–40）</span>
              <NInputNumber
                v-model:value="form.highPos10dPct"
                size="small"
                :status="errors.highPos10dPct ? 'error' : undefined"
                @update:value="delete errors.highPos10dPct"
              />
              <span v-if="errors.highPos10dPct" class="field-error">
                {{ errors.highPos10dPct }}
              </span>
            </div>

            <div class="field-item" :class="{ invalid: errors.highPos20dPct }">
              <span class="field-label">高位防追高 20 日涨幅上限 %</span>
              <NInputNumber
                v-model:value="form.highPos20dPct"
                size="small"
                :status="errors.highPos20dPct ? 'error' : undefined"
                @update:value="delete errors.highPos20dPct"
              />
              <span v-if="errors.highPos20dPct" class="field-error">
                {{ errors.highPos20dPct }}
              </span>
            </div>

            <div class="field-item" :class="{ invalid: errors.unlockRatioThresholdPct }">
              <span class="field-label">30 天解禁比例阈值 %（1.0–20.0）</span>
              <NInput
                v-model:value="form.unlockRatioThresholdPct"
                size="small"
                :status="errors.unlockRatioThresholdPct ? 'error' : undefined"
                :input-props="{ inputmode: 'decimal' }"
                @update:value="delete errors.unlockRatioThresholdPct"
              />
              <span v-if="errors.unlockRatioThresholdPct" class="field-error">
                {{ errors.unlockRatioThresholdPct }}
              </span>
            </div>

            <div class="field-item" :class="{ invalid: errors.earningsBlindboxDays }">
              <span class="field-label">财报盲盒提前交易日（1–10 日）</span>
              <NInputNumber
                v-model:value="form.earningsBlindboxDays"
                size="small"
                :status="errors.earningsBlindboxDays ? 'error' : undefined"
                @update:value="delete errors.earningsBlindboxDays"
              />
              <span v-if="errors.earningsBlindboxDays" class="field-error">
                {{ errors.earningsBlindboxDays }}
              </span>
            </div>
          </div>
        </div>
      </div>

      <!-- 4. 全球 RSS 源列表管理 -->
      <div class="bento-inner flex flex-col gap-3">
        <h3 class="m-0 text-[14px] font-bold">预置与自定义 RSS 源管理</h3>

        <div class="grid grid-cols-1 md:grid-cols-12 gap-2 items-start">
          <div class="md:col-span-3 field-item" :class="{ invalid: rssErrors.name }">
            <NInput
              v-model:value="rssForm.name"
              size="small"
              placeholder="RSS 名称（如 AMD 官网）"
              :status="rssErrors.name ? 'error' : undefined"
              @update:value="delete rssErrors.name"
            />
            <span v-if="rssErrors.name" class="field-error">{{
              rssErrors.name
            }}</span>
          </div>
          <div class="md:col-span-5 field-item" :class="{ invalid: rssErrors.url }">
            <NInput
              v-model:value="rssForm.url"
              size="small"
              placeholder="https://example.com/rss.xml"
              :status="rssErrors.url ? 'error' : undefined"
              @update:value="delete rssErrors.url"
            />
            <span v-if="rssErrors.url" class="field-error">{{
              rssErrors.url
            }}</span>
          </div>
          <div class="md:col-span-2">
            <NInput
              v-model:value="rssForm.category"
              size="small"
              placeholder="分类"
            />
          </div>
          <div class="md:col-span-2">
            <NButton
              size="small"
              type="primary"
              block
              :disabled="desk.busy"
              @click="addRssSource"
            >
              <template #icon><Plus :size="13" /></template>
              新增 RSS
            </NButton>
          </div>
        </div>

        <div class="flex flex-col gap-2">
          <div
            v-for="rss in data.rssSources"
            :key="rss.id"
            class="p-2.5 rounded-lg bg-[var(--paper)] border border-[var(--line)] row justify-between"
          >
            <div class="row min-w-0">
              <NSwitch
                :value="rss.enabled"
                size="small"
                @update:value="(v: boolean) => toggleRssEnabled(rss, v)"
              />
              <span class="font-semibold text-[13px]">{{ rss.name }}</span>
              <NTag size="tiny" :bordered="false">
                {{ rss.isPreset ? "预置" : "自定义" }} · {{ rss.category }}
              </NTag>
              <NTag
                v-if="rss.consecutiveFailures >= 3"
                size="tiny"
                type="warning"
                :bordered="false"
              >
                近 {{ rss.consecutiveFailures }} 次抓取失败
              </NTag>
              <span class="muted-text text-[12px] truncate max-w-[300px]">{{
                rss.url
              }}</span>
            </div>

            <div class="row">
              <NButton
                size="tiny"
                secondary
                :loading="testingSource[`RSS_${rss.id}`]"
                @click="runSourceTest('RSS', rss.id)"
              >
                <template #icon><RefreshCw :size="11" /></template>
                体检
              </NButton>
              <NButton
                v-if="!rss.isPreset"
                size="tiny"
                quaternary
                type="error"
                @click="deleteRssTarget = rss"
              >
                <template #icon><Trash2 :size="12" /></template>
                删除
              </NButton>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 恢复默认阈值确认弹窗 -->
    <NModal
      :show="resetModalOpen"
      preset="dialog"
      type="warning"
      title="恢复 V2.0 推荐默认值"
      positive-text="确认恢复"
      negative-text="取消"
      @positive-click="confirmResetDefaults"
      @negative-click="resetModalOpen = false"
      @close="resetModalOpen = false"
    >
      <p class="m-0">确定将 V2.0 全部风口与 6 维度阈值恢复为系统推荐默认值？</p>
    </NModal>

    <!-- 删除自定义 RSS 确认弹窗 -->
    <NModal
      :show="Boolean(deleteRssTarget)"
      preset="dialog"
      type="warning"
      title="移除 RSS 源确认"
      positive-text="确认移除"
      negative-text="取消"
      @positive-click="confirmDeleteRss"
      @negative-click="deleteRssTarget = null"
      @close="deleteRssTarget = null"
    >
      <p v-if="deleteRssTarget" class="m-0">
        确定移除 RSS 源「{{ deleteRssTarget.name }}」？
      </p>
    </NModal>
  </section>
</template>
