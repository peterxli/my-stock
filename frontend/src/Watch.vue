<script setup lang="ts">
import { ref } from "vue";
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
const desk = useDesk(),
  show = ref(false),
  pending = ref<StockSearchItemDto>();
const { data, error, loading, retry, page, pages, size, draft, reset, search } =
  listing({ keyword: "" }, (q) => api("listWatchlist", q));
const fields = {
  customBuyLow: "低吸下限",
  customBuyHigh: "低吸上限",
  customStopLoss: "自定义止损",
  customTargetPrice: "目标价",
};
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
function remove(code: string) {
  if (confirm("确定移出自选观察股？"))
    desk.act(async () => {
      await api("deleteWatchlistItem", { code });
      retry();
    });
}
</script>
<template>
  <section class="panel">
    <form class="row" @submit.prevent="search">
      <input
        v-model="draft.keyword"
        aria-label="查询自选"
        placeholder="股票代码 / 名称"
      /><button>查询</button><button type="button" @click="reset">重置</button
      ><button class="primary" type="button" @click="show = !show">
        + 添加自选股
      </button>
    </form>
    <Search v-if="show" @pick="add" @typing="pending = undefined" />
    <p class="hint" v-if="pending">
      该股属于当前未开启的『{{
        cn(pending.board)
      }}』，是否仍加入自选仅作观察？（开启板块权限后将自动纳入标准选股）<button
        @click="add(pending, true)"
      >
        确认加入 {{ pending.name }}</button
      ><button @click="pending = undefined">取消</button>
    </p>
    <State :error :loading :retry />
    <template v-if="data"
      ><p v-if="!data.total">
        还没有添加自选观察股 / 点击「+ 添加自选股」，盘后将自动用 Kronos
        与大模型帮你一并体检和评估
      </p>
      <form
        class="row line"
        v-for="s in data.items"
        :key="s.code"
        novalidate
        @submit.prevent="save(s)"
      >
        <RouterLink :to="'/stock/' + s.code"
          >{{ s.name }} {{ s.code }}</RouterLink
        ><small
          >{{ cn(s.board) }} {{ s.boardAllowed ? "" : "仅观察" }} · 现价
          {{ s.latestPrice ?? "—" }} · 盈亏比
          {{ s.latestRrRatio ?? "—" }}</small
        >
        <label v-for="(label, k) in fields"
          >{{ label
          }}<input
            class="short"
            inputmode="decimal"
            pattern="[0-9]+([.][0-9]{1,4})?"
            v-model="s[k]" /></label
        ><label
          ><input
            type="checkbox"
            v-model="s.intradayWatchEnabled"
          />纳入明日盘中低吸盯盘</label
        ><button>保存</button
        ><button type="button" @click="remove(s.code)">移除</button>
      </form>
      <Pager v-model:page="page" v-model:size="size" :pages :total="data.total"
    /></template>
  </section>
</template>
