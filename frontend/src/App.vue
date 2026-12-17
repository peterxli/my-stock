<script setup lang="ts">
import { watchEffect, defineAsyncComponent, computed, onMounted } from "vue";
import { useRoute } from "vue-router";
import {
  LayoutDashboard,
  Radar,
  ScanSearch,
  BellRing,
  Wallet,
  Settings,
  ChartCandlestick,
  Moon,
  Sun,
  Plus,
  PanelLeftClose,
  PanelLeftOpen,
  Activity,
  ShieldCheck,
  AlertTriangle,
  Flame,
} from "@lucide/vue";
import {
  NConfigProvider,
  NMessageProvider,
  NDialogProvider,
  NButton,
  NTag,
  NAlert,
  NSpin,
  darkTheme,
  zhCN,
  dateZhCN,
} from "naive-ui";
import { api, useDesk, date } from "./api";
import { cn, temperature } from "./labels";
import { naiveThemeOverrides } from "./theme";

const Trade = defineAsyncComponent(() => import("./Trade.vue"));
const desk = useDesk();
const route = useRoute();

const menu = [
  ["/", "今日作战台", "今日", LayoutDashboard],
  ["/radar", "产业风口雷达", "风口", Radar],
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
    ) ?? menu[0],
);

const themeOverrides = computed(() => naiveThemeOverrides(desk.dark));

const tempTagType = computed(() => {
  const lvl = desk.headerTemperature?.level;
  if (lvl === "GREEN") return "success";
  if (lvl === "RED") return "error";
  return "warning";
});

const sourceTagType = computed(() => {
  const state = desk.headerSentinel?.quoteSourceState;
  if (state === "PRIMARY_THS") return "success";
  if (state === "BOTH_DOWN") return "error";
  return "warning";
});

watchEffect(() => {
  document.documentElement.classList.toggle("dark", desk.dark);
  try {
    localStorage.setItem("theme", desk.dark ? "dark" : "light");
  } catch {
    /* ignore storage restrictions */
  }
});

onMounted(async () => {
  if (!desk.headerTemperature && !desk.headerSentinel) {
    try {
      const d = await api("getDashboard");
      desk.syncHeader(d.temperature, d.sentinel);
    } catch {
      /* silent header bootstrap */
    }
  }
});
</script>

<template>
  <NConfigProvider
    :theme="desk.dark ? darkTheme : null"
    :theme-overrides="themeOverrides"
    :locale="zhCN"
    :date-locale="dateZhCN"
  >
    <NMessageProvider>
      <NDialogProvider>
        <div
          class="app-shell"
          :class="{ 'is-collapsed': desk.sidebarCollapsed }"
        >
          <aside
            class="app-sidebar"
            :class="{ collapsed: desk.sidebarCollapsed }"
            aria-label="主导航"
          >
            <div class="brand-bar">
              <div v-if="!desk.sidebarCollapsed" class="brand-logo">
                <ChartCandlestick :size="20" />
                <span>观澜</span>
                <span class="brand-sub">A 股</span>
              </div>
              <ChartCandlestick
                v-else
                :size="22"
                class="brand-text mx-auto"
                aria-hidden="true"
              />
              <NButton
                v-if="!desk.sidebarCollapsed"
                size="tiny"
                quaternary
                circle
                aria-label="收起侧边栏"
                @click="desk.sidebarCollapsed = true"
              >
                <template #icon><PanelLeftClose :size="15" /></template>
              </NButton>
            </div>

            <div
              v-if="desk.sidebarCollapsed"
              class="desktop-only text-center mb-1"
            >
              <NButton
                size="tiny"
                quaternary
                circle
                aria-label="展开侧边栏"
                @click="desk.sidebarCollapsed = false"
              >
                <template #icon><PanelLeftOpen :size="15" /></template>
              </NButton>
            </div>

            <nav class="nav-links" aria-label="一级菜单">
              <RouterLink
                v-for="[path, name, short, icon] in menu"
                :key="path"
                :to="path"
                class="nav-link"
                :class="{ active: current[0] === path }"
                :title="name"
              >
                <component :is="icon" :size="18" aria-hidden="true" />
                <span v-if="!desk.sidebarCollapsed" class="nav-link-full">{{
                  name
                }}</span>
                <span class="nav-link-short">{{ short }}</span>
              </RouterLink>
            </nav>

            <footer v-if="!desk.sidebarCollapsed" class="sidebar-footer">
              内网金融作战台 V3.0<br />两级 AI 投委会 · 仅记已成交
            </footer>
          </aside>

          <main class="app-main">
            <header class="app-header">
              <h1 class="page-title">
                {{
                  route.path.startsWith("/stock/") ? "个股研究" : current[1]
                }}
              </h1>
              <span class="muted-text desktop-inline num"
                >{{ date() }} · 上海时间</span
              >

              <div class="header-status-pills desktop-inline">
                <NTag
                  v-if="desk.headerTemperature"
                  size="small"
                  round
                  :bordered="false"
                  :type="tempTagType"
                >
                  <template #icon>
                    <Flame
                      v-if="desk.headerTemperature.level === 'RED'"
                      :size="13"
                    />
                    <ShieldCheck
                      v-else-if="desk.headerTemperature.level === 'GREEN'"
                      :size="13"
                    />
                    <AlertTriangle v-else :size="13" />
                  </template>
                  {{ temperature[desk.headerTemperature.level] }}
                </NTag>

                <NTag
                  v-if="desk.headerSentinel"
                  size="small"
                  round
                  :bordered="false"
                  :type="sourceTagType"
                >
                  <template #icon><Activity :size="13" /></template>
                  {{
                    desk.headerSentinel.isPaused
                      ? "巡检已暂停"
                      : cn(desk.headerSentinel.quoteSourceState)
                  }}
                </NTag>
              </div>

              <div class="header-actions">
                <NButton
                  quaternary
                  circle
                  aria-label="切换主题"
                  @click="desk.dark = !desk.dark"
                >
                  <template #icon>
                    <Sun v-if="desk.dark" :size="17" />
                    <Moon v-else :size="17" />
                  </template>
                </NButton>
                <NButton type="primary" size="small" @click="desk.book()">
                  <template #icon><Plus :size="15" /></template>
                  5 秒记一笔实盘
                </NButton>
              </div>
            </header>

            <div v-if="desk.busy" class="pending-pill" role="status">
              <NSpin size="small" />
              <span>正在处理…</span>
            </div>

            <RouterView :key="route.fullPath" />
          </main>

          <Trade v-if="desk.trade" :order="desk.trade" />

          <div v-if="desk.notice" class="toast-bar" role="status">
            <NAlert
              type="info"
              closable
              @close="desk.notice = ''"
            >
              {{ desk.notice }}
            </NAlert>
          </div>
        </div>
      </NDialogProvider>
    </NMessageProvider>
  </NConfigProvider>
</template>
