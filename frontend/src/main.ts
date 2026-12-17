import { createApp } from "vue";
import { createPinia } from "pinia";
import { createRouter, createWebHistory } from "vue-router";
import App from "./App.vue";
import Home from "./Home.vue";
import "./style.css";

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior: () => ({ top: 0 }),
  routes: [
    { path: "/", component: Home },
    { path: "/radar", component: () => import("./radar/RadarPage.vue") },
    { path: "/screener", component: () => import("./Screener.vue") },
    { path: "/stock/:code(\\d{6})", component: () => import("./Stock.vue") },
    { path: "/alerts", component: () => import("./Alerts.vue") },
    {
      path: "/portfolio/:code(\\d{6})?",
      component: () => import("./Portfolio.vue"),
    },
    { path: "/settings", component: () => import("./Settings.vue") },
    { path: "/:rest(.*)", redirect: "/" },
  ],
});

createApp(App).use(createPinia()).use(router).mount("#app");
