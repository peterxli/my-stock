<script setup lang="ts">
import { nextTick, ref, watch } from "vue";
import {
  NButton,
  NInput,
  NModal,
  NRadioButton,
  NRadioGroup,
  NTag,
} from "naive-ui";
import { Cpu, RotateCcw, Save } from "@lucide/vue";
import { Fault, resource, useDesk, v3Api } from "./api";
import { checkV3Settings } from "./rules";
import { strategyStyles } from "./labels";
import type {
  StrategyStyle,
  V3EngineSettingsDto,
  V3EngineSettingsUpdateRequest,
} from "./contract";
import State from "./State.vue";

const desk = useDesk();
const { data, loading, error, retry } = resource(() => v3Api.getSettings());

interface V3Draft {
  strategyStyle: StrategyStyle;
  quotaGreen: string;
  quotaYellow: string;
  quotaRed: string;
  redPositionScalePct: string;
  wideNetSize: string;
  stopCorridorMinPct: string;
  stopCorridorMaxPct: string;
  breakoutP80WeightPct: string;
  minRrBalanced: string;
  minRrConservative: string;
  minRrAggressive: string;
  maxLlmCallsPerRun: string;
  maxPerSector: string;
  breakoutGapAbortPct: string;
}

const draft = ref<V3Draft>({
  strategyStyle: "BALANCED",
  quotaGreen: "5",
  quotaYellow: "4",
  quotaRed: "2",
  redPositionScalePct: "50",
  wideNetSize: "35",
  stopCorridorMinPct: "3.0",
  stopCorridorMaxPct: "8.0",
  breakoutP80WeightPct: "50",
  minRrBalanced: "1.2",
  minRrConservative: "1.5",
  minRrAggressive: "1.1",
  maxLlmCallsPerRun: "10",
  maxPerSector: "2",
  breakoutGapAbortPct: "2.0",
});

const errors = ref<Record<string, string>>({});
const resetModalOpen = ref(false);
const panelRef = ref<HTMLElement>();

const styleOptions = (
  Object.entries(strategyStyles) as [StrategyStyle, string][]
).map(([value, label]) => ({ value, label }));

function populate(dto: V3EngineSettingsDto) {
  draft.value = {
    strategyStyle: dto.strategyStyle,
    quotaGreen: String(dto.quotaGreen),
    quotaYellow: String(dto.quotaYellow),
    quotaRed: String(dto.quotaRed),
    redPositionScalePct: String(dto.redPositionScalePct),
    wideNetSize: String(dto.wideNetSize),
    stopCorridorMinPct: String(dto.stopCorridorMinPct),
    stopCorridorMaxPct: String(dto.stopCorridorMaxPct),
    breakoutP80WeightPct: String(dto.breakoutP80WeightPct),
    minRrBalanced: String(dto.minRrBalanced),
    minRrConservative: String(dto.minRrConservative),
    minRrAggressive: String(dto.minRrAggressive),
    maxLlmCallsPerRun: String(dto.maxLlmCallsPerRun),
    maxPerSector: String(dto.maxPerSector),
    breakoutGapAbortPct: String(dto.breakoutGapAbortPct),
  };
  errors.value = {};
}

watch(data, (dto) => {
  if (dto) populate(dto);
});

function parseIntStrict(raw: string): number {
  const t = raw.trim();
  if (!/^-?\d+$/.test(t)) return NaN;
  return Number(t);
}

