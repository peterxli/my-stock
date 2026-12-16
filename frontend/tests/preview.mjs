import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { parse } from "yaml";
const schemas = parse(
  readFileSync(
    new URL("../../docs/architecture/openapi.yaml", import.meta.url),
    "utf8",
  ),
).components.schemas;
function sample(s) {
  if (typeof s === "string") s = schemas[s];
  if (s.$ref) return sample(s.$ref.split("/").pop());
  if (s.anyOf) return sample(s.anyOf[0]);
  if (s.enum) return s.enum[0];
  if (s.properties)
    return Object.fromEntries(
      s.required.map((k) => [k, sample(s.properties[k])]),
    );
  return { string: "", boolean: false, integer: 1, number: 1, array: [] }[
    s.type
  ];
}
const tradeDate = "2026-12-16",
  time = tradeDate + " 10:32:15";
const sentinel = {
  ...sample("SentinelStatusDto"),
  statusText: "盘中巡检中",
  lastPollAt: time,
  portfolioCount: 2,
  watchlistCount: 3,
};
const temperature = {
  ...sample("TemperatureDto"),
  tradeDate,
  snapshotPhase: "INTRADAY",
  plainSummary: "两大指数站上 20 日线，上涨家数占比 64%，可正常分仓。",
  levelLabel: "进攻期",
  suggestedPosMin: 70,
  suggestedPosMax: 100,
  shChangePct: "0.72",
  hs300ChangePct: "0.48",
  limitDownCount: 8,
};
const position = {
  ...sample("PortfolioPositionDto"),
  name: "远川材料",
  code: "600001",
  thscode: "600001.SH",
  totalShares: 3000,
  sellableShares: 2000,
  frozenShares: 1000,
  avgCostInclFee: "10.00",
  latestPrice: "9.61",
  dayChangePct: "-1.84",
  unrealizedPnl: "-1170.00",
  unrealizedPnlPct: "-3.90",
  stopLossPrice: "9.50",
  targetProfitPrice: "11.60",
  holdingTradingDays: 6,
  nearStopLossWarning: true,
};
const positions = [
  position,
  {
    ...position,
    name: "晴海电气",
    code: "000002",
    thscode: "000002.SZ",
    latestPrice: "11.26",
    dayChangePct: "2.25",
    unrealizedPnl: "3780.00",
    unrealizedPnlPct: "12.60",
    trailingEnabled: true,
    trailingActivated: true,
    trailingStopPrice: "11.155",
    nearStopLossWarning: false,
  },
];
const topCandidates = ["星野科技", "云洲制造", "东方智联"].map((name, i) => ({
  ...sample("CandidateDto"),
  id: i + 1,
  code: "60001" + i,
  thscode: "60001" + i + ".SH",
  tradeDate,
  name,
  sectorName: ["人工智能", "工业自动化", "通信设备"][i],
  source: i ? "SYSTEM" : "WATCHLIST",
  boardAllowed: true,
  latestClose: "10.01",
  buyMid: "10.00",
  buyLow: "9.89",
  buyHigh: "10.11",
  stopLossPrice: "9.30",
  targetPrice: "11.60",
  stopLossPct: "7.00",
  targetGainPct: "16.00",
  rrRatio: "2.29",
  suggestedShares: 4000,
  suggestedAmount: "40000.00",
  plainWhyFocus: "主线资金回流，缩量回踩均线企稳。",
  plainRiskTips: "关注财报披露带来的短期波动。",
  plainTomorrowPlan: "等待回落至低吸区间，不追高。",
  summarySource: i ? "LLM" : "RULE_TEMPLATE",
}));
const day = (i) =>
  new Date(Date.UTC(2026, 11, 16 + i)).toISOString().slice(0, 10);
