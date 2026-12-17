// @vitest-environment jsdom
import { createApp, defineComponent, h, type Component, type App } from "vue";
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
import Watch from "../src/Watch.vue";
import { useDesk } from "../src/api";
import { webhookError } from "../src/rules";

let app: App;
const root = document.body.appendChild(document.createElement("div"));
const flush = () => new Promise((resolve) => setTimeout(resolve, 20));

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

function setInput(input: HTMLInputElement, value: string) {
  input.value = value;
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

async function selectNaiveOption(
  container: ParentNode,
  ariaLabel: string,
  optionText: string,
) {
  const trigger = container.querySelector<HTMLElement>(
    `[aria-label="${ariaLabel}"] .n-base-selection`,
  );
  expect(trigger, `NSelect "${ariaLabel}" not found`).toBeTruthy();
  trigger!.click();
  await flush();
  const options = [
    ...document.body.querySelectorAll<HTMLElement>(".n-base-select-option"),
  ];
  const target = options.find((el) => el.textContent?.includes(optionText));
  expect(target, `Option "${optionText}" not found`).toBeTruthy();
  target!.click();
  await flush();
}

async function render(
  view: Component,
  data: Record<string, unknown>,
  props = {},
) {
  const fn = vi.fn(async (url: string, _opts: RequestInit) =>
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
    .component(
      "RouterLink",
      defineComponent({
        props: { to: { type: String, default: "" } },
        setup(p, { slots }) {
          return () => h("a", { href: p.to }, slots.default?.());
        },
      }),
    );
  app.mount(root);
  await flush();
  return fn;
}

beforeEach(() => {
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: { getItem: () => null, setItem: () => undefined },
  });
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
  if (!Element.prototype.scrollTo) {
    Element.prototype.scrollTo = vi.fn();
  }
  if (typeof globalThis.ResizeObserver === "undefined") {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as unknown as typeof ResizeObserver;
  }
});