function buildPayload(): V3EngineSettingsUpdateRequest {
  return {
    strategyStyle: draft.value.strategyStyle,
    quotaGreen: parseIntStrict(draft.value.quotaGreen),
    quotaYellow: parseIntStrict(draft.value.quotaYellow),
    quotaRed: parseIntStrict(draft.value.quotaRed),
    redPositionScalePct: parseIntStrict(draft.value.redPositionScalePct),
    wideNetSize: parseIntStrict(draft.value.wideNetSize),
    stopCorridorMinPct: draft.value.stopCorridorMinPct.trim(),
    stopCorridorMaxPct: draft.value.stopCorridorMaxPct.trim(),
    breakoutP80WeightPct: parseIntStrict(draft.value.breakoutP80WeightPct),
    minRrBalanced: draft.value.minRrBalanced.trim(),
    minRrConservative: draft.value.minRrConservative.trim(),
    minRrAggressive: draft.value.minRrAggressive.trim(),
    maxLlmCallsPerRun: parseIntStrict(draft.value.maxLlmCallsPerRun),
    maxPerSector: parseIntStrict(draft.value.maxPerSector),
    breakoutGapAbortPct: draft.value.breakoutGapAbortPct.trim(),
  };
}

function validateLive(touchedKey?: keyof V3Draft) {
  const allErrs = checkV3Settings(buildPayload());
  if (!touchedKey) {
    errors.value = allErrs;
    return;
  }
  const relatedKeys: (keyof V3Draft)[] =
    touchedKey === "quotaGreen" ||
    touchedKey === "quotaYellow" ||
    touchedKey === "quotaRed"
      ? ["quotaGreen", "quotaYellow", "quotaRed"]
      : touchedKey === "stopCorridorMinPct" ||
          touchedKey === "stopCorridorMaxPct"
        ? ["stopCorridorMinPct", "stopCorridorMaxPct"]
        : [touchedKey];

  const next = { ...errors.value };
  for (const k of relatedKeys) {
    if (allErrs[k]) next[k] = allErrs[k];
    else delete next[k];
  }
  errors.value = next;
}

function updateField(k: keyof V3Draft, val: string) {
  (draft.value as Record<string, string>)[k] = val;
  validateLive(k);
}

function focusFirstError() {
  nextTick(() => {
    const scope = panelRef.value ?? document;
    const invalidEl = scope.querySelector<HTMLElement>(".invalid");
    if (!invalidEl) return;
    invalidEl.scrollIntoView?.({ behavior: "smooth", block: "center" });
    invalidEl.querySelector<HTMLInputElement>("input")?.focus();
  });
}

function saveV3Settings() {
  const payload = buildPayload();
  const errs = checkV3Settings(payload);
  errors.value = errs;
  if (Object.keys(errs).length) {
    focusFirstError();
    return;
  }
  desk.act(async () => {
    try {
      data.value = await v3Api.updateSettings(payload);
      return "V3.0 两级 AI 投委会与双风格引擎配置已保存";
    } catch (e) {
      if (e instanceof Fault) {
        errors.value = e.fields;
        focusFirstError();
      }
      throw e;
    }
  });
}

function confirmReset() {
  resetModalOpen.value = false;
  desk.act(async () => {
    data.value = await v3Api.resetSettings();
    return "V3.0 引擎参数已全部恢复为系统推荐默认值";
  });
}

const group1Fields: {
  field: keyof V3Draft;
  label: string;
  hint: string;
  inputmode: "numeric" | "decimal";
}[] = [
  {
    field: "quotaGreen",
    label: "绿灯每日精选配额上限（只）",
    hint: "范围 2–6，默认 5",
    inputmode: "numeric",
  },
  {
    field: "quotaYellow",
    label: "黄灯每日精选配额上限（只）",
    hint: "范围 1–5，默认 4",
    inputmode: "numeric",
  },
  {
    field: "quotaRed",
    label: "红灯每日精选配额上限（只）",
    hint: "范围 0–2，默认 2（须满足 红≤黄≤绿）",
    inputmode: "numeric",
  },
  {
    field: "redPositionScalePct",
    label: "红灯轻仓试错仓位折算比例（%）",
    hint: "范围 20–60，默认 50（即仓位减半）",
    inputmode: "numeric",
  },
];

