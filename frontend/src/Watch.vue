<script setup lang="ts">
import { ref } from "vue";
import {
  NButton,
  NInput,
  NCheckbox,
  NTag,
  NAlert,
  NModal,
  NEmpty,
} from "naive-ui";
import {
  Plus,
  Search as SearchIcon,
  RotateCcw,
  Save,
  Trash2,
} from "@lucide/vue";
import { api, useDesk } from "./api";
import { listing } from "./list";
import { cn } from "./labels";
import { checkPrice } from "./rules";
import type {
  StockSearchItemDto,
  WatchlistItemDto,
  WatchlistUpdateRequest,
} from "./contract";
import Search from "./Search.vue";
import Pager from "./Pager.vue";
import State from "./State.vue";

const desk = useDesk();
const show = ref(false);
const pending = ref<StockSearchItemDto>();
const removeTarget = ref<string | null>(null);

const {
  data,
  error,
  loading,
  retry,
  page,
  pages,
  size,
  draft,
  reset,
  search,
} = listing<WatchlistItemDto>({ keyword: "" }, (q) =>
  api("listWatchlist", {
    ...q,
    page: Number(q.page),
    pageSize: Number(q.pageSize) as 50 | 200,
  }),
);

const fields = {
  customBuyLow: "低吸下限",
  customBuyHigh: "低吸上限",
  customStopLoss: "自定义止损",
  customTargetPrice: "目标价",
} as const;

function add(s: StockSearchItemDto, confirmed = false) {
  if (!s.boardAllowed && !confirmed) {
    pending.value = s;
    return;
  }
  desk.act(async () => {
    await api("addWatchlistItem", {
      body: { code: s.code, intradayWatchEnabled: s.boardAllowed },
    });
    pending.value = undefined;
    show.value = false;
    reset();
    return "已添加 " + s.name;
  });
}

function save(s: WatchlistItemDto) {
  const body: WatchlistUpdateRequest = {
    intradayWatchEnabled: s.intradayWatchEnabled,
  };
  for (const k of Object.keys(fields) as (keyof typeof fields)[]) {
    const raw = s[k] == null ? "" : String(s[k]).trim();
    if (raw) {
      const err = checkPrice(raw, fields[k]);
      if (err) return desk.tell(err);
    }
    body[k] = raw || null;
  }
  if (
    body.customBuyLow &&
    body.customBuyHigh &&
    +body.customBuyLow > +body.customBuyHigh
  )
    return desk.tell("低吸下限不得高于上限");
  desk.act(async () => {
    await api("updateWatchlistItem", { code: s.code, body });
    retry();
  });
}

function confirmRemove() {
  const code = removeTarget.value;
  if (!code) return;
  removeTarget.value = null;
  desk.act(async () => {
    await api("deleteWatchlistItem", { code });
    retry();
  });
}
</script>

<template>
  <section class="bento-card">
    <form class="row mb-3" @submit.prevent="search">
      <NInput
        v-model:value="draft.keyword"
        placeholder="股票代码 / 名称"
        clearable
        size="small"
        style="width: 210px"
        :input-props="{ 'aria-label': '查询自选' }"
      >
        <template #prefix><SearchIcon :size="14" class="muted-text" /></template>
      </NInput>
      <NButton attr-type="submit" size="small">查询</NButton>
      <NButton size="small" @click="reset">
        <template #icon><RotateCcw :size="13" /></template>
        重置
      </NButton>
      <NButton
        size="small"
        type="primary"
        class="desktop-push"
        @click="show = !show"
      >
        <template #icon><Plus :size="14" /></template>
        + 添加自选股
      </NButton>
    </form>

    <div v-if="show" class="bento-inner mb-3">
      <Search @pick="add" @typing="pending = undefined" />
    </div>

    <NAlert v-if="pending" type="warning" class="mb-3">
      <div class="row justify-between">
        <span>
          该股属于当前未开启的『{{ cn(pending.board) }}』，是否仍加入自选仅作观察？（开启板块权限后将自动纳入标准选股）
        </span>
        <div class="row">
          <NButton size="tiny" type="warning" @click="add(pending, true)">
            确认加入 {{ pending.name }}
          </NButton>
          <NButton size="tiny" @click="pending = undefined">取消</NButton>
        </div>
      </div>
    </NAlert>

    <State :error="error" :loading="loading" :retry="retry" />

    <template v-if="data">
      <NEmpty
        v-if="!data.total"
        description="还没有添加自选观察股 / 点击「+ 添加自选股」，盘后将自动用 Kronos 与大模型帮你一并体检和评估"
      />

      <div v-else class="flex flex-col gap-3">
        <form
          v-for="s in data.items"
          :key="s.code"
          class="bento-inner line flex flex-col gap-3"
          novalidate
          @submit.prevent="save(s)"
        >
          <div class="row justify-between">
            <div class="row">
              <RouterLink :to="'/stock/' + s.code" class="link-anchor">
                {{ s.name }}
                <span class="num muted-text font-normal">{{ s.code }}</span>
              </RouterLink>
              <NTag size="tiny" :bordered="false">
                {{ cn(s.board) }}{{ s.boardAllowed ? "" : " · 仅观察" }}
              </NTag>
            </div>
            <div class="row num muted-text text-[12px]">
              <span>现价 {{ s.latestPrice ?? "—" }}</span>
              <span>· 盈亏比 {{ s.latestRrRatio ?? "—" }}</span>
            </div>
          </div>

          <div class="grid grid-cols-2 md:grid-cols-4 gap-2.5">
            <div
              v-for="(label, k) in fields"
              :key="k"
              class="field-item"
            >
              <span class="field-label">{{ label }}</span>
              <NInput
                size="small"
                class="short"
                :value="s[k] ?? ''"
                :input-props="{
                  inputmode: 'decimal',
                  pattern: '[0-9]+([.][0-9]{1,4})?',
                  'aria-label': label,
                }"
                @update:value="(v: string) => (s[k] = v)"
              />
            </div>
          </div>

          <div class="row justify-between pt-2 border-t border-[var(--line)]">
            <NCheckbox v-model:checked="s.intradayWatchEnabled">
              纳入明日盘中低吸盯盘
            </NCheckbox>
            <div class="row">
              <NButton attr-type="submit" size="small" type="primary" secondary>
                <template #icon><Save :size="13" /></template>
                保存
              </NButton>
              <NButton
                size="small"
                quaternary
                type="error"
                @click="removeTarget = s.code"
              >
                <template #icon><Trash2 :size="13" /></template>
                移除
              </NButton>
            </div>
          </div>
        </form>
      </div>

      <Pager
        v-model:page="page"
        v-model:size="size"
        :pages="pages"
        :total="data.total"
      />
    </template>

    <NModal
      :show="Boolean(removeTarget)"
      preset="dialog"
      type="warning"
      title="移出自选确认"
      positive-text="确认移除"
      negative-text="取消"
      @positive-click="confirmRemove"
      @negative-click="removeTarget = null"
      @close="removeTarget = null"
    >
      <p class="m-0">确定移出自选观察股？</p>
    </NModal>
  </section>
</template>
