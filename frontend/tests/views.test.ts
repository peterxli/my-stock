// @vitest-environment jsdom
import { createApp, h, type Component, type App } from "vue";
import { createPinia } from "pinia";
import { vi, it, expect, afterEach, beforeEach } from "vitest";
import Portfolio from "../src/Portfolio.vue";
import {
  routeLocationKey,
  type RouteLocationNormalizedLoaded,
} from "vue-router";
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
    .provide(routeLocationKey, { params: {} } as RouteLocationNormalizedLoaded)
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
      candidateEmptyReason: "MARKET_RED",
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
  expect(root.textContent).toContain("红灯防守参考 · 不触发盘中低吸推送");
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
it("建议仓位上限缺失时不提示超限", async () => {
  await render(Portfolio, {
    "portfolio/overview": {
      positionRatioPct: "5.00",
      suggestedPosMaxPct: null,
      overPositionWarning: true,
      positions: [],
    },
    "portfolio/trades": { items: [], total: 0 },
  });
  expect(root.textContent).toContain("5.00% / —");
  expect(root.textContent).not.toContain("仓位已超限");
});
it("红灯空候选展开", async () => {
  await render(Home, {
    dashboard: {
      ...dashboard,
      temperature: { level: "RED" },
      candidateEmptyReason: "MARKET_RED",
    },
  });
  root.querySelector<HTMLButtonElement>(".danger button")!.click();
  await flush();
  expect(root.textContent).toContain("红灯防守期已跳过新买点推荐");
});
it("按设置展示盈亏比并仅统计可见行", async () => {
  await render(Screener, {
    settings: { minRrRatio: "3.25" },
    "screener/candidates": {
      items: [
        { tier: "TOP_PICK", id: 1 },
        { tier: "NEAR_MISS", id: 2 },
      ],
      total: 51,
    },
  });
  expect(root.textContent).toContain("仅看盈亏比 ≥ 3.25");
  expect(root.textContent).toContain("本页共 1 条");
  expect(root.textContent).toContain("检索总数 51");
  root.querySelector<HTMLInputElement>(".my-3 input")!.click();
  await flush();
  expect(root.textContent).toContain("本页共 2 条");
});
it.each([
  ["150", "10"],
  ["0", "10"],
  ["-100", "10"],
  ["100.5", "10"],
  ["100", "0"],
  ["100", "-2"],
])("买入 %s 股价格 %s 取消防抖且不请求预览", async (shares, price) => {
  HTMLDialogElement.prototype.showModal = vi.fn();
  const fetch = await render(
    Trade,
    { "portfolio/overview": { positions: [] }, settings: {} },
    {
      order: {
        side: "BUY",
        seed: {
          code: "600001",
          suggestedShares: 100,
          latestClose: "10",
          stopLossPrice: "9",
          targetPrice: "12",
        },
      },
    },
  );
  for (const [selector, value] of [
    ["input[type=number]", shares],
    ["input[inputmode=decimal]", price],
  ]) {
    const input = root.querySelector<HTMLInputElement>(selector)!;
    input.value = value;
    input.dispatchEvent(new Event("input"));
  }
  await new Promise((resolve) => setTimeout(resolve, 240));
  expect(root.textContent).toContain(
    +price <= 0
      ? "请填写大于 0 的成交价格"
      : "A 股买入股数必须为 100 股的整数倍",
  );
  expect(fetch.mock.calls.some(([url]) => url.includes("fee-preview"))).toBe(
    false,
  );
});
it("无效股数忽略已在途的旧预览", async () => {
  HTMLDialogElement.prototype.showModal = vi.fn();
  const fetch = await render(
    Trade,
    { "portfolio/overview": { positions: [] }, settings: {} },
    {
      order: {
        side: "BUY",
        seed: {
          code: "600001",
          latestClose: "10",
          stopLossPrice: "9",
          targetPrice: "12",
        },
      },
    },
  );
  let finish!: (r: Response) => void;
  fetch.mockImplementationOnce(
    () =>
      new Promise<Response>((resolve) => {
        finish = resolve;
      }),
  );
  await vi.waitFor(() => expect(finish).toBeTypeOf("function"));
  const input = root.querySelector<HTMLInputElement>("input[type=number]")!;
  input.value = "150";
  input.dispatchEvent(new Event("input"));
  finish(Response.json({ code: "OK", data: { grossAmount: "999.99" } }));
  await flush();
  expect(root.textContent).not.toContain("999.99");
  expect(root.textContent).toContain("100 股的整数倍");
});
it("模拟仓二次确认后才提交并刷新", async () => {
  const paper = { positions: [], navCurve: [], totalClosedTrades: 0 };
  const fetch = await render(Portfolio, {
    "portfolio/overview": { positions: [] },
    "portfolio/trades": { items: [] },
    "paper/overview": paper,
    "paper/reset": paper,
    "paper/trades": { items: [], total: 0 },
  });
  const click = (label: string) =>
    Array.from(root.querySelectorAll("button"))
      .find((b) => b.textContent?.trim() === label)!
      .click();
  click("10 万系统模拟仓");
  await flush();
  expect(root.textContent).toContain(
    "10万模拟仓正在等待首个符合低吸与温度计条件的交易信号自动建仓",
  );
  const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValueOnce(true);
  vi.stubGlobal("confirm", confirm);
  click("重置 10 万模拟仓");
  expect(confirm).toHaveBeenCalledWith(
    "确定重置『10 万系统模拟仓』？清空历史模拟记录后将重新从 100,000 元起跑，不影响你的实盘账本。",
  );
  expect(fetch.mock.calls.some(([url]) => url.endsWith("/reset"))).toBe(false);
  click("重置 10 万模拟仓");
  await flush();
  expect(fetch).toHaveBeenCalledWith(
    "/api/v1/paper/reset",
    expect.objectContaining({ body: '{"confirmed":true}', method: "POST" }),
  );
  expect(
    fetch.mock.calls.filter(([url]) => url.includes("/paper/trades")),
  ).toHaveLength(2);
});
it("回测模式切换、95天拦截、参数类型及完成后加载交割", async () => {
  const { default: Backtest } = await import("../src/Backtest.vue");
  const payload: Record<string, unknown> = {
    settings: { ...settings, boardMainEnabled: true },
    backtests: { items: [], total: 0 },
    "backtests/9": {
      id: 9,
      status: "SUCCESS",
      equityCurve: [],
      totalTrades: 0,
    },
    "backtests/9/trades": { items: [], total: 0 },
  };
  const fetch = await render(Backtest, payload);
  const mode = root.querySelector<HTMLSelectElement>(
    '[aria-label="回测模式"]',
  )!;
  mode.value = "FULL_KRONOS_AI";
  mode.dispatchEvent(new Event("change"));
  await flush();
  const submit = root.querySelector<HTMLButtonElement>("form button.primary")!;
  expect(submit.disabled).toBe(false);
  const ranges = root.querySelectorAll<HTMLButtonElement>(
    "form button[type=button]",
  );
  ranges[2].click();
  await flush();
  expect(submit.disabled).toBe(true);
  expect(root.textContent).toContain("95");
  ranges[0].click();
  await flush();
  payload.backtests = { id: 9, status: "PENDING", items: [], total: 0 };
  root.querySelector("form")!.dispatchEvent(new Event("submit"));
  await flush();
  const post = fetch.mock.calls.find(([, o]) => o.method === "POST")!;
  expect(JSON.parse(String(post[1].body))).toMatchObject({
    mode: "FULL_KRONOS_AI",
    initialCapital: "100000",
    enableTemperatureGate: true,
    boards: expect.arrayContaining(["MAIN"]),
  });
  expect(
    fetch.mock.calls.some(([url]) =>
      url.startsWith("/api/v1/backtests/9/trades?"),
    ),
  ).toBe(true);
});
it("切换历史运行时取消旧请求，卸载时取消当前轮询", async () => {
  const { default: Backtest } = await import("../src/Backtest.vue");
  const first = {
    id: 1,
    status: "RUNNING",
    progressPct: 15,
    mode: "FAST_DISCIPLINE",
  };
  const second = { ...first, id: 2, progressPct: 40 };
  const fetch = await render(Backtest, {
    settings,
    backtests: { items: [first, second], total: 2 },
    "backtests/1": first,
    "backtests/2": second,
  });
  const history = root.querySelector<HTMLSelectElement>(
    '[aria-label="历史运行"]',
  )!;
  const signal = (id: number) =>
    fetch.mock.calls.find(([url]) => url.endsWith("/backtests/" + id))![1]
      .signal!;
  history.value = "2";
  history.dispatchEvent(new Event("change"));
  await flush();
  expect(signal(1).aborted).toBe(true);
  expect(root.textContent).toContain("40%");
  expect(signal(2).aborted).toBe(false);
  app.unmount();
  expect(signal(2).aborted).toBe(true);
  app = createApp({ render: () => h("div") });
  app.mount(root);
});
it.each([
  ["SUCCESS", "成功"],
  ["FAILED", "失败"],
  ["UNCONFIGURED", "未配置"],
])("目录校验与备份结果 %s", async (nasStatus, status) => {
  const fetch = await render(Settings, {
    settings: { ...settings, nasBackupDir: "/fixture" },
    "settings/check-nas-path": { ok: true },
    "system/backups/trigger": {
      localOk: true,
      localPath: "/fixture/local",
      nasStatus,
    },
  });
  const click = (label: string) =>
    Array.from(root.querySelectorAll("button"))
      .find((b) => b.textContent?.trim() === label)!
      .click();
  click("校验目录可写性");
  await flush();
  expect(fetch).toHaveBeenCalledWith(
    "/api/v1/settings/check-nas-path",
    expect.objectContaining({
      body: '{"nasBackupDir":"/fixture"}',
      method: "POST",
    }),
  );
  expect(root.textContent).toContain("目录可写");
  click("立即执行一次备份");
  await flush();
  const expected =
    "备份完成：本地已保存至 /fixture/local（NAS 同步：" + status + "）";
  expect(root.textContent).toContain(expected);
  expect(
    Array.from(root.querySelectorAll('p[role="status"]')).map((p) =>
      p.textContent?.trim(),
    ),
  ).toContain(expected);
  expect(
    fetch.mock.calls.filter(([url]) => url.endsWith("/system/jobs?days=7")),
  ).toHaveLength(2);
});
const health = {
  status: "OK",
  residentMemoryMb: 128,
  kronosDevice: "mps",
  launchdAutoStart: true,
  quoteSourceState: "PRIMARY_THS",
  latestDailySyncAt: "2026-12-16 16:00:00",
  llmStatus: "OK",
};
it("任务日志表格全量映射 Phase 1 与 Phase 2 任务名且不回退系统任务", async () => {
  const cases: [string, string][] = [
    ["manual_backup", "手动执行备份"],
    ["job_manual_backup", "手动执行备份"],
    ["paper_close", "模拟仓收盘校准与净值"],
    ["job_paper_close", "模拟仓收盘校准与净值"],
    ["daily_backup", "每日自动备份"],
    ["job_daily_backup", "每日自动备份"],
    ["calendar_sync", "交易日历同步"],
    ["job_ex_dividend_adjust", "除权折算"],
    ["eod_sync", "日线同步"],
    ["job_temperature_eod", "市场温度"],
    ["funnel_eod", "盘后选股"],
    ["job_brief_premarket", "盘前速览"],
    ["brief_close", "收盘小结"],
    ["job_brief_plan", "作战清单"],
    ["sentinel_portfolio", "持仓巡检"],
    ["job_sentinel_watch", "观察池巡检"],
    ["sentinel_heartbeat_600519", "盘中巡检心跳（600519）"],
    ["paper_pending_600519", "模拟仓跌停待卖登记（600519）"],
  ];
  await render(Settings, {
    settings,
    "system/jobs": {
      health,
      jobs: cases.map(([jobName], idx) => ({
        id: idx + 1,
        jobName,
        status: "SUCCESS",
        durationMs: 12,
        summary: "任务完成",
        createdAt: "2026-12-16 17:00:00",
      })),
    },
  });
  const lines = Array.from(root.querySelectorAll("section.panel p.line")).map(
    (el) => el.textContent ?? "",
  );
  expect(lines).toHaveLength(cases.length);
  cases.forEach(([jobName, title], idx) => {
    expect(lines[idx]).toContain(title);
    expect(lines[idx]).not.toContain("系统任务");
    expect(lines[idx]).not.toContain(jobName);
  });
});
it("任务日志摘要防御性转换英文枚举且不误伤小写文件路径", async () => {
  const localPath = "/data/backups/stop_loss_20261216.sqlite";
  await render(Settings, {
    settings,
    "system/jobs": {
      health,
      jobs: [
        {
          id: 101,
          jobName: "paper_pending_600519",
          status: "WARN",
          durationMs: 0,
          summary: "STOP_LOSS",
          createdAt: "2026-12-16 14:30:00",
        },
        {
          id: 102,
          jobName: "job_paper_close",
          status: "SUCCESS",
          durationMs: 25,
          summary:
            "触发 TRAILING_STOP 与 TIME_STOP，已按 LIMIT_DOWN_NEXT_OPEN 处理；命中 TARGET_PROFIT / TAKE_PROFIT 及 LOW_BUY",
          createdAt: "2026-12-16 15:15:00",
        },
        {
          id: 103,
          jobName: "job_manual_backup",
          status: "WARN",
          durationMs: 80,
          summary: `状态 FAILED（NAS UNCONFIGURED），保存于 ${localPath}`,
          localPath,
          nasStatus: "UNCONFIGURED",
          createdAt: "2026-12-16 17:05:00",
        },
      ],
    },
  });
  const text = Array.from(root.querySelectorAll("section.panel p.line"))
    .map((el) => el.textContent ?? "")
    .join("\n");
  for (const cnLabel of [
    "铁律止损",
    "移动止盈",
    "时间止损",
    "跌停顺延",
    "目标止盈",
    "低吸买点",
    "失败",
    "未配置",
  ]) {
    expect(text).toContain(cnLabel);
  }
  expect(text).toContain(localPath);
  for (const rawEnum of [
    "STOP_LOSS",
    "TRAILING_STOP",
    "TIME_STOP",
    "TARGET_PROFIT",
    "TAKE_PROFIT",
    "LOW_BUY",
    "LIMIT_DOWN_NEXT_OPEN",
    "FAILED",
    "UNCONFIGURED",
  ]) {
    expect(text).not.toContain(rawEnum);
  }
});