const group2Fields: {
  field: keyof V3Draft;
  label: string;
  hint: string;
  inputmode: "numeric" | "decimal";
}[] = [
  {
    field: "wideNetSize",
    label: "宽网海选候选池数量（只）",
    hint: "范围 20–50，默认 35",
    inputmode: "numeric",
  },
  {
    field: "stopCorridorMinPct",
    label: "动态支撑止损走廊下限（%）",
    hint: "范围 2.0–5.0，默认 3.0，须低于上限",
    inputmode: "decimal",
  },
  {
    field: "stopCorridorMaxPct",
    label: "动态支撑止损走廊上限（%）",
    hint: "范围 5.0–12.0，默认 8.0",
    inputmode: "decimal",
  },
  {
    field: "breakoutP80WeightPct",
    label: "突破型有效目标价 P80 权重（%）",
    hint: "范围 0–80，默认 50（即 0.5×P50 + 0.5×P80）",
    inputmode: "numeric",
  },
  {
    field: "minRrBalanced",
    label: "均衡波段盈亏比底线",
    hint: "范围 1.0–3.0，默认 1.2",
    inputmode: "decimal",
  },
  {
    field: "minRrConservative",
    label: "保守稳健盈亏比底线",
    hint: "范围 1.0–3.0，默认 1.5",
    inputmode: "decimal",
  },
  {
    field: "minRrAggressive",
    label: "进取猎手盈亏比底线",
    hint: "范围 1.0–3.0，默认 1.1",
    inputmode: "decimal",
  },
];

const group3Fields: {
  field: keyof V3Draft;
  label: string;
  hint: string;
  inputmode: "numeric" | "decimal";
}[] = [
  {
    field: "maxLlmCallsPerRun",
    label: "单轮 LLM 最大调用次数上限（次）",
    hint: "范围 4–15，默认 10",
    inputmode: "numeric",
  },
  {
    field: "maxPerSector",
    label: "同一细分板块最多入选只数（只）",
    hint: "范围 1–3，默认 2（行业集中度风控）",
    inputmode: "numeric",
  },
  {
    field: "breakoutGapAbortPct",
    label: "突破型次日跳空放弃阈值（%）",
    hint: "范围 1.0–5.0（最多 1 位小数），默认 2.0",
    inputmode: "decimal",
  },
];
</script>

