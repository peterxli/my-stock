// @vitest-environment jsdom
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { createApp, defineComponent, h, type App, type Component } from "vue";
import { createPinia } from "pinia";
import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";
import {
  routeLocationKey,
  routerKey,
  type RouteLocationNormalizedLoaded,
} from "vue-router";
import {
  cn,
  formatBoardsBadge,
  paperMatchActionLabel,
  paperMatchActions,
  pickStyleLabel,
  pickStyles,
  signals,
  stageStatusLabel,
  strategyStyleLabel,
  strategyStyles,
  v3StageStatuses,
} from "../src/labels";
import { checkV3Settings } from "../src/rules";
import { options } from "../src/chart";
import { download, useDesk } from "../src/api";
import V3PickCard from "../src/V3PickCard.vue";
import Home from "../src/Home.vue";
import Screener from "../src/Screener.vue";
import Stock from "../src/Stock.vue";
import Paper from "../src/Paper.vue";
import Backtest from "../src/Backtest.vue";
import V3SettingsPanel from "../src/V3SettingsPanel.vue";
import type {
  CandidateDto,
  StockDetailDto,
  V3EngineSettingsDto,
} from "../src/contract";

let app: App;
const root = document.body.appendChild(document.createElement("div"));
const flush = () => new Promise((resolve) => setTimeout(resolve, 25));

