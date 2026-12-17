<script setup lang="ts">
import { ref, computed, watch, nextTick } from "vue";
import {
  NModal,
  NButton,
  NInput,
  NSelect,
  NDatePicker,
  NCheckbox,
  NAlert,
  NTag,
} from "naive-ui";
import { RefreshCw, Save, X } from "@lucide/vue";
import { api, resource, useDesk, date, Fault, type Seed } from "./api";
import type {
  TradeSide,
  PortfolioTradeCreateRequest,
  FeePreviewApiResponse,
} from "./contract";
import { prefill, validate, priceValid, checkPrice, lines } from "./rules";
import Search from "./Search.vue";
import State from "./State.vue";

const { order } = defineProps<{
  order: { seed: Seed; side: TradeSide | "risk" };
}>();

const desk = useDesk();
const modalHost = ref<HTMLDivElement>();
const risk = order.side === "risk";

const { data, loading, error, retry } = resource(() =>
  Promise.all([api("getPortfolioOverview"), api("getSettings")]),
);

const f = ref<PortfolioTradeCreateRequest>(
  prefill(order.seed, order.side === "SELL" ? "SELL" : "BUY"),
);
const sharesText = ref(String(f.value.shares ?? ""));
const name = ref(order.seed.name);
const trailing = ref(false);

const holding = computed(() =>
  data.value?.[0].positions.find((p) => p.code === f.value.code),
);

const sellableOptions = computed(() =>
  (data.value?.[0].positions ?? [])
    .filter((p) => p.sellableShares)
    .map((p) => ({
      value: p.code,
      label: `${p.name} · 可卖 ${p.sellableShares} 股`,
    })),
);

const lower = computed(
  () =>
    holding.value &&
    Number(f.value.stopLossPrice) < +holding.value.stopLossPrice,
);

const errors = ref<Record<string, string>>({});
const saving = ref(false);
const auto = ref(false);
const feeIncluded = ref(false);
const fees = ref<FeePreviewApiResponse["data"]>();
const feeError = ref("");
const attempt = ref(0);

watch(
  feeIncluded,
  (checked) => {
    delete errors.value.totalFeeOverride;
    if (checked && !risk && f.value.side === "BUY") {
      f.value.totalFeeOverride = "0.00";
    } else {
      delete f.value.totalFeeOverride;
    }
  },
  { flush: "sync" },
);

function pick(seed: Seed, side: TradeSide = f.value.side) {
  const p = data.value?.[0].positions.find((x) => x.code === seed.code);
  feeIncluded.value = false;
  name.value = seed.name ?? p?.name;
  errors.value = {};
  f.value = prefill(seed, side, p);
  sharesText.value = String(f.value.shares ?? "");
  trailing.value = p?.trailingEnabled ?? false;
  auto.value = !p && !seed.stopLossPrice && !seed.targetPrice;
  defaults();
}

watch(data, () => pick(order.seed));

function switchSide(side: TradeSide) {
  if (side === f.value.side) return;
  const selected = holding.value;
  pick(
    selected && (side === "BUY" || selected.sellableShares > 0) ? selected : {},
    side,
  );
}

function defaults() {
  if (auto.value && priceValid(f.value.price) && data.value)
    Object.assign(f.value, lines(f.value.price, data.value[1]));
}

function onPriceInput(v: string) {
  f.value.price = v.trim();
  nextTick(defaults);
}

function onSharesInput(v: string) {
  sharesText.value = v;
  const trimmed = v.trim();
  f.value.shares = trimmed === "" ? NaN : Number(trimmed);
}

function onFeeInput(v: string) {
  if (!feeIncluded.value) {
    f.value.totalFeeOverride = v || null;
  }
}

watch(
  () => f.value.stopLossPrice,
  () => (f.value.allowLowerStopLoss = false),
);