<template>
  <section
    ref="panelRef"
    class="bento-card mt-5 flex flex-col gap-4 v3-settings-panel"
  >
    <div class="row justify-between">
      <div class="row gap-2">
        <Cpu :size="18" class="brand-text" />
        <h3 class="m-0 text-[16px] font-bold">
          V3.0 两级 AI 投委会与双风格引擎配置
        </h3>
        <NTag size="small" type="info" :bordered="false">V3.0 主引擎</NTag>
      </div>

      <NButton
        size="small"
        secondary
        :disabled="desk.busy"
        @click="resetModalOpen = true"
      >
        <template #icon><RotateCcw :size="13" /></template>
        恢复 V3.0 推荐默认值
      </NButton>
    </div>

    <State :loading="loading" :error="error" :retry="retry" />

    <form
      v-if="data"
      class="flex flex-col gap-4"
      autocomplete="off"
      novalidate
      @submit.prevent="saveV3Settings"
    >
      <!-- 分组 1：作战风格与配额 -->
      <div class="bento-inner flex flex-col gap-3">
        <div class="font-semibold text-[14px]">一、作战风格与配额</div>
        <div
          class="field-item"
          :class="{ invalid: errors.strategyStyle }"
          data-field="strategyStyle"
        >
          <span class="field-label">默认作战风格 *</span>
          <NRadioGroup
            :value="draft.strategyStyle"
            size="small"
            name="v3-default-strategy-style"
            :disabled="desk.busy"
            @update:value="
              (v: StrategyStyle) => updateField('strategyStyle', v)
            "
          >
            <NRadioButton
              v-for="opt in styleOptions"
              :key="opt.value"
              :value="opt.value"
              :label="opt.label"
            />
          </NRadioGroup>
          <span v-if="errors.strategyStyle" class="field-error">{{
            errors.strategyStyle
          }}</span>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div
            v-for="f in group1Fields"
            :key="f.field"
            class="field-item"
            :class="{ invalid: errors[f.field] }"
            :data-field="f.field"
          >
            <span class="field-label">{{ f.label }} *</span>
            <NInput
              size="small"
              :value="draft[f.field]"
              :disabled="desk.busy"
              :status="errors[f.field] ? 'error' : undefined"
              :input-props="{
                name: f.field,
                'aria-label': f.label,
                inputmode: f.inputmode,
              }"
              @update:value="(v: string) => updateField(f.field, v)"
            />
            <span v-if="errors[f.field]" class="field-error">{{
              errors[f.field]
            }}</span>
            <span v-else class="muted-text text-[11px]">{{ f.hint }}</span>
          </div>
        </div>
      </div>

      <!-- 分组 2：双赛道与止损走廊 -->
      <div class="bento-inner flex flex-col gap-3">
        <div class="font-semibold text-[14px]">二、双赛道与止损走廊</div>
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div
            v-for="f in group2Fields"
            :key="f.field"
            class="field-item"
            :class="{ invalid: errors[f.field] }"
            :data-field="f.field"
          >
            <span class="field-label">{{ f.label }} *</span>
            <NInput
              size="small"
              :value="draft[f.field]"
              :disabled="desk.busy"
              :status="errors[f.field] ? 'error' : undefined"
              :input-props="{
                name: f.field,
                'aria-label': f.label,
                inputmode: f.inputmode,
              }"
              @update:value="(v: string) => updateField(f.field, v)"
            />
            <span v-if="errors[f.field]" class="field-error">{{
              errors[f.field]
            }}</span>
            <span v-else class="muted-text text-[11px]">{{ f.hint }}</span>
          </div>
        </div>
      </div>

      <!-- 分组 3：AI 投委会与风控 -->
      <div class="bento-inner flex flex-col gap-3">
        <div class="font-semibold text-[14px]">三、AI 投委会与风控</div>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div
            v-for="f in group3Fields"
            :key="f.field"
            class="field-item"
            :class="{ invalid: errors[f.field] }"
            :data-field="f.field"
          >
            <span class="field-label">{{ f.label }} *</span>
            <NInput
              size="small"
              :value="draft[f.field]"
              :disabled="desk.busy"
              :status="errors[f.field] ? 'error' : undefined"
              :input-props="{
                name: f.field,
                'aria-label': f.label,
                inputmode: f.inputmode,
              }"
              @update:value="(v: string) => updateField(f.field, v)"
            />
            <span v-if="errors[f.field]" class="field-error">{{
              errors[f.field]
            }}</span>
            <span v-else class="muted-text text-[11px]">{{ f.hint }}</span>
          </div>
        </div>
      </div>

      <div class="row justify-between pt-2 border-t border-[var(--line)]">
        <span class="muted-text text-[12px] num">
          最近更新：{{ data.updatedAt || "默认推荐配置" }}
        </span>
        <NButton
          attr-type="submit"
          type="primary"
          size="small"
          class="v3-settings-save-btn"
          :disabled="desk.busy"
        >
          <template #icon><Save :size="14" /></template>
          保存 V3.0 引擎配置
        </NButton>
      </div>
    </form>

    <NModal
      :show="resetModalOpen"
      preset="dialog"
      type="warning"
      title="恢复 V3.0 推荐默认值"
      positive-text="确认恢复"
      negative-text="取消"
      @positive-click="confirmReset"
      @negative-click="resetModalOpen = false"
      @close="resetModalOpen = false"
    >
      <p class="m-0 leading-relaxed">
        确定将 V3.0 两级 AI 投委会与双风格引擎参数全部恢复为系统推荐默认值？
      </p>
    </NModal>
  </section>
</template>