function setInput(input: HTMLInputElement, value: string) {
  input.value = value;
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

const baseCandidate: CandidateDto = {
  id: 11,
  tradeDate: "2026-12-18",
  code: "600219",
  thscode: "600219.SH",
  name: "南山铝业",
  board: "MAIN",
  boardAllowed: true,
  sectorName: "工业金属·铝",
  source: "SYSTEM",
  patternType: "PULLBACK",
  tier: "TOP_PICK",
  latestClose: "10.00",
  buyMid: "10.00",
  buyLow: "9.85",
  buyHigh: "10.05",
  stopLossPrice: "9.55",
  stopLossPct: "4.50",
  targetPrice: "10.90",
  targetGainPct: "9.00",
  rrRatio: "2.00",
  suggestedShares: 2000,
  suggestedAmount: "20000.00",
  capitalInsufficient: false,
  kronosStatus: "OK",
  summarySource: "LLM",
  plainWhyFocus: "上游氧化铝涨价叠加去库共振",
  plainRiskTips: "无重大利空公告",
  plainTomorrowPlan: "低吸区间分批挂单",
  intradayWatchEnabled: true,
  removedFromToday: false,
  pickStyle: "LURK",
  initialStyle: "LURK",
  stageStatus: "FINAL_SELECTED",
  stageReason: "综合终局分第一，逻辑与空间共振",
  inWideNet: true,
  passedPreliminary: true,
  sLurk: 82.0,
  sBreak: 60.0,
  sTrack: 82.0,
  sKronos: 85.0,
  sAi: 90.0,
  sFinal: 86.1,
  kronosP20: "9.48",
  kronosP50: "10.90",
  kronosP80: "11.50",
  techSupportPrice: "9.55",
  stopAnchorSource: "源自 20 日均线支撑 9.55 元，高于 P20 下轨 9.48 元",
  targetFormulaNote: "低位潜伏型取 Kronos P50 中位目标 10.90 元",
  sectorCrowdingStage: "LURKING",
  catalystMatched: true,
  catalystSummary: "沪铝仓单 5 日去库 -7.0% 触发强共振",
  aiVeto: false,
  aiCoreLogic: "上游铝土矿涨价增厚吨毛利，股价回踩 20 日线缩量企稳。",
  aiRiskAudit: "近 30 天无大股东减持或大额解禁，业绩预告加速。",
  noticeMissing: false,
  redTrialMode: false,
  positionScalePct: 100,
};

const defaultV3Settings: V3EngineSettingsDto = {
  strategyStyle: "BALANCED",
  quotaGreen: 5,
  quotaYellow: 4,
  quotaRed: 2,
  redPositionScalePct: 50,
  wideNetSize: 35,
  stopCorridorMinPct: "3.0",
  stopCorridorMaxPct: "8.0",
  breakoutP80WeightPct: 50,
  minRrBalanced: "1.2",
  minRrConservative: "1.5",
  minRrAggressive: "1.1",
  maxLlmCallsPerRun: 10,
  maxPerSector: 2,
  breakoutGapAbortPct: "2.0",
  updatedAt: "2026-12-18 16:00:00",
};

async function mountView(
  view: Component,
  handler: (url: string, opts?: RequestInit) => Response | Promise<Response>,
  props: Record<string, unknown> = {},
  routeParams: Record<string, unknown> = {},
) {
  const fetchSpy = vi.fn(handler);
  vi.stubGlobal("fetch", fetchSpy);
  const pushSpy = vi.fn();
  const pinia = createPinia();
  app = createApp({ render: () => h(view, props) });
  app
    .provide(routeLocationKey, {
      params: routeParams,
      query: {},
    } as unknown as RouteLocationNormalizedLoaded)
    .provide(routerKey, { push: pushSpy } as unknown as never)
    .use(pinia)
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
  return { fetchSpy, pushSpy, pinia };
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
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
  if (!Element.prototype.scrollIntoView) {
    Element.prototype.scrollIntoView = vi.fn();
  }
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
  document.body
    .querySelectorAll(".n-modal-container, .v-binder-follower-container")
    .forEach((n) => n.remove());
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("V3.0 中文枚举映射与防御性兜底", () => {
  it("全量 V3.0 枚举映射到规范中文且兜底绝不外露裸英文", () => {
    for (const [k, v] of Object.entries({
      ...strategyStyles,
      ...pickStyles,
      ...v3StageStatuses,
      ...paperMatchActions,
    })) {
      expect(cn(k)).toBe(v);
      expect(cn(k)).toMatch(/[\u4e00-\u9fa5]/);
      expect(cn(k)).not.toMatch(/^[A-Z0-9_]+$/);
    }
    expect(strategyStyleLabel("UNKNOWN_STYLE")).toBe("均衡波段");
    expect(pickStyleLabel("UNKNOWN_PICK")).toBe("观察中");
    expect(stageStatusLabel("UNKNOWN_STAGE")).toBe("其他");
    expect(paperMatchActionLabel("SKIPPED_GAP_TOO_HIGH")).toBe("跳空过高放弃");
    expect(paperMatchActionLabel("UNKNOWN_ACT")).toBe("其他");
    expect(formatBoardsBadge(["MAIN"])).toBe(
      "仅沪深主板 60/00 · 每日精选 100% 可买",
    );
    expect(formatBoardsBadge(["MAIN", "CHINEXT"])).toContain("沪深主板 / 创业板");
    expect(signals.BREAKOUT_BUY).toBe("突破买点");
    expect(cn("BREAKOUT_BUY")).toBe("突破买点");
    expect(`${cn("BUY")} · ${cn("BREAKOUT_BUY")}`).toBe("买入 · 突破买点");
  });

  it("五步漏斗激活态样式具备浅/深双主题高对比度前景色与子元素继承规则", () => {
    const cssPath = existsSync(resolve(process.cwd(), "src/style.css"))
      ? resolve(process.cwd(), "src/style.css")
      : resolve(process.cwd(), "frontend/src/style.css");
    const css = readFileSync(cssPath, "utf8");
    expect(css).toMatch(
      /\.v3-funnel-step\.n-button--primary-type\s*\{[\s\S]*--n-text-color:\s*#ffffff[\s\S]*color:\s*#ffffff/,
    );
    expect(css).toMatch(
      /\.dark\s+\.v3-funnel-step\.n-button--primary-type\s*\{[\s\S]*--n-text-color:\s*#022c22[\s\S]*color:\s*#022c22/,
    );
    expect(css).toContain(".v3-funnel-step.n-button--primary-type .metric-value");
    expect(css).toContain(".v3-funnel-step.n-button--primary-type .muted-text");
    expect(css).toMatch(
      /\.v3-funnel-step\.n-button--primary-type\s+\.metric-value,[\s\S]*?\.v3-funnel-step\.n-button--primary-type\s+\.muted-text\s*\{[\s\S]*?color:\s*inherit;/,
    );
  });
});

describe("V3PickCard.vue 双风格精选卡片", () => {
  it("渲染正常态、红灯轻仓试错、公告暂缺与降级态，并正确透传 5 秒记实盘预填", async () => {
    const booked: CandidateDto[] = [];
    const cardData: CandidateDto = {
      ...baseCandidate,
      pickStyle: "BREAKOUT",
      noticeMissing: true,
      redTrialMode: true,
      positionScalePct: 50,
      sAi: null,
      summarySource: "RULE_TEMPLATE",
    };
    await mountView(
      V3PickCard,
      async () => Response.json({ code: "OK", data: null }),
      {
        candidate: cardData,
        redMode: true,
        llmDegraded: true,
        onBook: (c: CandidateDto) => booked.push(c),
      },
    );
    expect(root.textContent).toContain("强势突破");
    expect(root.textContent).toContain("综合 86.1 分");
    expect(root.textContent).toContain("红灯防守 · 轻仓试错 / 等企稳");
    expect(root.textContent).toContain("近期公告暂缺，下单前请核对");
    expect(root.textContent).toContain("规则降级");
    expect(root.textContent).toContain("明日建议突破确认区间");
    expect(root.textContent).toContain("仓位 50%");

    const bookBtn = [...root.querySelectorAll("button")].find((b) =>
      b.textContent?.includes("5 秒记实盘"),
    )!;
    bookBtn.click();
    await flush();
    expect(booked).toHaveLength(1);
    expect(booked[0]).toMatchObject({
      code: "600219",
      stopLossPrice: "9.55",
      targetPrice: "10.90",
    });
  });
});

describe("Screener.vue 五步漏斗、作战风格重算与 35 强交集筛选", () => {
  it("支持 5 步漏斗点击联动、风格切换即时重算、409 并发提示与 Excel ZIP 头校验", async () => {
    const wideItems: CandidateDto[] = [
      baseCandidate,
      {
        ...baseCandidate,
        id: 12,
        code: "600519",
        name: "一票否决股",
        pickStyle: "BREAKOUT",
        initialStyle: "BREAKOUT",
        stageStatus: "VETOED",
        aiVeto: true,
        aiVetoReason: "大股东拟清仓减持 5%",
        sFinal: 72.0,
      },
      {
        ...baseCandidate,
        id: 13,
        code: "600888",
        name: "集中度递补股",
        stageStatus: "SECTOR_CAP_REPLACED",
        stageReason: "同板块已有 2 只更高分标的入选，按行业集中度风控自动递补",
        sFinal: 84.0,
      },
    ];
    const zipBytes = new Uint8Array([80, 75, 3, 4, 20, 0, 0, 0]);
    let runTriggerCount = 0;

    const { fetchSpy, pushSpy } = await mountView(Screener, async (url, opts) => {
      const path = url.replace("/api/v1/", "").split("?")[0];
      if (path === "screener/runs/latest") {
        return Response.json({
          code: "OK",
          data: {
            id: 9,
            tradeDate: "2026-12-18",
            status: "SUCCESS",
            activeStyle: "BALANCED",
            activeBoards: ["MAIN"],
            n0Universe: 5585,
            n1BoardSafe: 1320,
            n2WideNet: 35,
            n3Preliminary: 11,
            n4FinalSelected: 1,
            llmCallsUsed: 8,
            llmDegraded: false,
            startedAt: "2026-12-18 16:06:00",
            finishedAt: "2026-12-18 16:08:40",
          },
        });
      }
      if (path === "screener/v3/settings") {
        return Response.json({ code: "OK", data: defaultV3Settings });
      }
      if (path === "screener/candidates") {
        return Response.json({
          code: "OK",
          data: {
            items: wideItems,
            total: wideItems.length,
            page: 1,
            pageSize: 50,
            availableSectors: ["工业金属·铝"],
          },
        });
      }
      if (path === "screener/style" && opts?.method === "POST") {
        return Response.json({
          code: "OK",
          data: {
            strategyStyle: "AGGRESSIVE",
            recalculated: true,
            llmCallsUsed: 0,
            message: "ok",
            topCandidates: [
              { ...baseCandidate, name: "进取重算新龙头", sFinal: 91.2 },
            ],
          },
        });
      }
      if (path === "screener/runs/trigger") {
        runTriggerCount++;
        return Response.json(
          { code: "TASK_CONFLICT", message: "并发运行中" },
          { status: 409 },
        );
      }
      if (path === "screener/candidates/export") {
        return new Response(zipBytes, {
          headers: {
            "content-type":
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "content-disposition":
              "attachment; filename*=UTF-8''%E5%AE%BD%E7%BD%9135%E5%BC%BA_20261218.xlsx",
          },
        });
      }
      return Response.json({ code: "OK", data: null });
    });

    // 检查 5 步漏斗与状态徽章
    expect(root.textContent).toContain("1. 全市场股票池");
    expect(root.textContent).toContain("5585");
    expect(root.textContent).toContain("本轮 8 次 AI 调用 · 耗时 2分40秒");

    // 点击板块权限徽章跳转 /settings
    root.querySelector<HTMLButtonElement>(".v3-boards-btn")!.click();
    await flush();
    expect(pushSpy).toHaveBeenCalledWith("/settings");

    // 切换作战风格为「进取猎手」触发 POST /screener/style (recalculateNow: true)
    const aggRadio = [...root.querySelectorAll<HTMLElement>(".n-radio-button")].find(
      (el) => el.textContent?.includes("进取猎手"),
    )!;
    aggRadio.click();
    await flush();
    const styleCall = fetchSpy.mock.calls.find(([u]) =>
      String(u).endsWith("/screener/style"),
    )!;
    expect(JSON.parse(String(styleCall[1]?.body))).toEqual({
      strategyStyle: "AGGRESSIVE",
      recalculateNow: true,
    });
    expect(root.textContent).toContain("进取重算新龙头");

    // 点击漏斗第 4 步「4. AI 初审入围」自动切到页签 2 并携带初审晋级状态查询
    const step4Btn = [...root.querySelectorAll<HTMLButtonElement>(".v3-funnel-step")].find(
      (b) => b.textContent?.includes("4. AI 初审入围"),
    )!;
    step4Btn.click();
    await flush();
    expect(
      fetchSpy.mock.calls.some(([u]) =>
        String(u).includes("stageStatuses=FINAL_SELECTED%2CFINAL_ELIMINATED%2CVETOED%2CSECTOR_CAP_REPLACED"),
      ),
    ).toBe(true);
    expect(root.textContent).toContain("AI 终审一票否决：大股东拟清仓减持 5%");
    expect(root.textContent).toContain("集中度递补");

    // 手动重跑遇到 409 显示友好并发提示
    const rerunBtn = [...root.querySelectorAll("button")].find((b) =>
      b.textContent?.includes("手动重跑选股"),
    )!;
    rerunBtn.click();
    await flush();
    expect(runTriggerCount).toBe(1);

    // 验证无效 ZIP 头会被 download() 拦截
    await expect(
      download(new Blob(["not-a-zip"]), "测试"),
    ).rejects.toMatchObject({ code: "EXPORT" });
  });
});

describe("Stock.vue 终审档案与动态支撑止损/目标线图表", () => {
  it("ECharts 含动态支撑止损线与风格化目标线并渲染只读终审档案", async () => {
    const stockDetail = {
      ...baseCandidate,
      latestPrice: "10.00",
      dayChangePct: "1.20",
      bars: [
        { date: "2026-12-17", open: 9.8, high: 10.1, low: 9.7, close: 10.0, volume: 200 },
      ],
      kronosPoints: [
        { date: "2026-12-18", lowerBand: 9.48, medianClose: 10.9, upperBand: 11.5 },
      ],
      l1Checks: [],
      valuationSummary: "估值合理",
      newsList: [],
      pickStyle: "BREAKOUT",
      aiCommitteeArchive: {
        runId: 9,
        tradeDate: "2026-12-18",
        stageStatus: "FINAL_SELECTED",
        stageReason: "主线板块放量突破",
        initialStyle: "BREAKOUT",
        finalStyle: "BREAKOUT",
        sTrack: 84,
        sKronos: 81,
        sAi: 89,
        sFinal: 85.1,
        aiVeto: false,
        aiVetoReason: "",
        aiCoreLogic: "放量突破 60 日平台且机构净买。",
        aiRiskAudit: "近 30 天无减持解禁暗雷。",
        noticeTitles: ["关于 2026 年前三季度业绩预增公告", "关于回购股份进展公告"],
        noticeMissing: false,
      },
    } as unknown as StockDetailDto;

    const optLight = options(stockDetail, false);
    const optDark = options(stockDetail, true);
    const markLines = (optLight.series[0] as { markLine: { data: { name: string }[] } }).markLine.data;
    expect(markLines.map((m) => m.name)).toEqual([
      "动态支撑止损",
      "有效目标(P50/P80)",
    ]);
    expect(optLight.tooltip.backgroundColor).not.toBe(
      optDark.tooltip.backgroundColor,
    );

    await mountView(
      Stock,
      async (url) => {
        if (url.includes("/stocks/600219/detail")) {
          return Response.json({
            code: "OK",
            data: { ...stockDetail, bars: [] },
          });
        }
        return Response.json({ code: "OK", data: null });
      },
      {},
      { code: "600219" },
    );
    expect(root.textContent).toContain("AI 投委会终审档案");
    expect(root.textContent).toContain("关于 2026 年前三季度业绩预增公告");
    expect(root.textContent).toContain("止损锚点说明：源自 20 日均线支撑 9.55 元");
  });
});

describe("Home.vue 作战风格快捷切换与 35 强入口", () => {
  it("支持作战风格快捷切换即时重算并展示 35 强审评轨迹直达链接", async () => {
    const { fetchSpy } = await mountView(Home, async (url, opts) => {
      if (url.endsWith("/dashboard")) {
        return Response.json({
          code: "OK",
          data: {
            temperature: {
              tradeDate: "2026-12-18",
              snapshotPhase: "EOD",
              level: "GREEN",
              levelLabel: "进攻期",
              suggestedPosMin: 70,
              suggestedPosMax: 100,
              shChangePct: "0.80",
              hs300ChangePct: "0.65",
              limitDownCount: 5,
              plainSummary: "指数放量站上均线",
            },
            sentinel: {
              quoteSourceState: "PRIMARY_THS",
              llmStatus: "OK",
              marketPhase: "CLOSED_OFF_HOURS",
              isPaused: false,
            },
            positions: [],
            topCandidates: [baseCandidate],
            candidateEmptyReason: null,
            activeStyle: "BALANCED",
            latestRunSummary: {
              runId: 9,
              tradeDate: "2026-12-18",
              activeStyle: "BALANCED",
              n0Universe: 5585,
              n1BoardSafe: 1320,
              n2WideNet: 35,
              n3Preliminary: 11,
              n4FinalSelected: 1,
              llmCallsUsed: 8,
              llmDegraded: false,
              quotaLabel: "绿灯 · 今日精选 1 只",
            },
          },
        });
      }
      if (url.endsWith("/screener/style") && opts?.method === "POST") {
        return Response.json({
          code: "OK",
          data: {
            strategyStyle: "CONSERVATIVE",
            recalculated: true,
            llmCallsUsed: 0,
            message: "ok",
            topCandidates: [baseCandidate],
          },
        });
      }
      return Response.json({ code: "OK", data: null });
    });

    expect(root.textContent).toContain("作战风格：均衡波段");
    expect(root.textContent).toContain("绿灯 · 今日精选 1 只");
    const link = root.querySelector<HTMLAnchorElement>('a[href="/screener?tab=widenet"]');
    expect(link?.textContent).toContain("查看 35 强审评轨迹");

    const consRadio = [...root.querySelectorAll<HTMLElement>(".n-radio-button")].find(
      (el) => el.textContent?.includes("保守稳健"),
    )!;
    consRadio.click();
    await flush();
    expect(
      fetchSpy.mock.calls.some(
        ([u, o]) =>
          String(u).endsWith("/screener/style") &&
          o?.method === "POST" &&
          String(o.body).includes('"CONSERVATIVE"'),
      ),
    ).toBe(true);
  });
});

describe("Paper.vue 与 Backtest.vue V3.0 双风格联动", () => {
  it("模拟仓展示双风格战绩对照、温和重置引导与跳空过高放弃日志", async () => {
    await mountView(Paper, async (url) => {
      if (url.includes("/paper/overview")) {
        return Response.json({
          code: "OK",
          data: {
            initialCapital: "100000.00",
            totalAssets: "103500.00",
            totalReturnPct: "3.50",
            totalClosedTrades: 3,
            positions: [],
            navCurve: [],
            showV3ResetHint: true,
            styleStats: {
              lurk: {
                pickStyle: "LURK",
                totalTrades: 3,
                closedTrades: 3,
                winRatePct: "66.7",
                profitLossRatio: "2.10",
                netPnl: "3500.00",
                avgReturnPct: "4.20",
              },
              breakout: {
                pickStyle: "BREAKOUT",
                totalTrades: 0,
                closedTrades: 0,
                winRatePct: null,
                profitLossRatio: null,
                netPnl: "0.00",
                avgReturnPct: null,
              },
            },
            recentMatchLogs: [
              {
                id: 1,
                tradeDate: "2026-12-18",
                code: "600519",
                name: "突破测试股",
                pickStyle: "BREAKOUT",
                action: "SKIPPED_GAP_TOO_HIGH",
                openPrice: "21.10",
                limitPrice: "20.81",
                gapPct: "3.43",
                reason: "次日开盘跳空超过突破确认区间上限 2.0%，按纪律放弃追高",
                createdAt: "2026-12-18 09:26:00",
              },
            ],
          },
        });
      }
      if (url.includes("/paper/trades")) {
        return Response.json({
          code: "OK",
          data: {
            items: [
              {
                id: 101,
                tradeDate: "2026-12-18",
                code: "601899",
                name: "紫金矿业",
                side: "BUY",
                triggerReason: "BREAKOUT_BUY",
                matchMode: "INTRADAY_LIVE",
                pickStyle: "BREAKOUT",
                entryTempLevel: "GREEN",
                price: "18.50",
                shares: 1000,
                grossAmount: "18500.00",
                totalFee: "5.00",
                stopLossPrice: "17.40",
                realizedNetPnl: null,
                returnPct: null,
              },
            ],
            total: 1,
            page: 1,
            pageSize: 50,
          },
        });
      }
      return Response.json({ code: "OK", data: { items: [], total: 0, page: 1, pageSize: 50 } });
    });

    expect(root.textContent).toContain("分风格实战战绩对照");
    expect(root.textContent).toContain("66.7%");
    expect(root.textContent).toContain(
      "「强势突破」风格暂未产生已平仓交割记录，待自动撮合平仓后自动统计胜率与盈亏比",
    );
    expect(root.textContent).toContain("跳空过高放弃");
    expect(root.textContent).toContain("一键重置 10 万起点");
    expect(root.textContent).toContain("买入 · 突破买点");
    expect(root.textContent).not.toContain("SKIPPED_GAP_TOO_HIGH");
    expect(root.textContent).not.toContain("BREAKOUT_BUY");
    expect(root.textContent).not.toContain("买入 · 其他");
  });

  it("回测器提交 V3 风格与动态止损走廊参数并渲染双风格对照", async () => {
    const { fetchSpy } = await mountView(Backtest, async (url, opts) => {
      if (url.endsWith("/screener/v3/settings")) {
        return Response.json({ code: "OK", data: defaultV3Settings });
      }
      if (url.endsWith("/api/v1/settings")) {
        return Response.json({
          code: "OK",
          data: {
            boardMainEnabled: true,
            maxSinglePositionPct: "30",
            defaultStopLossPct: "7",
            trailingActivatePct: "8",
            trailingDrawdownPct: "3",
            timeStopTradingDays: 10,
          },
        });
      }
      if (url.includes("/backtests") && opts?.method === "POST") {
        return Response.json({
          code: "OK",
          data: {
            id: 88,
            mode: "FAST_DISCIPLINE",
            status: "SUCCESS",
            progressPct: 100,
            startDate: "2025-12-18",
            endDate: "2026-12-18",
            totalTrades: 6,
            equityCurve: [],
            strategyStyle: "BALANCED",
            styleStats: {
              lurk: {
                pickStyle: "LURK",
                totalTrades: 4,
                closedTrades: 4,
                winRatePct: "75.0",
                profitLossRatio: "2.30",
                netPnl: "6200.00",
                avgReturnPct: "5.10",
              },
              breakout: {
                pickStyle: "BREAKOUT",
                totalTrades: 2,
                closedTrades: 2,
                winRatePct: "50.0",
                profitLossRatio: "1.80",
                netPnl: "1800.00",
                avgReturnPct: "2.90",
              },
            },
          },
        });
      }
      if (url.endsWith("/backtests/88")) {
        return Response.json({
          code: "OK",
          data: {
            id: 88,
            mode: "FAST_DISCIPLINE",
            status: "SUCCESS",
            progressPct: 100,
            startDate: "2025-12-18",
            endDate: "2026-12-18",
            totalTrades: 6,
            equityCurve: [],
            strategyStyle: "BALANCED",
            styleStats: {
              lurk: {
                pickStyle: "LURK",
                totalTrades: 4,
                closedTrades: 4,
                winRatePct: "75.0",
                profitLossRatio: "2.30",
                netPnl: "6200.00",
                avgReturnPct: "5.10",
              },
              breakout: {
                pickStyle: "BREAKOUT",
                totalTrades: 2,
                closedTrades: 2,
                winRatePct: "50.0",
                profitLossRatio: "1.80",
                netPnl: "1800.00",
                avgReturnPct: "2.90",
              },
            },
          },
        });
      }
      return Response.json({ code: "OK", data: { items: [], total: 0, page: 1, pageSize: 50 } });
    });

    root.querySelector("form")!.dispatchEvent(new Event("submit"));
    await flush();
    const post = fetchSpy.mock.calls.find(
      ([u, o]) => String(u).endsWith("/backtests") && o?.method === "POST",
    )!;
    expect(JSON.parse(String(post[1]?.body))).toMatchObject({
      strategyStyle: "BALANCED",
      stopCorridorMinPct: "3.0",
      stopCorridorMaxPct: "8.0",
      enableRedTrial: true,
    });
    expect(root.textContent).toContain("低位潜伏 vs 强势突破分风格收益与胜率对照");
    expect(root.textContent).toContain("75.0%");
  });
});

describe("V3SettingsPanel.vue 附录 A.3 全规则校验、聚焦首个错误项与恢复默认值", () => {
  it("纯函数校验覆盖附录 A.3 全部边界规则", () => {
    expect(checkV3Settings(defaultV3Settings)).toEqual({});

    const bad = checkV3Settings({
      ...defaultV3Settings,
      quotaGreen: 3,
      quotaYellow: 4,
      quotaRed: 2,
      redPositionScalePct: 80,
      wideNetSize: 10,
      stopCorridorMinPct: "6.0",
      stopCorridorMaxPct: "5.0",
      breakoutP80WeightPct: 90,
      minRrBalanced: "0.8",
      minRrConservative: "3.5",
      minRrAggressive: "0.5",
      maxLlmCallsPerRun: 20,
      maxPerSector: 5,
      breakoutGapAbortPct: "2.35",
    });
    expect(bad.quotaYellow).toBe(
      "每日精选配额须满足红灯不高于黄灯、黄灯不高于绿灯",
    );
    expect(bad.redPositionScalePct).toBe("红灯仓位折算比例须在 20%–60% 之间");
    expect(bad.wideNetSize).toBe("宽网候选池数量须在 20–50 只之间");
    expect(bad.stopCorridorMinPct).toBe(
      "止损走廊下限须在 2%–5% 之间且低于上限",
    );
    expect(bad.maxLlmCallsPerRun).toBe("单轮大模型调用上限须在 4–15 次之间");
    expect(bad.maxPerSector).toBe("同一细分板块最多入选数须在 1–3 只之间");
    expect(bad.breakoutGapAbortPct).toBe("突破跳空放弃阈值须在 1.0%–5.0% 之间");
  });

  it("表单即时红字校验、提交自动滚动聚焦首个出错项与二次确认恢复默认", async () => {
    const scrollSpy = vi.fn();
    Element.prototype.scrollIntoView = scrollSpy;
    let resetCalled = false;

    const { fetchSpy } = await mountView(V3SettingsPanel, async (url, opts) => {
      if (url.endsWith("/screener/v3/settings/reset") && opts?.method === "POST") {
        resetCalled = true;
        return Response.json({ code: "OK", data: defaultV3Settings });
      }
      if (url.endsWith("/screener/v3/settings")) {
        return Response.json({ code: "OK", data: defaultV3Settings });
      }
      return Response.json({ code: "OK", data: null });
    });

    const llmInput = root.querySelector<HTMLInputElement>(
      'input[name="maxLlmCallsPerRun"]',
    )!;
    setInput(llmInput, "99");
    await flush();
    expect(root.textContent).toContain("单轮大模型调用上限须在 4–15 次之间");

    const focusSpy = vi.spyOn(llmInput, "focus");
    root.querySelector("form")!.dispatchEvent(new Event("submit"));
    await flush();
    expect(scrollSpy).toHaveBeenCalled();
    expect(focusSpy).toHaveBeenCalled();
    expect(
      fetchSpy.mock.calls.some(
        ([u, o]) => String(u).endsWith("/screener/v3/settings") && o?.method === "PUT",
      ),
    ).toBe(false);

    // 恢复 V3.0 推荐默认值弹窗校验
    const resetBtn = [...root.querySelectorAll("button")].find((b) =>
      b.textContent?.includes("恢复 V3.0 推荐默认值"),
    )!;
    resetBtn.click();
    await flush();
    expect(document.body.textContent).toContain(
      "确定将 V3.0 两级 AI 投委会与双风格引擎参数全部恢复为系统推荐默认值？",
    );
    const confirmBtn = [...document.body.querySelectorAll("button")].find(
      (b) => b.textContent?.trim() === "确认恢复",
    )!;
    confirmBtn.click();
    await flush();
    expect(resetCalled).toBe(true);
    expect(llmInput.value).toBe("10");
  });
});