watch(
  () => [f.value.side, f.value.price, f.value.shares, attempt.value],
  (_, __, cancel) => {
    fees.value = undefined;
    feeError.value = "";
    if (feeIncluded.value && !risk && f.value.side === "BUY") {
      f.value.totalFeeOverride = "0.00";
      delete errors.value.totalFeeOverride;
    } else {
      delete f.value.totalFeeOverride;
    }
    const { side, price, shares } = f.value;
    if (!risk && side === "BUY") {
      const fields = validate(f.value, holding.value);
      for (const key of ["price", "shares"]) {
        if (fields[key]) errors.value[key] = fields[key];
        else delete errors.value[key];
      }
      if (fields.price || fields.shares) {
        delete errors.value.form;
        return;
      }
    }
    if (
      risk ||
      !priceValid(price) ||
      !Number.isSafeInteger(shares) ||
      shares < 1
    )
      return;
    let active = true;
    const timer = setTimeout(async () => {
      try {
        const result = await api("previewTradeFee", {
          body: { side, price, shares },
        });
        if (active) {
          fees.value = result;
          if (errors.value.form === "请等待税费预览完成")
            delete errors.value.form;
        }
      } catch {
        if (active) feeError.value = "税费预览失败";
      }
    }, 180);
    cancel(() => {
      clearTimeout(timer);
      active = false;
    });
  },
  { immediate: true, flush: "sync" },
);

function focus() {
  nextTick(() =>
    (
      document.querySelector<HTMLElement>(".n-modal .invalid input") ??
      modalHost.value?.querySelector<HTMLElement>(".invalid input")
    )?.focus(),
  );
}

function close() {
  if (!saving.value) desk.trade = undefined;
}

