<script setup lang="ts">
import { watchEffect, defineAsyncComponent, computed } from "vue";
import { useRoute } from "vue-router";
import {
  LayoutDashboard,
  ScanSearch,
  BellRing,
  Wallet,
  Settings,
  ChartCandlestick,
  Moon,
  Sun,
} from "@lucide/vue";
import { useDesk, date } from "./api";
import { NConfigProvider, darkTheme, zhCN } from "naive-ui";
const Trade = defineAsyncComponent(() => import("./Trade.vue"));
const desk = useDesk(),
  route = useRoute();
const menu = [
  ["/", "今日作战台", "今日", LayoutDashboard],
  ["/screener", "选股与自选池", "选股", ScanSearch],
  ["/alerts", "盯盘警报与钉钉推送", "警报", BellRing],
  ["/portfolio", "双账本与历史回测", "账本", Wallet],
  ["/settings", "系统配置中心", "配置", Settings],
] as const;
const current = computed(
  () =>
    menu.find(
      ([p]) =>
        route.path === p || (p !== "/" && route.path.startsWith(p + "/")),
    ) ?? menu[1],
);
watchEffect(() => {
  document.documentElement.classList.toggle("dark", desk.dark);
  localStorage.setItem("theme", desk.dark ? "dark" : "light");
});
</script>
<template>
  <NConfigProvider :theme="desk.dark ? darkTheme : null" :locale="zhCN">
    <nav>
      <strong class="row"
        ><ChartCandlestick /> 观澜 <small> A 股</small></strong
      >
      <RouterLink
        v-for="[path, name, short, icon] in menu"
        :key="path"
        :to="path"
        :class="{ active: current[0] === path }"
        ><component :is="icon" :size="19" /><span>{{ name }}</span
        ><small>{{ short }}</small></RouterLink
      >
      <footer>内网工作台<br />仅记录券商已成交交易</footer>
    </nav>
    <main>
      <header class="row">
        <h1>
          {{ route.path.startsWith("/stock/") ? "个股研究" : current[1] }}
        </h1>
        <small class="desktop">{{ date() }} · 上海时间</small
        ><button
          class="ml-auto"
          aria-label="切换主题"
          @click="desk.dark = !desk.dark"
        >
          <Sun v-if="desk.dark" :size="17" /><Moon v-else :size="17" /></button
        ><button class="primary" @click="desk.book()">+ 5 秒记一笔实盘</button>
      </header>
      <div v-if="desk.busy" class="pending" role="status">正在处理…</div>
      <RouterView :key="route.fullPath" />
    </main>
    <Trade v-if="desk.trade" :order="desk.trade" />
    <button
      role="status"
      class="toast"
      v-if="desk.notice"
      @click="desk.notice = ''"
    >
      {{ desk.notice }}
    </button>
  </NConfigProvider>
</template>
