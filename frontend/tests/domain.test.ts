import { timestamp } from "../src/labels";
import { describe, it, expect, vi, afterEach } from "vitest";
import { parse } from "yaml";
import { readFileSync } from "node:fs";
import { api, Fault } from "../src/api";
import {
  cn,
  tone,
  signals,
  pushes,
  temperature,
  levels,
  labels,
} from "../src/labels";
import type {
  StockDetailDto,
  PortfolioPositionDto,
  SettingsDto,
} from "../src/contract";
import { routes } from "../src/contract";
import { options } from "../src/chart";
import {
  prefill,
  validate,
  lines,
  changes,
  checkSettings,
  briefs,
  validUrl,
  webhookError,
  priceValid,
  checkPrice,
  checkMoney,
} from "../src/rules";
const spec = parse(
  readFileSync(
    new URL("../../docs/architecture/openapi.yaml", import.meta.url),
    "utf8",
  ),
);
const tradeDate = "2025-12-16";
const seed = {
  code: "600001",
  latestClose: "10.00",
  suggestedShares: 4000,
  targetPrice: "11.60",
  stopLossPrice: "9.30",
};
const holding = {
  ...seed,
  stopLossPrice: "9.50",
  totalShares: 3000,
  sellableShares: 2000,
  frozenShares: 1000,
} as unknown as PortfolioPositionDto;
const buy = { ...prefill(seed, "BUY"), tradeDate };
const sell = { ...prefill(seed, "SELL", holding), tradeDate };
describe("实盘", () => {
  it("预填计划", () =>
    expect(buy).toMatchObject({
      code: seed.code,
      price: "10.00",
      shares: 4000,
      targetProfitPrice: "11.60",
      stopLossPrice: "9.30",
    }));
  it("默认风险线", () =>
    expect(
      lines("10", { defaultStopLossPct: "7", minRrRatio: "2" } as SettingsDto),
    ).toEqual({ stopLossPrice: "9.30", targetProfitPrice: "11.40" }));
  it.each([0, -100, 10, 101, 100.1])("买入 %d 拦截", (shares) =>
    expect(validate({ ...buy, shares }).shares).toBe(
      "A 股买入股数必须为 100 股的整数倍",
    ),
  );
  it.each([100, 4000])("买入 %d 通过", (shares) =>
    expect(validate({ ...buy, shares })).toEqual({}),
  );
  it("不可超卖", () =>
    expect(validate({ ...sell, shares: 2500 }, holding).shares).toContain(
      "当前可卖股数为 2000 股",
    ));
  it("可卖股数预填", () => expect(sell.shares).toBe(2000));
  it("可卖全部未冻结", () => expect(validate(sell, holding)).toEqual({}));
  it.each([
    [1050, true],
    [1000, false],
    [50, false],
    [900, true],
  ])("零股 %d", (shares, ok) =>
    expect(
      !validate(
        { ...sell, shares },
        {
          ...holding,
          sellableShares: 1050,
          totalShares: 1050,
          frozenShares: 0,
        },
      ).shares,
    ).toBe(ok),
  );
  it("加仓保持原止损", () =>
    expect(prefill(seed, "BUY", holding).stopLossPrice).toBe("9.50"));
  it("显式确认下调", () => {
    expect(validate(buy, holding).stopLossPrice).toBeTruthy();
    expect(validate({ ...buy, allowLowerStopLoss: true }, holding)).toEqual({});
  });
  it("日期价格目标与备注", () =>
    expect(
      Object.keys(
        validate({
          ...buy,
          price: "10.00001",
          targetProfitPrice: "9.00001",
          note: "长".repeat(101),
          tradeDate: "2099-01-01",
        }),
      ),
    ).toEqual(
      expect.arrayContaining([
        "price",
        "targetProfitPrice",
        "note",
        "tradeDate",
      ]),
    ));
  it("4位小数价格校验与精准报错文案", () => {
    expect(priceValid("5.5905")).toBe(true);
    expect(priceValid("10")).toBe(true);
    expect(priceValid("10.5")).toBe(true);
    expect(priceValid("10.55")).toBe(true);
    expect(priceValid("10.555")).toBe(true);
    expect(priceValid("5.59051")).toBe(false);
    expect(priceValid("0")).toBe(false);
    expect(priceValid("-1")).toBe(false);
    expect(priceValid("")).toBe(false);

    expect(checkPrice("5.5905")).toBeUndefined();
    expect(checkPrice("5.59051")).toBe("价格最多支持 4 位小数");
    expect(checkPrice("0.00001")).toBe("价格最多支持 4 位小数");
    for (const bad of ["", "0", "0.00000", "-1", "-5.59051", "abc"]) {
      expect(checkPrice(bad)).toBe("请填写大于 0 的成交价格");
    }
    expect(checkPrice("0", "铁律止损价")).toBe("请填写大于 0 的铁律止损价");

    expect(
      validate({
        ...buy,
        price: "5.5905",
        stopLossPrice: "5.1992",
        targetProfitPrice: "6.3732",
        totalFeeOverride: "0.00",
      }),
    ).toEqual({});
    expect(validate({ ...buy, price: "5.59051" }).price).toBe(
      "价格最多支持 4 位小数",
    );
    for (const bad of ["0", "-1", ""]) {
      expect(validate({ ...buy, price: bad }).price).toBe(
        "请填写大于 0 的成交价格",
      );
    }
    expect(
      validate({
        ...buy,
        price: "5.5905",
        stopLossPrice: "5.20051",
        targetProfitPrice: "6.3732",
      }).stopLossPrice,
    ).toBe("价格最多支持 4 位小数");
    expect(
      validate({
        ...buy,
        price: "5.5905",
        stopLossPrice: "5.1992",
        targetProfitPrice: "6.20051",
      }).targetProfitPrice,
    ).toBe("价格最多支持 4 位小数");
    expect(
      validate({
        ...buy,
        price: "5.5905",
        stopLossPrice: "5.5905",
        targetProfitPrice: "5.5905",
      }),
    ).toMatchObject({
      stopLossPrice: "铁律止损价必须低于本次买入成交价",
      targetProfitPrice: "第一目标止盈价必须高于本次买入成交价",
    });
    expect(
      validate({ ...buy, totalFeeOverride: "1.234" }).totalFeeOverride,
    ).toBe("金额最多支持 2 位小数");
    expect(
      validate({ ...buy, totalFeeOverride: "0.000" }).totalFeeOverride,
    ).toBe("金额最多支持 2 位小数");
    expect(validate({ ...buy, totalFeeOverride: "-1" }).totalFeeOverride).toBe(
      "请填写非负税费",
    );
  });
  it("4位小数及低价股默认风险线", () => {
    const cfg = { defaultStopLossPct: "7", minRrRatio: "2" } as SettingsDto;
    for (const p of ["5.5905", "0.5005", "0.0002"]) {
      const out = lines(p, cfg);
      expect(priceValid(out.stopLossPrice)).toBe(true);
      expect(priceValid(out.targetProfitPrice)).toBe(true);
      expect(Number(out.stopLossPrice)).toBeLessThan(Number(p));
      expect(Number(out.targetProfitPrice)).toBeGreaterThan(Number(p));
    }
    expect(lines("5.5905", cfg)).toEqual({
      stopLossPrice: "5.1992",
      targetProfitPrice: "6.3732",
    });
  });
});
describe("配置", () => {
  it("至少一个板块", () =>
    expect(checkSettings({}).boardMainEnabled).toBe(
      "请至少保留开启一个 A 股板块",
    ));
  it("本金金额精度校验", () => {
    expect(
      checkMoney("100000.123", {
        allowZero: false,
        invalidMessage: "请填写大于 0 的实盘总本金",
      }),
    ).toBe("金额最多支持 2 位小数");
    expect(
      checkSettings({ totalCapital: "100000.123", boardMainEnabled: true })
        .totalCapital,
    ).toBe("金额最多支持 2 位小数");
    expect(
      checkSettings({ totalCapital: "0.000", boardMainEnabled: true })
        .totalCapital,
    ).toBe("请填写大于 0 的实盘总本金");
    expect(
      checkSettings({ totalCapital: "100000.12", boardMainEnabled: true })
        .totalCapital,
    ).toBeUndefined();
  });
  it.each([
    "ftp://host",
    "http:host",
    "https://",
    "http://a b",
    "https://user:pass@host",
  ])("非法 %s", (s) => expect(validUrl(s)).toBe(false));
  it("内网地址", () => expect(validUrl("http://192.168.1.1:8686")).toBe(true));
  it.each(briefs)("%s 启用校验", (k) => {
    for (const v of ["", "http://host"])
      expect(
        checkSettings({ [k]: true, dingtalkWebhookUrl: v }).dingtalkWebhookUrl,
      ).toBe(webhookError);
  });
  it("关闭简报同一请求且密钥留空", () =>
    expect(changes({ dingtalkWebhookUrl: "", llmApiKeyPlain: "" }, {})).toEqual(
      {
        dingtalkWebhookUrl: "",
        briefPremarketEnabled: false,
        briefCloseEnabled: false,
        briefPlanEnabled: false,
      },
    ));
});
it("全部契约映射", () => {
  const check = (v: unknown) => {
    if (!v || typeof v !== "object") return;
    if ("enum" in v && Array.isArray(v.enum))
      for (const k of v.enum)
        if (typeof k === "string") {
          expect(Object.hasOwn(labels, k), k).toBe(true);
          expect(cn(k)).toMatch(/[\u4e00-\u9fa5]/);
        }
    Object.values(v).forEach(check);
  };
  check(spec);
  expect(Object.keys(routes)).toHaveLength(45);
  expect(signals.TRAILING_STOP).toBe("移动止盈");
  expect(pushes.FAILED).toBe("推送失败");
  expect(temperature.RED).toBe("红灯·防守期");
  expect(levels.RED).toContain("止损");
});
it("红涨绿跌中性灰", () =>
  expect([tone("1.23"), tone("-1.23"), tone(0), tone(null)]).toEqual([
    "up",
    "down",
    "muted",
    "muted",
  ]));