async function save() {
  if (saving.value) return;
  const v = f.value;
  errors.value = risk ? {} : validate(v, holding.value);
  if (risk) {
    const stopErr = checkPrice(v.stopLossPrice, "铁律止损价");
    const targetErr = checkPrice(v.targetProfitPrice, "第一目标止盈价");
    if (stopErr) errors.value.stopLossPrice = stopErr;
    else if (lower.value && !v.allowLowerStopLoss)
      errors.value.stopLossPrice = "请确认主动下调止损价";
    if (targetErr) errors.value.targetProfitPrice = targetErr;
    else if (
      !stopErr &&
      Number(v.targetProfitPrice) <= Number(v.stopLossPrice)
    )
      errors.value.targetProfitPrice = "目标价须高于止损价";
  }
  if (Object.keys(errors.value).length) return focus();
  if (!risk && !fees.value) {
    errors.value.form = "请等待税费预览完成";
    return;
  }
  saving.value = true;
  try {
    if (risk) {
      await api("updatePositionDiscipline", {
        code: v.code,
        body: {
          stopLossPrice: v.stopLossPrice!,
          targetProfitPrice: v.targetProfitPrice!,
          trailingEnabled: trailing.value,
        },
      });
      desk.tell("风险线已更新");
    } else {
      const { trade: t } = await api("createPortfolioTrade", { body: v });
      desk.tell(
        t.side === "BUY"
          ? "已登记买入 " +
              t.name +
              " " +
              t.shares +
              " 股，已自动加入盘中 30–60 秒实盘盯盘队列"
          : "已登记卖出 " +
              t.name +
              " " +
              t.shares +
              " 股，本次真实净盈亏 " +
              (t.realizedNetPnl ?? "—") +
              " 元（已扣佣金与印花税）",
      );
    }
    desk.revision++;
    desk.trade = undefined;
  } catch (e) {
    errors.value = {
      ...(e instanceof Fault ? e.fields : {}),
      form:
        e instanceof Fault &&
        e.code === "T1_INSUFFICIENT" &&
        holding.value &&
        e.message === "今日可卖股数不足"
          ? "当前可卖股数为 " +
            holding.value.sellableShares +
            " 股，另有 " +
            holding.value.frozenShares +
            " 股为今日新买受 T+1 限制，次一交易日方可卖出"
          : (e as Error).message,
    };
    focus();
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <div ref="modalHost">
    <NModal
      :show="true"
      :mask-closable="!saving"
      :close-on-esc="!saving"
      preset="card"
      :title="risk ? '调整风险线' : '5 秒记一笔实盘'"
      style="width: min(540px, 94vw)"
      @update:show="(v: boolean) => !v && close()"
    >
      <template #header-extra>
        <NButton
          size="tiny"
          quaternary
          :disabled="saving"
          aria-label="关闭"
          @click="close"
        >
          <template #icon><X :size="15" /></template>
          关闭
        </NButton>
      </template>

      <State :loading="loading" :error="error" :retry="retry" />

      <form v-if="data" novalidate @submit.prevent="save">
        <div v-if="!risk" class="row mb-3">
          <NButton
            size="small"
            :type="f.side === 'BUY' ? 'primary' : 'default'"
            :secondary="f.side !== 'BUY'"
            :disabled="saving"
            @click="switchSide('BUY')"
          >
            买入 / 加仓
          </NButton>
          <NButton
            size="small"
            :type="f.side === 'SELL' ? 'primary' : 'default'"
            :secondary="f.side !== 'SELL'"
            :disabled="saving"
            @click="switchSide('SELL')"
          >
            卖出
          </NButton>
        </div>

        <div class="field-item mb-3" :class="{ invalid: errors.code }">
          <div v-if="name || f.code" class="row mb-1">
            <span class="font-bold">{{ name }}</span>
            <span class="muted-text num">{{ f.code }}</span>
          </div>

          <Search
            v-if="!risk && f.side === 'BUY'"
            @pick="pick"
            @typing="
              f.code = '';
              name = '';
            "
          />

          <NSelect
            v-if="f.side === 'SELL'"
            :value="f.code || null"
            :options="sellableOptions"
            placeholder="请选择可卖持仓"
            aria-label="可卖持仓"
            :disabled="saving"
            @update:value="
              (val: string) =>
                pick(data?.[0].positions.find((p) => p.code === val) ?? {})
            "
          />

          <span v-if="errors.code" class="field-error">{{ errors.code }}</span>
        </div>

        <NTag
          v-if="holding"
          size="small"
          :bordered="false"
          class="mb-3 num"
        >
          今日可卖 {{ holding.sellableShares }} 股 / T+1 冻结
          {{ holding.frozenShares }} 股 · 原止损 {{ holding.stopLossPrice }}
        </NTag>

        <div class="numbers grid grid-cols-1 sm:grid-cols-2 gap-3 my-3">
          <template v-if="!risk">
            <div class="field-item" :class="{ invalid: errors.price }">
              <span class="field-label">成交价格（元）</span>
              <NInput
                :value="f.price"
                :disabled="saving"
                :status="errors.price ? 'error' : undefined"
                :input-props="{
                  inputmode: 'decimal',
                  'aria-label': '成交价格（元）',
                }"
                @update:value="onPriceInput"
              />
              <span v-if="errors.price" class="field-error">{{
                errors.price
              }}</span>
            </div>

            <div class="field-item" :class="{ invalid: errors.shares }">
              <span class="field-label">成交股数（股）</span>
              <NInput
                :value="sharesText"
                :disabled="saving"
                :status="errors.shares ? 'error' : undefined"
                :input-props="{
                  inputmode: 'numeric',
                  'aria-label': '成交股数（股）',
                }"
                @update:value="onSharesInput"
              />
              <span v-if="errors.shares" class="field-error">{{
                errors.shares
              }}</span>
            </div>

            <div class="field-item" :class="{ invalid: errors.tradeDate }">
              <span class="field-label">成交日期</span>
              <NDatePicker
                type="date"
                value-format="yyyy-MM-dd"
                :formatted-value="f.tradeDate || null"
                :disabled="saving"
                :status="errors.tradeDate ? 'error' : undefined"
                @update:formatted-value="
                  (v: string | null) => (f.tradeDate = v ?? '')
                "
              />
              <span v-if="errors.tradeDate" class="field-error">{{
                errors.tradeDate
              }}</span>
            </div>

            <div
              class="field-item"
              :class="{ invalid: errors.totalFeeOverride }"
            >
              <span class="field-label">交易税费（元）</span>
              <NInput
                :value="
                  feeIncluded
                    ? '0.00'
                    : (f.totalFeeOverride ?? fees?.totalFee ?? '')
                "
                :disabled="saving || feeIncluded || !fees"
                :status="errors.totalFeeOverride ? 'error' : undefined"
                :input-props="{
                  inputmode: 'decimal',
                  'aria-label': '交易税费（元）',
                }"
                @update:value="onFeeInput"
              />
              <span v-if="errors.totalFeeOverride" class="field-error">{{
                errors.totalFeeOverride
              }}</span>
            </div>
          </template>

          <template v-if="f.side === 'BUY'">
            <div class="field-item" :class="{ invalid: errors.stopLossPrice }">
              <span class="field-label">铁律止损价</span>
              <NInput
                :value="f.stopLossPrice ?? ''"
                :disabled="saving"
                :status="errors.stopLossPrice ? 'error' : undefined"
                :input-props="{
                  inputmode: 'decimal',
                  'aria-label': '铁律止损价',
                }"
                @update:value="
                  (v: string) => {
                    f.stopLossPrice = v.trim();
                    auto = false;
                  }
                "
              />
              <span v-if="errors.stopLossPrice" class="field-error">{{
                errors.stopLossPrice
              }}</span>
            </div>

            <div
              class="field-item"
              :class="{ invalid: errors.targetProfitPrice }"
            >
              <span class="field-label">第一目标止盈价</span>
              <NInput
                :value="f.targetProfitPrice ?? ''"
                :disabled="saving"
                :status="errors.targetProfitPrice ? 'error' : undefined"
                :input-props="{
                  inputmode: 'decimal',
                  'aria-label': '第一目标止盈价',
                }"
                @update:value="
                  (v: string) => {
                    f.targetProfitPrice = v.trim();
                    auto = false;
                  }
                "
              />
              <span v-if="errors.targetProfitPrice" class="field-error">{{
                errors.targetProfitPrice
              }}</span>
            </div>
          </template>
        </div>

        <!-- DO-2026-0008 BUY 模式按券商含费成本价录入开关 -->
        <div v-if="!risk && f.side === 'BUY'" class="fee-toggle">
          <NCheckbox v-model:checked="feeIncluded" :disabled="saving">
            按券商含费成本价录入（税费自动置 0，不重复计费）
          </NCheckbox>
        </div>

        <div v-if="lower && f.side === 'BUY'" class="my-2">
          <NCheckbox v-model:checked="f.allowLowerStopLoss" :disabled="saving">
            我确认主动下调止损价
          </NCheckbox>
        </div>

        <div v-if="risk" class="my-2">
          <NCheckbox v-model:checked="trailing" :disabled="saving">
            开启移动止盈
          </NCheckbox>
        </div>

        <template v-else>
          <div v-if="fees" class="bento-inner my-2 text-[12px] num">
            <template v-if="feeIncluded">
              成交额 {{ fees.grossAmount }} · 实计税费 0.00（已勾选含费成本价，不重复计费）
            </template>
            <template v-else>
              成交额 {{ fees.grossAmount }} · 佣金 {{ fees.commission }} ·
              过户费 {{ fees.transferFee }} · 印花税 {{ fees.stampDuty }}
            </template>
          </div>
          <div v-else-if="feeError" class="my-2">
            <NButton size="small" secondary type="warning" @click="attempt++">
              <template #icon><RefreshCw :size="13" /></template>
              {{ feeError }}，重试
            </NButton>
          </div>

          <div class="field-item mt-2">
            <span class="field-label">备注（最多 100 字）</span>
            <NInput
              v-model:value="f.note"
              :maxlength="100"
              :disabled="saving"
              placeholder="可选记录买入逻辑或情绪纪律"
              :input-props="{ 'aria-label': '备注（最多 100 字）' }"
            />
          </div>
        </template>

        <NAlert v-if="errors.form" type="error" class="mt-3" role="alert">
          {{ errors.form }}
        </NAlert>

        <NButton
          attr-type="submit"
          type="primary"
          block
          class="mt-4"
          :loading="saving"
          :disabled="saving"
        >
          <template #icon><Save :size="15" /></template>
          {{ saving ? "正在保存…" : risk ? "保存纪律" : "保存记账" }}
        </NButton>
      </form>
    </NModal>
  </div>
</template>