afterEach(() => {
  app?.unmount();
  document.body.querySelectorAll(".n-modal-container, .v-binder-follower-container").forEach((n) => n.remove());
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

it("红灯防守展示轻仓试错横幅与精选卡片", async () => {
  await render(Home, {
    dashboard: {
      ...dashboard,
      temperature: { level: "RED", suggestedPosMin: 0, suggestedPosMax: 20 },
      candidateEmptyReason: null,
      topCandidates: [
        {
          tier: "TOP_PICK",
          stageStatus: "FINAL_SELECTED",
          pickStyle: "LURK",
          redTrialMode: true,
          positionScalePct: 50,
          name: "红灯防御标的",
          id: 1,
          code: "600001",
          board: "MAIN",
          sectorName: "电力",
          suggestedShares: 1000,
          suggestedAmount: "10000.00",
        },
      ],
    },
  });
  expect(root.textContent).toContain("大盘处于红灯防守期");
  expect(root.textContent).toContain("红灯防御标的");
  expect(root.textContent).toContain("红灯防守 · 轻仓试错 / 等企稳");
});

it("漏斗冷启动", async () => {
  await render(Screener, {
    "screener/runs/latest": null,
    "screener/candidates": { items: [], total: 0, availableSectors: [] },
  });
  expect(root.textContent).toContain("尚未运行盘后选股");
  expect(
    [...root.querySelectorAll("button")].map((b) => b.textContent?.trim()),
  ).toContain("手动重跑选股");
});

it("弹窗预填计划与可改税费", async () => {
  await render(
    Trade,
    {
      "portfolio/overview": { positions: [] },
      settings: {},
      "portfolio/fee-preview": {
        totalFee: "5.10",
        commission: "5.00",
        transferFee: "0.10",
        stampDuty: "0.00",
        grossAmount: "10000.00",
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
  const inputs = [
    ...document.body.querySelectorAll<HTMLInputElement>(".numbers input"),
  ];
  expect(inputs.map((x) => x.value)).toEqual([
    "10.00",
    "1000",
    expect.any(String),
    "5.10",
    "9.30",
    "11.60",
  ]);
  setInput(inputs[3], "6.10");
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
  const writes = fetch.mock.calls.filter(
    ([u, req]) => String(u).endsWith("/settings") && req.method === "PUT",
  );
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
  const input = document.body.querySelector<HTMLInputElement>(
    'input[aria-label="成交股数（股）"]',
  )!;
  setInput(input, "2500");
  document.body
    .querySelector(".n-modal form")!
    .dispatchEvent(new Event("submit", { cancelable: true }));
  await flush();
  expect(document.body.textContent).toContain(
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
  expect(root.textContent).toContain("震荡期建议控制总仓位不超 50%");
  expect(root.textContent).toContain("底线安全排雷后无合格可买主板标的，建议空仓观望");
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

it("红灯空候选直接展示空态与防守横幅", async () => {
  await render(Home, {
    dashboard: {
      ...dashboard,
      temperature: { level: "RED" },
      candidateEmptyReason: "MARKET_RED",
    },
  });
  expect(root.textContent).toContain("大盘处于红灯防守期");
  expect(root.textContent).toContain("底线安全排雷后无合格可买主板标的，建议空仓观望");
});

it("选股页默认展示终审精选卡片并可切换 35 强审评轨迹分页", async () => {
  await render(Screener, {
    "screener/runs/latest": {
      id: 1,
      tradeDate: "2026-12-18",
      status: "SUCCESS",
      activeBoards: ["MAIN"],
      n0Universe: 5300,
      n1BoardSafe: 1320,
      n2WideNet: 35,
      n3Preliminary: 11,
      n4FinalSelected: 1,
      llmCallsUsed: 8,
      llmDegraded: false,
    },
    "screener/candidates": {
      items: [
        {
          tier: "TOP_PICK",
          stageStatus: "FINAL_SELECTED",
          pickStyle: "LURK",
          id: 1,
          code: "600001",
          name: "标的A",
          board: "MAIN",
          sectorName: "工业金属",
          sTrack: 82,
          sKronos: 84,
          sAi: 88,
          sFinal: 85.0,
          rrRatio: "2.15",
        },
        {
          tier: "NEAR_MISS",
          stageStatus: "LOW_RR",
          pickStyle: "BREAKOUT",
          id: 2,
          code: "600002",
          name: "标的B",
          board: "MAIN",
          sectorName: "半导体",
          sTrack: 76,
          sKronos: 42,
          sAi: null,
          sFinal: 59.0,
          rrRatio: "0.95",
        },
      ],
      total: 51,
      availableSectors: ["工业金属", "半导体"],
    },
  });
  expect(root.textContent).toContain("标的A");
  expect(root.textContent).not.toContain("标的B");
  const wideTab = [...root.querySelectorAll<HTMLElement>(".n-tabs-tab")].find(
    (el) => el.textContent?.includes("宽网 35 强"),
  )!;
  wideTab.click();
  await flush();
  expect(root.textContent).toContain("标的B");
  expect(root.textContent).toContain("本页共 2 条");
  expect(root.textContent).toContain("检索总数 51");
});

it.each([
  ["150", "10"],
  ["0", "10"],
  ["-100", "10"],
  ["100.5", "10"],
  ["100", "0"],
  ["100", "-2"],
])("买入 %s 股价格 %s 取消防抖且不请求预览", async (shares, price) => {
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
  setInput(
    document.body.querySelector<HTMLInputElement>(
      'input[aria-label="成交股数（股）"]',
    )!,
    shares,
  );
  setInput(
    document.body.querySelector<HTMLInputElement>(
      'input[aria-label="成交价格（元）"]',
    )!,
    price,
  );
  await new Promise((resolve) => setTimeout(resolve, 240));
  expect(document.body.textContent).toContain(
    +price <= 0
      ? "请填写大于 0 的成交价格"
      : "A 股买入股数必须为 100 股的整数倍",
  );
  expect(fetch.mock.calls.some(([url]) => url.includes("fee-preview"))).toBe(
    false,
  );
});

it("无效股数忽略已在途的旧预览", async () => {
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
  setInput(
    document.body.querySelector<HTMLInputElement>(
      'input[aria-label="成交股数（股）"]',
    )!,
    "150",
  );
  finish(Response.json({ code: "OK", data: { grossAmount: "999.99" } }));
  await flush();
  expect(document.body.textContent).not.toContain("999.99");
  expect(document.body.textContent).toContain("100 股的整数倍");
});

it("模拟仓二次确认后才提交并刷新", async () => {
  const paper = { positions: [], navCurve: [], totalClosedTrades: 0 };
  const fetch = await render(Portfolio, {
    "portfolio/overview": { positions: [] },
    "portfolio/trades": { items: [], total: 0 },
    "paper/overview": paper,
    "paper/reset": paper,
    "paper/trades": { items: [], total: 0 },
  });
  const tabEl = [...root.querySelectorAll<HTMLElement>(".n-tabs-tab")].find(
    (el) => el.textContent?.trim() === "10 万系统模拟仓",
  )!;
  tabEl.click();
  await flush();
  expect(root.textContent).toContain(
    "10万模拟仓正在等待首个符合 V3.0 双风格买点与温度计纪律的交易信号自动建仓",
  );
  const clickBtn = (label: string, scope: ParentNode = root) =>
    Array.from(scope.querySelectorAll<HTMLButtonElement>("button"))
      .find((b) => b.textContent?.trim() === label)!
      .click();

  // 打开 NModal 二次确认并点击取消，不应提交 reset
  clickBtn("一键重置 10 万起点");
  await flush();
  expect(document.body.textContent).toContain(
    "确定重置「10 万系统模拟仓」？将清空旧模拟历史并以 100,000 元重新开启 V3.0 验钞周期，不影响实盘账本。",
  );
  clickBtn("取消", document.body);
  await flush();
  expect(fetch.mock.calls.some(([url]) => url.endsWith("/reset"))).toBe(false);

  // 再次打开并确认重置
  clickBtn("一键重置 10 万起点");
  await flush();
  clickBtn("确认重置", document.body);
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
  await selectNaiveOption(root, "回测模式", "完整 Kronos AI");
  const submit = root.querySelector<HTMLButtonElement>(
    'form button[type="submit"]',
  )!;
  expect(submit.disabled).toBe(false);
  const yearBtn = [...root.querySelectorAll<HTMLButtonElement>("form button")].find(
    (b) => b.textContent?.trim() === "近 1 年",
  )!;
  yearBtn.click();
  await flush();
  expect(submit.disabled).toBe(true);
  expect(root.textContent).toContain("95");
  const monthBtn = [...root.querySelectorAll<HTMLButtonElement>("form button")].find(
    (b) => b.textContent?.trim() === "近 1 月",
  )!;
  monthBtn.click();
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
    startDate: "2026-01-01",
    endDate: "2026-06-01",
  };
  const second = { ...first, id: 2, progressPct: 40 };
  const fetch = await render(Backtest, {
    settings,
    backtests: { items: [first, second], total: 2 },
    "backtests/1": first,
    "backtests/2": second,
  });
  const signal = (id: number) =>
    fetch.mock.calls.find(([url]) => url.endsWith("/backtests/" + id))![1]
      .signal!;
  await selectNaiveOption(root, "历史运行", "记录 2");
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

it("任务日志表格全量映射 Phase 1 与 Phase 2 及 V2.0 雷达任务名且不回退系统任务", async () => {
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
    ["radar_premarket", "盘前全球视野映射"],
    ["job_radar_postmarket", "盘后产业风口复盘"],
    ["radar_intraday", "盘中产业雷达轻巡检"],
    ["radar_sandbox_backfill", "沙盘推演复盘回填"],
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

it("4位小数成交价触发税费预览与含费成本价开关全流程", async () => {
  const position = {
    code: "600001",
    name: "测试标的",
    latestPrice: "5.5905",
    stopLossPrice: "5.00",
    targetProfitPrice: "6.50",
    totalShares: 1000,
    sellableShares: 1000,
    frozenShares: 0,
  };
  const fn = vi.fn(async (url: string, opts?: RequestInit) => {
    const path = url.replace("/api/v1/", "").split("?")[0];
    if (path === "portfolio/overview")
      return Response.json({ code: "OK", data: { positions: [position] } });
    if (path === "settings")
      return Response.json({
        code: "OK",
        data: { defaultStopLossPct: "7", minRrRatio: "2" },
      });
    if (path === "portfolio/fee-preview") {
      const body = JSON.parse(String(opts?.body ?? "{}"));
      const gross = (Number(body.price) * Number(body.shares)).toFixed(2);
      return Response.json({
        code: "OK",
        data: {
          grossAmount: gross,
          commission: "5.00",
          transferFee: "0.06",
          stampDuty: "0.00",
          totalFee: "5.06",
        },
      });
    }
    if (path === "portfolio/trades" && opts?.method === "POST") {
      const body = JSON.parse(String(opts.body));
      return Response.json({
        code: "OK",
        data: {
          trade: {
            side: body.side,
            name: "测试标的",
            shares: body.shares,
            realizedNetPnl: "0.00",
          },
          overview: { positions: [position] },
        },
      });
    }
    if (path === "stocks/search") {
      return Response.json({
        code: "OK",
        data: [
          { code: "600002", name: "新标的", board: "MAIN", boardAllowed: true },
        ],
      });
    }
    return Response.json({ code: "OK", data: null });
  });
  vi.stubGlobal("fetch", fn);
  app = createApp({
    render: () =>
      h(Trade, {
        order: {
          side: "BUY",
          seed: {
            code: "600001",
            name: "测试标的",
            latestClose: "5.5905",
            suggestedShares: 1000,
            stopLossPrice: "5.1992",
            targetPrice: "6.3732",
          },
        },
      }),
  });
  app
    .provide(routeLocationKey, { params: {} } as RouteLocationNormalizedLoaded)
    .use(createPinia())
    .component("RouterLink", { template: "<div/>", render: () => h("div") });
  app.mount(root);
  await new Promise((r) => setTimeout(r, 250));

  const feePreviewCalls = () =>
    fn.mock.calls.filter(([u]) => String(u).includes("fee-preview"));
  expect(feePreviewCalls().length).toBeGreaterThanOrEqual(1);
  expect(
    JSON.parse(String(feePreviewCalls().at(-1)![1]?.body)),
  ).toMatchObject({ side: "BUY", price: "5.5905", shares: 1000 });

  const priceInput = document.body.querySelector<HTMLInputElement>(
    'input[aria-label="成交价格（元）"]',
  )!;
  const sharesInput = document.body.querySelector<HTMLInputElement>(
    'input[aria-label="成交股数（股）"]',
  )!;
  const feeInput = document.body.querySelector<HTMLInputElement>(
    'input[aria-label="交易税费（元）"]',
  )!;
  const feeCheckbox = document.body.querySelector<HTMLElement>(
    ".fee-toggle .n-checkbox",
  )!;
  expect(feeCheckbox).toBeTruthy();
  expect(feeCheckbox.getAttribute("aria-checked")).toBe("false");
  expect(feeInput.value).toBe("5.06");
  expect(feeInput.disabled).toBe(false);

  // 勾选含费成本价开关
  feeCheckbox.click();
  await flush();
  expect(feeCheckbox.getAttribute("aria-checked")).toBe("true");
  expect(feeInput.value).toBe("0.00");
  expect(feeInput.disabled).toBe(true);
  expect(document.body.textContent).toContain(
    "成交额 5590.50 · 实计税费 0.00（已勾选含费成本价，不重复计费）",
  );

  // 修改价格与股数后仍保持 totalFeeOverride="0.00" 且刷新成交额
  setInput(priceInput, "5.6005");
  setInput(sharesInput, "2000");
  await new Promise((r) => setTimeout(r, 250));
  expect(feeInput.value).toBe("0.00");
  expect(feeInput.disabled).toBe(true);
  expect(document.body.textContent).toContain(
    "成交额 11201.00 · 实计税费 0.00（已勾选含费成本价，不重复计费）",
  );

  // 提交携带 4 位小数 price 与 totalFeeOverride="0.00"
  document.body
    .querySelector(".n-modal form")!
    .dispatchEvent(new Event("submit", { cancelable: true }));
  await flush();
  const buyPost = fn.mock.calls.find(
    ([u, o]) => String(u).endsWith("/portfolio/trades") && o?.method === "POST",
  )!;
  expect(JSON.parse(String(buyPost[1]?.body))).toMatchObject({
    side: "BUY",
    price: "5.6005",
    shares: 2000,
    totalFeeOverride: "0.00",
  });

  // 取消勾选恢复自动估算与可编辑
  feeCheckbox.click();
  await flush();
  expect(feeCheckbox.getAttribute("aria-checked")).toBe("false");
  expect(feeInput.disabled).toBe(false);
  expect(feeInput.value).toBe("5.06");
  expect(document.body.textContent).toContain("佣金 5.00");

  // 再次勾选后通过搜索 pick() 切换标的，开关重置为 false
  feeCheckbox.click();
  await flush();
  expect(feeCheckbox.getAttribute("aria-checked")).toBe("true");
  const searchInput = document.body.querySelector<HTMLInputElement>(
    'input[aria-label="股票联想"]',
  )!;
  setInput(searchInput, "600002");
  await new Promise((r) => setTimeout(r, 320));
  document.body.querySelector<HTMLButtonElement>(".results button")!.click();
  await flush();
  expect(feeCheckbox.getAttribute("aria-checked")).toBe("false");
});

it("含费开关在切换卖出模式后隐藏且提交不携带锁定0.00", async () => {
  const position = {
    code: "600001",
    name: "测试标的",
    latestPrice: "5.5905",
    stopLossPrice: "5.00",
    targetProfitPrice: "6.50",
    totalShares: 1000,
    sellableShares: 1000,
    frozenShares: 0,
  };
  const fetch = await render(
    Trade,
    {
      "portfolio/overview": { positions: [position] },
      settings: { defaultStopLossPct: "7", minRrRatio: "2" },
      "portfolio/fee-preview": {
        grossAmount: "5590.50",
        commission: "5.00",
        transferFee: "0.06",
        stampDuty: "2.80",
        totalFee: "7.86",
      },
      "portfolio/trades": {
        trade: {
          side: "SELL",
          name: "测试标的",
          shares: 1000,
          realizedNetPnl: "100.00",
        },
        overview: { positions: [] },
      },
    },
    { order: { side: "BUY", seed: position } },
  );
  await new Promise((r) => setTimeout(r, 250));
  const feeCheckbox = document.body.querySelector<HTMLElement>(
    ".fee-toggle .n-checkbox",
  )!;
  feeCheckbox.click();
  await flush();
  expect(feeCheckbox.getAttribute("aria-checked")).toBe("true");

  const sellBtn = [...document.body.querySelectorAll("button")].find(
    (b) => b.textContent?.trim() === "卖出",
  )!;
  sellBtn.click();
  await new Promise((r) => setTimeout(r, 250));
  expect(document.body.querySelector(".fee-toggle")).toBeNull();

  document.body
    .querySelector(".n-modal form")!
    .dispatchEvent(new Event("submit", { cancelable: true }));
  await flush();
  const post = fetch.mock.calls.find(
    ([u, o]) => String(u).endsWith("/portfolio/trades") && o?.method === "POST",
  )!;
  const payload = JSON.parse(String(post[1].body));
  expect(payload.side).toBe("SELL");
  expect(payload.totalFeeOverride).toBeUndefined();
});

it("买入5位小数价格即时提示价格最多支持4位小数且不触发预览", async () => {
  const fetch = await render(
    Trade,
    { "portfolio/overview": { positions: [] }, settings: {} },
    {
      order: {
        side: "BUY",
        seed: {
          code: "600001",
          suggestedShares: 100,
          latestClose: "5.5905",
          stopLossPrice: "5.1992",
          targetPrice: "6.3732",
        },
      },
    },
  );
  const priceInput = document.body.querySelector<HTMLInputElement>(
    'input[aria-label="成交价格（元）"]',
  )!;
  setInput(priceInput, "5.59051");
  await new Promise((r) => setTimeout(r, 240));
  expect(document.body.textContent).toContain("价格最多支持 4 位小数");
  expect(fetch.mock.calls.some(([u]) => String(u).includes("fee-preview"))).toBe(
    false,
  );
});

it("调整风险线支持4位小数并拦截5位小数", async () => {
  const position = {
    code: "600001",
    name: "测试标的",
    latestPrice: "5.5905",
    stopLossPrice: "5.00",
    targetProfitPrice: "6.00",
    totalShares: 1000,
    sellableShares: 1000,
    frozenShares: 0,
    trailingEnabled: false,
  };
  const fetch = await render(
    Trade,
    {
      "portfolio/overview": { positions: [position] },
      settings: {},
      "portfolio/positions/600001/discipline": position,
    },
    { order: { side: "risk", seed: position } },
  );
  expect(document.body.querySelector(".fee-toggle")).toBeNull();
  const stopInput = document.body.querySelector<HTMLInputElement>(
    'input[aria-label="铁律止损价"]',
  )!;
  const targetInput = document.body.querySelector<HTMLInputElement>(
    'input[aria-label="第一目标止盈价"]',
  )!;
  setInput(stopInput, "5.20051");
  setInput(targetInput, "6.2005");
  document.body
    .querySelector(".n-modal form")!
    .dispatchEvent(new Event("submit", { cancelable: true }));
  await flush();
  expect(document.body.textContent).toContain("价格最多支持 4 位小数");
  expect(fetch.mock.calls.some(([u]) => String(u).includes("/discipline"))).toBe(
    false,
  );

  setInput(stopInput, "5.2005");
  document.body
    .querySelector(".n-modal form")!
    .dispatchEvent(new Event("submit", { cancelable: true }));
  await flush();
  const patch = fetch.mock.calls.find(([u]) =>
    String(u).endsWith("/portfolio/positions/600001/discipline"),
  )!;
  expect(JSON.parse(String(patch[1].body))).toEqual({
    stopLossPrice: "5.2005",
    targetProfitPrice: "6.2005",
    trailingEnabled: false,
  });
});

it("自选股自定义价位支持4位小数并精准拦截5位小数", async () => {
  let desk!: ReturnType<typeof useDesk>;
  const fn = vi.fn(async (url: string, _opts?: RequestInit) =>
    Response.json({
      code: "OK",
      data: url.includes("watchlist?")
        ? {
            items: [
              {
                id: 1,
                code: "600010",
                thscode: "600010.SH",
                name: "星野科技",
                board: "MAIN",
                boardAllowed: true,
                latestPrice: "5.5905",
                customBuyLow: "5.50",
                customBuyHigh: "5.80",
                customStopLoss: "5.20",
                customTargetPrice: "6.50",
                latestRrRatio: "2.30",
                intradayWatchEnabled: true,
                notes: "",
                createdAt: "2026-12-16",
              },
            ],
            total: 1,
            page: 1,
            pageSize: 50,
          }
        : {},
    }),
  );
  vi.stubGlobal("fetch", fn);
  const pinia = createPinia();
  app = createApp({
    setup() {
      desk = useDesk();
      return () => h(Watch);
    },
  });
  app
    .provide(routeLocationKey, { params: {} } as RouteLocationNormalizedLoaded)
    .use(pinia)
    .component("RouterLink", { template: "<div/>", render: () => h("div") });
  app.mount(root);
  await flush();

  const itemForm = root.querySelector<HTMLFormElement>("form.line")!;
  expect(itemForm.hasAttribute("novalidate")).toBe(true);
  const priceInputs = [
    ...itemForm.querySelectorAll<HTMLInputElement>(".short input"),
  ];
  expect(priceInputs).toHaveLength(4);
  for (const input of priceInputs) {
    expect(input.getAttribute("pattern")).toBe("[0-9]+([.][0-9]{1,4})?");
  }

  // 5 位小数拦截并提示精准中文
  setInput(priceInputs[0], "5.59051");
  itemForm.dispatchEvent(new Event("submit", { cancelable: true }));
  await flush();
  expect(desk.notice).toBe("价格最多支持 4 位小数");
  expect(fn.mock.calls.some(([, o]) => o?.method === "PUT")).toBe(false);

  // 非正数拦截并提示大于 0 的对应字段
  setInput(priceInputs[0], "0");
  itemForm.dispatchEvent(new Event("submit", { cancelable: true }));
  await flush();
  expect(desk.notice).toBe("请填写大于 0 的低吸下限");
  expect(fn.mock.calls.some(([, o]) => o?.method === "PUT")).toBe(false);

  // 4 位小数正常提交保存
  setInput(priceInputs[0], "5.5905");
  setInput(priceInputs[1], "5.8005");
  setInput(priceInputs[2], "5.2005");
  setInput(priceInputs[3], "6.5005");
  itemForm.dispatchEvent(new Event("submit", { cancelable: true }));
  await flush();
  const put = fn.mock.calls.find(([, o]) => o?.method === "PUT")!;
  expect(JSON.parse(String(put[1]?.body))).toEqual({
    intradayWatchEnabled: true,
    customBuyLow: "5.5905",
    customBuyHigh: "5.8005",
    customStopLoss: "5.2005",
    customTargetPrice: "6.5005",
  });
});
