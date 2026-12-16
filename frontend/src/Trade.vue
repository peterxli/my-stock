<script setup lang="ts">
import { ref, computed, watch, nextTick, onMounted } from "vue";
import { api, resource, useDesk, date, Fault, type Seed } from "./api";
import type {
  TradeSide,
  PortfolioTradeCreateRequest,
  FeePreviewApiResponse,
} from "./contract";
import { prefill, validate, cash, lines } from "./rules";
import Search from "./Search.vue";
import State from "./State.vue";
const { order } = defineProps<{
  order: { seed: Seed; side: TradeSide | "risk" };
}>();
const desk = useDesk(),
  modal = ref<HTMLDialogElement>(),
  risk = order.side === "risk";
const { data, loading, error, retry } = resource(() =>
  Promise.all([api("getPortfolioOverview"), api("getSettings")]),
);
const f = ref<PortfolioTradeCreateRequest>(
    prefill(order.seed, order.side === "SELL" ? "SELL" : "BUY"),
  ),
  name = ref(order.seed.name),
  trailing = ref(false);
const holding = computed(() =>
  data.value?.[0].positions.find((p) => p.code === f.value.code),
);
const lower = computed(
  () =>
    holding.value &&
    Number(f.value.stopLossPrice) < +holding.value.stopLossPrice,
);
const errors = ref<Record<string, string>>({}),
  saving = ref(false),
  auto = ref(false);
const fees = ref<FeePreviewApiResponse["data"]>(),
  feeError = ref(""),
  attempt = ref(0);
onMounted(() => modal.value?.showModal());
function pick(seed: Seed, side: TradeSide = f.value.side) {
  const p = data.value?.[0].positions.find((x) => x.code === seed.code);
  name.value = seed.name ?? p?.name;
  errors.value = {};
  f.value = prefill(seed, side, p);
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
  if (auto.value && cash(f.value.price) && data.value)
    Object.assign(f.value, lines(f.value.price, data.value[1]));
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
    delete f.value.totalFeeOverride;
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
    if (risk || !cash(price) || !Number.isSafeInteger(shares) || shares < 1)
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
    modal.value
      ?.querySelector<HTMLElement>(".invalid input,.invalid select")
      ?.focus(),
  );
}
async function save() {
  if (saving.value) return;
  const v = f.value;
  errors.value = risk ? {} : validate(v, holding.value);
  if (risk) {
    if (!cash(v.stopLossPrice)) errors.value.stopLossPrice = "请填写有效止损价";
    if (
      !cash(v.targetProfitPrice) ||
      Number(v.targetProfitPrice) <= Number(v.stopLossPrice)
    )
      errors.value.targetProfitPrice = "目标价须高于止损价";
    if (lower.value && !v.allowLowerStopLoss)
      errors.value.stopLossPrice = "请确认主动下调止损价";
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
  <dialog ref="modal" @cancel.prevent="!saving && (desk.trade = undefined)">
    <div class="row justify-between">
      <h3>{{ risk ? "调整风险线" : "5 秒记一笔实盘" }}</h3>
      <button :disabled="saving" @click="desk.trade = undefined">关闭</button>
    </div>
    <State :loading :error :retry />
    <form v-if="data" @submit.prevent="save" novalidate>
      <fieldset :disabled="saving">
        <div v-if="!risk" class="row my-3">
          <button
            type="button"
            :class="{ primary: f.side === 'BUY' }"
            @click="switchSide('BUY')"
          >
            买入 / 加仓</button
          ><button
            type="button"
            :class="{ primary: f.side === 'SELL' }"
            @click="switchSide('SELL')"
          >
            卖出
          </button>
        </div>
        <div :class="{ invalid: errors.code }">
          <b>{{ name }} {{ f.code }}</b>
          <Search
            v-if="!risk && f.side === 'BUY'"
            @pick="pick"
            @typing="
              f.code = '';
              name = '';
            "
          />
          <select
            v-if="f.side === 'SELL'"
            aria-label="可卖持仓"
            :value="f.code"
            @change="
              pick(
                data[0].positions.find(
                  (p) => p.code === ($event.target as HTMLSelectElement).value,
                ) ?? {},
              )
            "
          >
            <option value="">请选择可卖持仓</option>
            <option
              v-for="p in data[0].positions.filter((p) => p.sellableShares)"
              :value="p.code"
            >
              {{ p.name }} · 可卖 {{ p.sellableShares }} 股
            </option></select
          ><small>{{ errors.code }}</small>
        </div>
        <p v-if="holding">
          今日可卖 {{ holding.sellableShares }} 股 / T+1 冻结
          {{ holding.frozenShares }} 股 · 原止损 {{ holding.stopLossPrice }}
        </p>
        <div class="numbers">
          <template v-if="!risk"
            ><label :class="{ invalid: errors.price }"
              >成交价格（元）<input
                v-model.trim="f.price"
                inputmode="decimal"
                @input="nextTick(defaults)"
              /><small>{{ errors.price }}</small></label
            >
            <label :class="{ invalid: errors.shares }"
              >成交股数（股）<input
                type="number"
                min="1"
                step="1"
                inputmode="numeric"
                v-model.number="f.shares"
              /><small>{{ errors.shares }}</small></label
            >
            <label :class="{ invalid: errors.tradeDate }"
              >成交日期<input
                type="date"
                v-model="f.tradeDate"
                :max="date()"
              /><small>{{ errors.tradeDate }}</small></label
            >
            <label :class="{ invalid: errors.totalFeeOverride }"
              >交易税费（元）<input
                inputmode="decimal"
                :value="f.totalFeeOverride ?? fees?.totalFee"
                :disabled="!fees"
                @input="
                  f.totalFeeOverride =
                    ($event.target as HTMLInputElement).value || null
                "
              /><small>{{ errors.totalFeeOverride }}</small></label
            ></template
          >
          <template v-if="f.side === 'BUY'"
            ><label :class="{ invalid: errors.stopLossPrice }"
              >铁律止损价<input
                inputmode="decimal"
                v-model="f.stopLossPrice"
                @input="auto = false"
              /><small>{{ errors.stopLossPrice }}</small></label
            >
            <label :class="{ invalid: errors.targetProfitPrice }"
              >第一目标止盈价<input
                inputmode="decimal"
                v-model="f.targetProfitPrice"
                @input="auto = false"
              /><small>{{ errors.targetProfitPrice }}</small></label
            ></template
          >
        </div>
        <label class="hint" v-if="lower && f.side === 'BUY'"
          ><input
            type="checkbox"
            v-model="f.allowLowerStopLoss"
          />我确认主动下调止损价</label
        >
        <label v-if="risk"
          ><input type="checkbox" v-model="trailing" />开启移动止盈</label
        >
        <template v-else
          ><p v-if="fees">
            成交额 {{ fees.grossAmount }} · 佣金 {{ fees.commission }} · 过户费
            {{ fees.transferFee }} · 印花税 {{ fees.stampDuty }}
          </p>
          <button type="button" v-else-if="feeError" @click="attempt++">
            {{ feeError }}，重试
          </button>
          <label
            >备注（最多 100 字）<input
              maxlength="100"
              v-model="f.note" /></label
        ></template>
        <p class="danger" v-if="errors.form">{{ errors.form }}</p>
        <button class="primary w-full mt-3">
          {{ saving ? "正在保存…" : risk ? "保存纪律" : "保存记账" }}
        </button>
      </fieldset>
    </form>
  </dialog>
</template>