const bars = Array.from({ length: 120 }, (_, i) => {
  const close = +(9 + i * 0.008 + Math.sin(i / 5) * 0.35).toFixed(2),
    open = close + Math.sin(i) * 0.18;
  return {
    date: day(i - 119),
    open,
    close,
    high: close + 0.22,
    low: close - 0.23,
    turnover: 1000,
    volume: 120 + 90 * Math.cos(i),
  };
});
const kronosPoints = Array.from({ length: 10 }, (_, i) => ({
  date: day(i + 1),
  medianClose: 10 + i * 0.15,
  upperBand: 10.2 + i * 0.2,
  lowerBand: 9.8 + i * 0.08,
}));
const page = (items) => ({ items, total: items.length, page: 1, pageSize: 50 });
const rules = [
  "板块权限",
  "上市时间",
  "退市风险",
  "财务状况",
  "公告风险",
  "流动性",
].map((label) => ({ label, ruleKey: label, passed: true, detail: "符合条件" }));
const settings = {
  ...sample("SettingsDto"),
  boardMainEnabled: true,
  totalCapital: "200000.00",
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
const navCurve = bars.map(({ date }, i) => ({
  date,
  paperReturnPct: i * 0.08 + Math.sin(i / 4),
  realReturnPct: i * 0.05 + Math.sin(i / 6),
  hs300ReturnPct: i * 0.02 + Math.sin(i / 8),
}));
const run = {
  ...sample("BacktestRunDto"),
  id: 7,
  mode: "FAST_DISCIPLINE",
  startDate: day(-365),
  endDate: day(0),
  status: "SUCCESS",
  progressPct: 100,
  totalTrades: 1,
  totalReturnPct: "8.52",
  annualReturnPct: "8.52",
  maxDrawdownPct: "-2.00",
  winRatePct: "100",
  equityCurve: navCurve.map((p) => ({
    date: p.date,
    strategyNav: 1 + p.paperReturnPct / 100,
    hs300Nav: 1 + p.hs300ReturnPct / 100,
    drawdownPct: -1 + Math.cos(p.paperReturnPct * 2),
  })),
};
const stock = {
  name: "测试股份",
  code: "600001",
  shares: 400,
  buyDate: day(-9),
};
const payloads = {
  dashboard: {
    temperature: process.env.RED_FIXTURE
      ? {
          ...temperature,
          level: "RED",
          levelLabel: "防守期",
          plainSummary: "防守期",
        }
      : temperature,
    sentinel,
    positions,
    topCandidates,
    nearMissCount: 0,
    candidateEmptyReason: process.env.RED_FIXTURE ? "MARKET_RED" : null,
  },
  "screener/runs/latest": {
    ...sample("FunnelRunDto"),
    tradeDate,
    status: "SUCCESS",
    activeBoards: ["MAIN"],
    n0Universe: 5368,
    n1AfterL1: 2112,
    n2AfterL2: 19,
    n3AfterKronos: 7,
    n4FinalTop: 3,
  },
  "screener/candidates": {
    ...page(topCandidates),
    availableSectors: topCandidates.map((x) => x.sectorName),
  },
  "sentinel/status": sentinel,
  watchlist: page([
    { ...sample("WatchlistItemDto"), code: "600010", name: "星野科技" },
  ]),
  alerts: page([
    {
      ...sample("AlertItemDto"),
      tradeDate,
      triggeredAt: time,
      code: position.code,
      name: position.name,
      plainAdvice: "请关注持仓风险",
      signalType: "STOP_LOSS",
      markdownPayload: "# 止损提醒",
    },
  ]),
  "portfolio/overview": {
    ...sample("PortfolioOverviewDto"),
    totalCapital: "200000.00",
    totalMarketValue: "62610.00",
    availableCash: "140000.00",
    totalUnrealizedPnl: "2610.00",
    totalUnrealizedPnlPct: "4.35",
    totalRealizedNetPnl: "984.29",
    positionRatioPct: "31.31",
    suggestedPosMaxPct: 100,
    positions,
  },
  "portfolio/trades": page([
    {
      ...sample("PortfolioTradeDto"),
      code: position.code,
      name: position.name,
      tradeDate,
      shares: 1000,
      price: "10.00",
      grossAmount: "10000.00",
      totalFee: "5.10",
    },
  ]),
  "portfolio/fee-preview": {
    commission: "5.00",
    transferFee: "0.10",
    stampDuty: "0.00",
    totalFee: "5.10",
    grossAmount: "10000.00",
  },
  settings,
  "system/jobs": {
    health: { ...sample("HealthDto"), residentMemoryMb: 126 },
    jobs: [
      {
        id: 1,
        jobName: "job_daily_backup",
        status: "WARN",
        durationMs: 128,
        summary: "本地备份完成",
        localPath: "data/backups/20261216/",
        nasStatus: "FAILED",
        createdAt: day(0),
      },
    ],
  },
  backtests: page([run]),
  "backtests/7": run,
  "backtests/7/trades": page([
    {
      ...stock,
      id: 1,
      buyPrice: "10",
      sellPrice: "11",
      sellDate: day(-2),
      sellReason: "TARGET_PROFIT",
      totalFee: "12",
      netPnl: "388",
      returnPct: "9.70",
    },
  ]),
  "paper/trades": page([
    {
      ...stock,
      id: 1,
      side: "BUY",
      matchMode: "EOD_BACKFILL",
      triggerReason: "LOW_BUY",
      tradeDate: stock.buyDate,
      price: "10",
      grossAmount: "4000",
      totalFee: "5.04",
    },
  ]),
  "paper/overview": {
    ...sample("PaperOverviewDto"),
    navCurve,
    positions: [
      {
        ...stock,
        totalShares: 400,
        avgCostInclFee: "10.013",
        latestPrice: "9.00",
        unrealizedPnlPct: "-10.11",
        stopLossPrice: "9.3",
        targetProfitPrice: "11.4",
        pendingLimitDownSell: true,
        trailingActivated: false,
      },
    ],
    totalClosedTrades: 0,
    totalAssets: "100000",
    totalReturnPct: "0.00",
  },
};
createServer((req, res) => {
  const url = new URL(req.url, "http://localhost"),
    path = url.pathname.slice(8);
  if (url.pathname.startsWith("/api/v1/")) {
    let data = payloads[path];
    if (/^stocks\/\d{6}\/detail$/.test(path))
      data = {
        ...sample("StockDetailDto"),
        ...topCandidates[0],
        latestPrice: "10.01",
        dayChangePct: "0.84",
        bars: bars.slice(-Number(url.searchParams.get("bars"))),
        kronosPoints,
        newsList: ["POSITIVE", "NEGATIVE", "NEUTRAL"].map((sentiment) => ({
          sentiment,
          title: "测试公告",
          publishedAt: day(0),
          plainInterpretation: "公告解读测试。",
        })),
        l1Checks: rules,
        valuationSummary: "估值处于近三年中位水平。",
      };
    if (data === undefined) res.statusCode = 404;
    res.setHeader("Content-Type", "application/json");
    res.end(
      JSON.stringify({
        code: data === undefined ? "NOT_FOUND" : "OK",
        message: "",
        requestId: "test",
        data,
      }),
    );
    return;
  }
  const file = /^\/assets\/[\w.-]+\.(js|css)$/.test(url.pathname)
    ? url.pathname
    : "/index.html";
  res.setHeader(
    "content-type",
    file.endsWith("js")
      ? "application/javascript"
      : file.endsWith("css")
        ? "text/css"
        : "text/html",
  );
  try {
    res.end(readFileSync("dist" + file));
  } catch {
    res.writeHead(404);
    res.end();
  }
}).listen(46173, "127.0.0.1");