const detail = {
  bars: [
    { date: "2025-02-01", open: 9, high: 11, low: 8, close: 10, volume: 150 },
  ],
  kronosPoints: Array.from({ length: 8 }, (_, i) => ({
    date: String(i),
    lowerBand: 9,
    upperBand: 12,
    medianClose: 11,
  })),
  buyLow: "9.7",
  buyHigh: "10.1",
  stopLossPrice: "9",
  targetPrice: "12",
} as StockDetailDto;
it.each([false, true])("预测通道、均线与红阳绿阴 %s", (dark) => {
  const { series, xAxis, tooltip } = options(detail, dark);
  if (!("itemStyle" in series[0]) || !("areaStyle" in series[6]))
    throw Error("图表类型错误");
  expect(series[0].itemStyle?.color).toBe(dark ? "#ff727c" : "#d52a40");
  expect(series[0].itemStyle?.color0).toBe(dark ? "#34d3a0" : "#008458");
  expect(series[0].markArea?.data[0][0].yAxis).toBe(9.7);
  expect(series[0].markLine?.data.map((x) => x.lineStyle.type)).toEqual([
    "dashed",
    "dashed",
  ]);
  expect(series.slice(1, 5).map((x) => x.name)).toEqual(
    [5, 10, 20, 60].map((x) => x + " 日均线"),
  );
  expect(series[7].data.slice(0, 2)).toEqual([10, 11]);
  expect((series[7].lineStyle as { type: string }).type).toBe("dashed");
  expect(series[5].data[1] + series[6].data[1]).toBe(12);
  expect(series[6].areaStyle?.opacity).toBe(0.2);
  expect(xAxis[0].data).toHaveLength(9);
  expect(tooltip.formatter([{ dataIndex: 1 }])).toContain(
    "乐观上轨 12.00\n预测中位 11.00\n风险下轨 9.00",
  );
  expect(series[8].type).toBe("bar");
});
afterEach(() => vi.unstubAllGlobals());
it("税费预览采用接口口径", async () => {
  const body = { price: "11.00", side: "SELL", shares: 1000 } as const;
  const fetch = vi.fn(async () =>
    Response.json({ code: "OK", data: { totalFee: "10.61" } }),
  );
  vi.stubGlobal("fetch", fetch);
  expect((await api("previewTradeFee", { body })).totalFee).toBe("10.61");
  expect(fetch).toHaveBeenCalledWith(
    "/api/v1/portfolio/fee-preview",
    expect.objectContaining({ method: "POST", body: JSON.stringify(body) }),
  );
});
it("业务错误即使 HTTP 成功也拒绝", async () => {
  vi.stubGlobal("fetch", async () =>
    Response.json({
      code: "T1_INSUFFICIENT",
      data: { fieldErrors: [{ field: "shares", message: "可卖不足" }] },
    }),
  );
  await expect(
    api("createPortfolioTrade", { body: sell }),
  ).rejects.toMatchObject({
    code: "T1_INSUFFICIENT",
    fields: { shares: "可卖不足" },
  });
});
it("筛选列表发送多选与分页，导出不携带分页", async () => {
  const fn = vi.fn(async (url: string) =>
    url.includes("/export")
      ? new Response("file", {
          headers: {
            "content-type":
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          },
        })
      : Response.json({ code: "OK", data: { items: [] } }),
  );
  vi.stubGlobal("fetch", fn);
  const filters = { sources: "SYSTEM,WATCHLIST", minRrOnly: true };
  await api("listScreenerCandidates", { ...filters, page: 2, pageSize: 200 });
  expect(fn.mock.calls[0][0]).toBe(
    "/api/v1/screener/candidates?sources=SYSTEM%2CWATCHLIST&minRrOnly=true&page=2&pageSize=200",
  );
  await api("exportScreenerCandidates", filters);
  expect(fn.mock.calls[1][0]).toBe(
    "/api/v1/screener/candidates/export?sources=SYSTEM%2CWATCHLIST&minRrOnly=true",
  );
});
it("配置异常不回显服务消息和字段中的敏感内容", async () => {
  vi.stubGlobal("fetch", async () =>
    Response.json(
      {
        code: "VALIDATION_ERROR",
        message: "不可回显",
        data: {
          fieldErrors: [{ field: "llmApiKeyPlain", message: "不可回显" }],
        },
      },
      { status: 400 },
    ),
  );
  await expect(api("updateSettings", { body: {} })).rejects.toMatchObject({
    message: "请核对输入内容",
    fields: { llmApiKeyPlain: "请核对此项设置" },
  });
});

it("警报时间转上海跨日且保留本地无时区时间", () => {
  expect(timestamp("2026-12-15T18:09:01.567Z")).toBe("2026-12-16 02:09:01");
  expect(timestamp("2026-12-16 02:09:01")).toBe("2026-12-16 02:09:01");
});
