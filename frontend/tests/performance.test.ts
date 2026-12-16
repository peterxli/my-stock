import { it, expect, vi, afterEach } from "vitest";
import { performanceOptions, periodError, monthsAgo } from "../src/performance";
import type { BacktestRunDto, PaperOverviewDto } from "../src/contract";
import { api, excelName, download } from "../src/api";
import { cn } from "../src/labels";
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
it("三收益线与空基准提示", () => {
  const option = performanceOptions(
    {
      navCurve: [
        {
          date: "2026-01-01",
          paperReturnPct: 2,
          realReturnPct: -1,
          hs300ReturnPct: null,
        },
      ],
    } as PaperOverviewDto,
    false,
  );
  expect(option.series.map((s) => s.name)).toEqual([
    "模拟仓",
    "实盘",
    "沪深300",
  ]);
  expect(option.tooltip.formatter([{ dataIndex: 0 }])).toBe(
    "2026-01-01\n模拟仓  2.00%\n实盘  -1.00%\n沪深300  —",
  );
});
it("双图坐标轴联动，回撤面积", () => {
  const option = performanceOptions(
    {
      equityCurve: [
        { date: "2026-01-01", strategyNav: 1, hs300Nav: 1, drawdownPct: 0 },
      ],
    } as BacktestRunDto,
    true,
  );
  expect(option.grid).toHaveLength(2);
  expect(option.axisPointer.link[0].xAxisIndex).toBe("all");
  expect(option.series[2]).toMatchObject({
    xAxisIndex: 1,
    yAxisIndex: 1,
    areaStyle: { opacity: 0.22 },
  });
});
it("AI含首尾95天，快速模式不受限", () => {
  const range = {
    startDate: "2026-01-01",
    endDate: "2026-04-05",
    mode: "FULL_KRONOS_AI" as const,
  };
  expect(periodError(range)).toBe("");
  expect(periodError({ ...range, endDate: "2026-04-06" })).toContain("95");
  expect(
    periodError({ ...range, endDate: "2026-12-31", mode: "FAST_DISCIPLINE" }),
  ).toBe("");
  expect(monthsAgo("2024-03-31", 1)).toBe("2024-02-29");
});
it("撮合、触发、公告与备份枚举", () => {
  expect(
    "INTRADAY_LIVE EOD_BACKFILL LIMIT_DOWN_NEXT_OPEN LOW_BUY STOP_LOSS TARGET_PROFIT TRAILING_STOP TIME_STOP POSITIVE NEUTRAL NEGATIVE FAILED UNCONFIGURED"
      .split(" ")
      .map(cn),
  ).toEqual(
    "盘中实时 盘后补录 跌停顺延 低吸买点 铁律止损 目标止盈 移动止盈 时间止损 利好 中性 利空 失败 未配置".split(
      " ",
    ),
  );
});
it("文件名优先 UTF8 且容错", () => {
  expect(
    excelName("attachment; filename=x.xlsx; filename*=UTF-8''%E6%B5%8B.xlsx"),
  ).toBe("测.xlsx");
  expect(
    excelName("attachment; filename*=UTF-8''%xx; filename=\"x.xlsx\""),
  ).toBe("x.xlsx");
});
const bytes = new Uint8Array([80, 75, 3, 4, 0, 255, 128, 13, 10]);
const dates = { startDate: "2026-01-01", endDate: "2026-02-01" };
it.each([
  [
    "screener/candidates",
    () =>
      api("exportScreenerCandidates", {
        keyword: "A",
        sectors: "X,Y",
        sources: "SYSTEM",
        patterns: "PULLBACK",
        minRrOnly: true,
        tradeDate: dates.startDate,
      }),
    "keyword=A&sectors=X%2CY&sources=SYSTEM&patterns=PULLBACK&minRrOnly=true&tradeDate=2026-01-01",
  ],
  [
    "alerts",
    () =>
      api("exportAlerts", {
        ...dates,
        keyword: "A",
        levels: "RED",
        signalTypes: "STOP_LOSS",
        pushStatuses: "FAILED",
      }),
    "startDate=2026-01-01&endDate=2026-02-01&keyword=A&levels=RED&signalTypes=STOP_LOSS&pushStatuses=FAILED",
  ],
  [
    "portfolio/trades",
    () =>
      api("exportPortfolioTrades", {
        ...dates,
        code: "000001",
        pnlFilter: "LOSS",
      }),
    "startDate=2026-01-01&endDate=2026-02-01&code=000001&pnlFilter=LOSS",
  ],
  [
    "backtests/12/trades",
    () => api("exportBacktestTrades", { runId: 12, pnlFilter: "PROFIT" }),
    "pnlFilter=PROFIT",
  ],
] as const)("导出 %s 全量参数与字节", async (path, request, query) => {
  const fetch = vi.fn(
    async (url: string) =>
      new Response(bytes, {
        headers: { "Content-Disposition": 'attachment; filename="test.xlsx"' },
      }),
  );
  vi.stubGlobal("fetch", fetch);
  const blob = await request();
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/" + path + "/export?" + query);
  expect(new Uint8Array(await blob.arrayBuffer())).toEqual(bytes);
  const click = vi.fn();
  vi.stubGlobal("document", { createElement: () => ({ click }) });
  expect(await download(blob, "文件")).toBe("已导出：test.xlsx");
  expect(click).toHaveBeenCalledOnce();
});
it.each([
  "application/json",
  "application/octet-stream",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
])("拒绝错误 JSON %s", async (type) => {
  vi.stubGlobal(
    "fetch",
    async () =>
      new Response('{"code":"OK","data":{}}', {
        headers: { "content-type": type },
      }),
  );
  await expect(api("exportAlerts")).rejects.toThrow("导出失败");
});
it("拒绝 HTML 或无效二进制", async () => {
  await expect(download(new Blob(["bad"]), "文件")).rejects.toThrow("格式错误");
});
