// @vitest-environment jsdom
import { createApp, h, type Component, type App } from "vue";
import { createPinia } from "pinia";
import { vi, it, expect, afterEach, beforeEach } from "vitest";
import Home from "../src/Home.vue";
import Screener from "../src/Screener.vue";
import Trade from "../src/Trade.vue";
import Settings from "../src/Settings.vue";
import { webhookError } from "../src/rules";
let app: App;
const root = document.body.appendChild(document.createElement("div"));
const flush = () => new Promise((resolve) => setTimeout(resolve, 10));
const dashboard = {
  temperature: null,
  candidateEmptyReason: "NOT_RUN_YET",
  positions: [],
  topCandidates: [],
  sentinel: {
    quoteSourceState: "PRIMARY_THS",
    llmStatus: "OK",
    marketPhase: "TRADING",
  },
};
async function render(
  view: Component,
  data: Record<string, unknown>,
  props = {},
) {
  const fn = vi.fn(async (url: string, opts: RequestInit) =>
    Response.json({
      code: "OK",
      data: data[url.replace("/api/v1/", "").split("?")[0]] ?? null,
    }),
  );
  vi.stubGlobal("fetch", fn);
  app = createApp({ render: () => h(view, props) });
  app
    .use(createPinia())
    .component("RouterLink", { template: "<div/>", render: () => h("div") });
  app.mount(root);
  await flush();
  return fn;
}
beforeEach(() => {
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: { getItem: () => null },
  });
});
afterEach(() => {
  app.unmount();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
it("温度冷启动", async () => {
  await render(Home, { dashboard });
  expect(root.textContent).toContain("待同步行情 · 暂无大盘温度数据");
  expect(root.querySelector(".light")).toBeNull();
  expect(
    [...root.querySelectorAll("button")].map((b) => b.textContent?.trim()),
  ).toEqual(["立即刷新行情", "手动重跑盘后选股"]);
});
it("红灯防守默认折叠", async () => {
  await render(Home, {
    dashboard: {
      ...dashboard,
      temperature: { level: "RED", suggestedPosMin: 0, suggestedPosMax: 20 },
      topCandidates: [{ tier: "TOP_PICK", name: "隐藏候选" }],
    },
  });
  expect(root.textContent).toContain(
    "大盘处于防守期，已自动暂停新买点推荐，请专注现有持仓止损保护",
  );
  expect(root.textContent).not.toContain("隐藏候选");
  root.querySelector<HTMLButtonElement>(".danger button")!.click();
  await flush();
  expect(root.textContent).toContain("隐藏候选");
});
it("漏斗冷启动", async () => {
  await render(Screener, {
    "screener/runs/latest": null,
    "screener/candidates": { items: [], total: 0, availableSectors: [] },
  });
  expect(root.textContent).toContain("尚未运行盘后选股");
  expect(root.querySelector("button")?.textContent?.trim()).toBe(
    "手动重跑盘后选股",
  );
});
it("弹窗预填计划与可改税费", async () => {
  HTMLDialogElement.prototype.showModal = vi.fn();
  await render(
    Trade,
    {
      "portfolio/overview": { positions: [] },
      settings: {},
      "portfolio/fee-preview": {
        totalFee: "5.10",
        commission: "5.00",
        transferFee: "0.10",
      },
    },
    {
      order: {
        side: "BUY",
        seed: {
          code: "600001",
          latestClose: "10.00",
          suggestedShares: 1000,
          stopLossPrice: "9.30",
          targetPrice: "11.60",
        },
      },
    },
  );
  await new Promise((r) => setTimeout(r, 250));
  const inputs = [...root.querySelectorAll<HTMLInputElement>(".numbers input")];
  expect(inputs.map((x) => x.value)).toEqual([
    "10.00",
    "1000",
    expect.any(String),
    "5.10",
    "9.30",
    "11.60",
  ]);
  inputs[3].value = "6.10";
  inputs[3].dispatchEvent(new Event("input"));
  await flush();
  expect(inputs[3].value).toBe("6.10");
});
const settings = {
  thsApiKey: {},
  llmApiKey: {},
  dingtalkSecret: {},
  dingtalkWebhookUrl: "https://example.invalid",
  briefPremarketEnabled: true,
  briefCloseEnabled: true,
  briefPlanEnabled: true,
  totalCapital: "50000",
  boardMainEnabled: true,
  maxSinglePositionPct: "30",
  minRrRatio: "2",
  defaultStopLossPct: "7",
  trailingActivatePct: "8",
  trailingDrawdownPct: "3",
  timeStopTradingDays: 10,
  timeStopMinPnlPct: "-3",
  timeStopMaxPnlPct: "3",
  commissionRate: "0.00025",
  minCommission: "5",
  transferFeeRate: "0.00001",
  stampDutyRate: "0.0005",
  briefPremarketTime: "09:10",
  briefPlanTime: "16:30",
  briefCloseTime: "15:15",
  llmTimeoutSec: 20,
  tempMaPeriod: 20,
  tempRedDropPct: "1.5",
  tempIntradayRedDropPct: "2",
  tempRedLimitDownCount: 30,
  tempRedUpRatioPct: "25",
  tempGreenUpRatioPct: "50",
  tempGreenTurnoverRatio: "85",
  minAvgTurnover20d: "150000000",
  minListingDays: 180,
  portfolioPollIntervalSec: 45,
  watchlistPollIntervalSec: 120,
  kronosPredDays: 8,
  backupRetentionDays: 30,
};
it("清空地址与关闭三份简报同一个 PUT", async () => {
  const fetch = await render(Settings, { settings });
  const clear = [...root.querySelectorAll("button")].find(
    (x) => x.textContent?.trim() === "清空地址并关闭简报",
  )!;
  clear.click();
  await flush();
  root.querySelector<HTMLButtonElement>(".save button")!.click();
  await flush();
  const writes = fetch.mock.calls.filter(([, req]) => req.method === "PUT");
  expect(writes).toHaveLength(1);
  expect(JSON.parse(String(writes[0][1].body))).toEqual({
    dingtalkWebhookUrl: "",
    briefPremarketEnabled: false,
    briefCloseEnabled: false,
    briefPlanEnabled: false,
  });
});
it("简报启用拦截无效地址", async () => {
  const fetch = await render(Settings, {
    settings: { ...settings, dingtalkWebhookUrl: "" },
  });
  root.querySelector<HTMLButtonElement>(".save button")!.click();
  await flush();
  expect(root.textContent).toContain(webhookError);
  expect(fetch.mock.calls.some(([, r]) => r.method === "PUT")).toBe(false);
});
it("拦截超出可卖股数的提交", async () => {
  HTMLDialogElement.prototype.showModal = vi.fn();
  const position = {
    code: "600001",
    name: "测试标的",
    latestPrice: "10.00",
    totalShares: 3000,
    sellableShares: 2000,
    frozenShares: 1000,
  };
  const fetch = await render(
    Trade,
    { "portfolio/overview": { positions: [position] }, settings: {} },
    { order: { seed: position, side: "SELL" } },
  );
  const input = root.querySelector<HTMLInputElement>("input[type=number]")!;
  input.value = "2500";
  input.dispatchEvent(new Event("input"));
  root
    .querySelector("form")!
    .dispatchEvent(new Event("submit", { cancelable: true }));
  await flush();
  expect(root.textContent).toContain(
    "当前可卖股数为 2000 股（另有 1000 股受 T+1 限制今日不可卖），请核对卖出股数",
  );
  expect(fetch.mock.calls.some(([url]) => url.endsWith("/trades"))).toBe(false);
});
it("黄灯及无达标候选", async () => {
  await render(Home, {
    dashboard: {
      ...dashboard,
      temperature: { level: "YELLOW", suggestedPosMax: 50 },
      candidateEmptyReason: "NO_QUALIFIED_STOCK",
    },
  });
  expect(root.textContent).toContain(
    "震荡期仅保留高安全垫回调低吸标的，建议总仓位不超 50%",
  );
  expect(root.textContent).toContain("今日无高胜算机会，建议观望");
});
