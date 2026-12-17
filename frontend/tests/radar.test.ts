// @vitest-environment jsdom
import { createApp, defineComponent, h, type Component, type App } from "vue";
import { createPinia } from "pinia";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import {
  routeLocationKey,
  type RouteLocationNormalizedLoaded,
} from "vue-router";
import {
  LIGHT_PALETTE,
  DARK_PALETTE,
  naiveThemeOverrides,
  echartsThemeColors,
} from "../src/theme";
import { radarApi } from "../src/api";
import { cn, queues, signals, queueLabel } from "../src/labels";
import {
  checkSandboxInput,
  checkRadarSettings,
  checkRssSource,
  validSecUserAgent,
} from "../src/rules";
import Home from "../src/Home.vue";
import Alerts from "../src/Alerts.vue";
import RadarMacroCommodities from "../src/radar/RadarMacroCommodities.vue";
import RadarConductionCard from "../src/radar/RadarConductionCard.vue";
import RadarSandbox from "../src/radar/RadarSandbox.vue";
import RadarStockCheckup from "../src/radar/RadarStockCheckup.vue";
import RadarSettingsPanel from "../src/radar/RadarSettingsPanel.vue";

let app: App;
const root = document.body.appendChild(document.createElement("div"));
const flush = () => new Promise((r) => setTimeout(r, 25));

function setInput(el: HTMLInputElement | HTMLTextAreaElement, value: string) {
  el.value = value;
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

async function renderView(
  view: Component,
  data: Record<string, unknown>,
  props: Record<string, unknown> = {},
) {
  const fn = vi.fn(async (url: string, opts?: RequestInit) => {
    const clean = url.replace("/api/v1/", "").split("?")[0];
    const handler = data[clean];
    const resolved =
      typeof handler === "function"
        ? (handler as (u: string, o?: RequestInit) => unknown)(url, opts)
        : handler;
    return Response.json({ code: "OK", data: resolved ?? null });
  });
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
    value: vi.fn().mockImplementation((q: string) => ({
      matches: false,
      media: q,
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
  document.body
    .querySelectorAll(".n-modal-container, .v-binder-follower-container")
    .forEach((n) => n.remove());
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("V2.0 主题系统与静态源码硬门禁", () => {
  it("A 股红涨绿跌与浅深 OLED 表面色阶 Token 精准对齐", () => {
    expect(LIGHT_PALETTE.bg).toBe("#F3F6FA");
    expect(LIGHT_PALETTE.card).toBe("#FFFFFF");
    expect(LIGHT_PALETTE.inner).toBe("#F8FAFC");
    expect(LIGHT_PALETTE.up).toBe("#DC2626");
    expect(LIGHT_PALETTE.down).toBe("#059669");
    expect(LIGHT_PALETTE.primary).toBe("#0F766E");

    expect(DARK_PALETTE.bg).toBe("#090E1A");
    expect(DARK_PALETTE.card).toBe("#111827");
    expect(DARK_PALETTE.inner).toBe("#1E293B");
    expect(DARK_PALETTE.up).toBe("#F87171");
    expect(DARK_PALETTE.down).toBe("#34D399");
    expect(DARK_PALETTE.primary).toBe("#14B8A6");

    expect(naiveThemeOverrides(false).common?.primaryColor).toBe("#0F766E");
    expect(naiveThemeOverrides(true).common?.primaryColor).toBe("#14B8A6");
    expect(echartsThemeColors(false).up).toBe("#DC2626");
    expect(echartsThemeColors(true).down).toBe("#34D399");
  });

  it("源码门禁：src 下 0 裸原生表单/表格标签且 0 Emoji 字符", () => {
    const srcRoot = resolve(process.cwd(), "src");
    const walk = (dir: string): string[] =>
      readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
        const full = join(dir, entry.name);
        return entry.isDirectory() ? walk(full) : [full];
      });
    const bareTagRe = /<(input|select|button|textarea|table|dialog|progress)\b/i;
    const emojiRe = /\p{Extended_Pictographic}/u;

    for (const file of walk(srcRoot)) {
      const text = readFileSync(file, "utf8");
      expect(emojiRe.test(text), `发现 Emoji 于 ${file}`).toBe(false);
      if (file.endsWith(".vue")) {
        const template = text.match(/<template>[\s\S]*<\/template>/)?.[0] ?? "";
        expect(bareTagRe.test(template), `发现裸 HTML 控件于 ${file}`).toBe(
          false,
        );
      }
    }
  });
});

describe("V2.0 雷达客户端与 A.3 精准中文表单校验", () => {
  it("3 项雷达 Excel 导出接口携带筛选参数并返回二进制 Blob", async () => {
    const zip = new Uint8Array([80, 75, 3, 4, 1, 2]);
    const fetchMock = vi.fn(
      async (_url: string) =>
        new Response(zip, {
          headers: {
            "content-type":
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "Content-Disposition": 'attachment; filename="radar.xlsx"',
          },
        }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await radarApi.exportCommodities({
      keyword: "铝",
      resonanceLevels: "STRONG_RESONANCE",
      holdingOnly: true,
    });
    await radarApi.exportEvents({ tiers: "S", sectorName: "工业金属" });
    await radarApi.exportSandboxHistory({ keyword: "算力" });

    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/v1/radar/commodities/export?keyword=%E9%93%9D&resonanceLevels=STRONG_RESONANCE&holdingOnly=true",
    );
    expect(fetchMock.mock.calls[1][0]).toBe(
      "/api/v1/radar/events/export?tiers=S&sectorName=%E5%B7%A5%E4%B8%9A%E9%87%91%E5%B1%9E",
    );
    expect(fetchMock.mock.calls[2][0]).toBe(
      "/api/v1/radar/sandbox/history/export?keyword=%E7%AE%97%E5%8A%9B",
    );
  });

  it("A.3 沙盘输入、SEC UA、RSS 与 6 维度阈值精准中文校验", () => {
    expect(checkSandboxInput("太短")).toBe("请输入至少 10 字的新闻内容或推演想法");
    expect(checkSandboxInput("算".repeat(3001))).toBe(
      "单次输入最多支持 3000 字，请精简后重试",
    );
    expect(checkSandboxInput("氧化铝涨价且国内期货仓单去库影响哪些板块")).toBeUndefined();

    expect(validSecUserAgent("GuanLanRadar/2.0 (owner@example.com)")).toBe(true);
    expect(validSecUserAgent("owner@example.com")).toBe(false);
    expect(validSecUserAgent("GuanLanRadar/2.0")).toBe(false);

    const radarErrs = checkRadarSettings({
      secEnabled: true,
      secUserAgent: "no-email",
      sTierDailyLimit: 12,
      intradayIntervalMin: 2,
      crowdingOverheatPct: 65,
      unlockRatioThresholdPct: "25.5",
      highPos10dPct: 35,
      highPos20dPct: 30,
      earningsBlindboxDays: 0,
      commodity1dPctThreshold: "2.5",
      commodity5dPctThreshold: "5.0",
      receipt5dDropThreshold: "-5.0",
      premarketBatchTime: "08:45",
      postmarketBatchTime: "15:45",
    });
    expect(radarErrs.secUserAgent).toBe(
      "开启 SEC EDGAR 必须填写包含联系邮箱的合规 User-Agent",
    );
    expect(radarErrs.sTierDailyLimit).toBe("S 级每日推送上限须在 1–10 条之间");
    expect(radarErrs.crowdingOverheatPct).toBe("过热分位阈值须设在 70%–95% 之间");
    expect(radarErrs.unlockRatioThresholdPct).toBe(
      "解禁比例阈值须在 1.0%–20.0% 之间",
    );
    expect(radarErrs.highPos10dPct).toBe(
      "10 日高位阈值须在 10%–40% 之间且小于 20 日阈值",
    );

    expect(
      checkRssSource({ name: "CNBC", url: "ftp://bad" }, []),
    ).toMatchObject({ url: "请输入合法的 RSS 地址" });
    expect(
      checkRssSource(
        { name: "CNBC", url: "https://example.com/rss" },
        ["https://example.com/rss"],
      ),
    ).toMatchObject({ url: "该 RSS 源已存在" });
  });
});

describe("V2.0 产业风口雷达三子页签与传导卡交互", () => {
  it("子页签 1：展示 CNH 人民币升值中文方向、美股 9 标杆高亮并点击跳转板块", async () => {
    const jumped: string[] = [];
    await renderView(
      RadarMacroCommodities,
      {
        "radar/commodities": {
          items: [
            {
              id: 1,
              tradeDate: "2026-12-16",
              symbol: "AL0",
              name: "沪铝主连",
              marketSource: "THS_FUTURES",
              marketSourceLabel: "国内期货主连",
              latestPrice: "21250",
              change1dPct: "2.80",
              change5dPct: "6.10",
              is60dHigh: true,
              receipt5dChangePct: "-7.00",
              basisValue: "120",
              basisStatus: "PREMIUM",
              basisLabel: "现货升水",
              resonanceLevel: "STRONG_RESONANCE",
              resonanceLabel: "强共振",
              benefitSectors: ["工业金属·铝"],
              pressureSectors: ["铝加工"],
              holdingRelated: true,
              dataDelayed: false,
              updatedAt: "2026-12-16 15:00:00",
            },
          ],
          total: 1,
          page: 1,
          pageSize: 50,
        },
      },
      {
        macro: {
          tradeDate: "2026-12-16",
          capturedAt: "2026-12-16 08:45:00",
          regime: "TAILWIND",
          regimeLabel: "外围顺风",
          totalScore: 4,
          cnhRate: "7.19",
          cnhChangePct: "-0.83",
          cnhDirection: "APPRECIATION",
          cnhDirectionLabel: "人民币升值利好",
          tnxYield: "4.12",
          tnxChangeBp: "-6",
          hxcChangePct: "2.40",
          hstechChangePct: "2.10",
          soxChangePct: "1.90",
          usMarketClosed: false,
          plainSummary: "离岸人民币升值且半导体走强，早盘情绪偏顺风",
          usTechBenchmarks: [
            {
              symbol: "NVDA",
              name: "英伟达",
              latestPrice: "142.50",
              changePct: "4.20",
              highlight: true,
              mappedSectors: ["算力芯片"],
            },
          ],
          sourceNotes: [],
        },
        onJumpSector: (s: string) => jumped.push(s),
      },
    );

    expect(root.textContent).toContain("外围顺风");
    expect(root.textContent).toContain("人民币升值利好");
    expect(root.textContent).toContain("沪铝主连");
    expect(root.textContent).toContain("持仓相关");
    expect(root.textContent).toContain("强共振");

    const jumpBtn = [...root.querySelectorAll("button")].find((b) =>
      b.textContent?.includes("算力芯片"),
    )!;
    jumpBtn.click();
    expect(jumped).toEqual(["算力芯片"]);
  });

  it("传导卡：双向拆解、风向标保留与隐藏、双按钮联动 Kronos 轮询回显、风险股默认折叠", async () => {
    const fetchMock = await renderView(
      RadarConductionCard,
      {
        "radar/watchlist/quick-add": (_u: string, opts?: RequestInit) => {
          const body = JSON.parse(String(opts?.body ?? "{}"));
          if (body.runKronosNow) {
            return {
              code: body.code,
              name: "低位中军",
              board: "MAIN",
              boardAllowed: true,
              added: true,
              alreadyExists: false,
              requiresBoardConfirm: false,
              hint: "已提交测算",
              taskId: "k-task-1",
              taskStatus: "RUNNING",
              immediateResult: null,
            };
          }
          return {
            code: body.code,
            name: "低位中军",
            board: "MAIN",
            boardAllowed: true,
            added: true,
            alreadyExists: false,
            requiresBoardConfirm: false,
            hint: "已加入自选池",
          };
        },
        "radar/kronos-tasks/k-task-1": {
          taskId: "k-task-1",
          code: "600219",
          status: "SUCCESS",
          result: {
            code: "600219",
            name: "低位中军",
            buyLow: "4.12",
            buyHigh: "4.25",
            stopLossPrice: "3.88",
            targetPrice: "4.95",
            rrRatio: "2.48",
            kronosStatus: "OK",
            deviceUsed: "mps",
            points: [],
          },
          createdAt: "2026-12-16 15:50:00",
        },
      },
      {
        zhTitle: "氧化铝供应趋紧现货涨价",
        plainEssence: "上游铝土矿与氧化铝利润扩张，下游电解铝成本承压",
        benefitChain: [
          { segment: "上游铝土矿/氧化铝", logic: "吨毛利显著扩大", sectors: ["工业金属·铝"] },
        ],
        pressureChain: [
          { segment: "下游铝加工", logic: "原材料成本抬升", sectors: ["铝加工"] },
        ],
        anchoredSectors: ["工业金属·铝"],
        crowdingStage: "LURKING",
        crowdingLabel: "萌芽潜伏期",
        benchmarkLeaders: [
          {
            rank: 1,
            code: "300888",
            thscode: "300888.SZ",
            name: "创业板龙头",
            board: "CHINEXT",
            boardAllowed: false,
            isBenchmarkLeader: true,
            benchmarkNote: "行业风向标 · 未开权限",
            sectorName: "工业金属·铝",
            latestClose: "38.50",
            change1dPct: "5.20",
            return10dPct: "6.40",
            rsRatio: "1.12",
            score: 88,
            positionStage: "LOW_LURK",
            badges: [{ key: "low", label: "低位潜伏", tone: "POSITIVE" }],
            riskFolded: false,
            foldReasons: [],
            inWatchlist: false,
          },
        ],
        coreCandidates: [
          {
            rank: 1,
            code: "600219",
            thscode: "600219.SH",
            name: "低位中军",
            board: "MAIN",
            boardAllowed: true,
            isBenchmarkLeader: false,
            sectorName: "工业金属·铝",
            latestClose: "4.20",
            change1dPct: "2.10",
            return10dPct: "4.20",
            rsRatio: "1.08",
            score: 86,
            positionStage: "LOW_LURK",
            badges: [
              { key: "low", label: "低位潜伏", tone: "POSITIVE" },
              { key: "accel", label: "单季业绩加速", tone: "POSITIVE" },
            ],
            riskFolded: false,
            foldReasons: [],
            inWatchlist: false,
          },
        ],
        riskFoldedCandidates: [
          {
            rank: 2,
            code: "600999",
            thscode: "600999.SH",
            name: "高位爆炒票",
            board: "MAIN",
            boardAllowed: true,
            isBenchmarkLeader: false,
            sectorName: "工业金属·铝",
            latestClose: "18.90",
            return10dPct: "24.50",
            score: 30,
            positionStage: "HIGH_SPECULATION",
            badges: [{ key: "high", label: "高位爆炒", tone: "DANGER" }],
            riskFolded: true,
            foldReasons: ["近 10 日涨幅 +24.5% 超过高位阈值"],
            inWatchlist: false,
          },
        ],
        riskFoldedCount: 1,
        llmDegraded: true,
      },
    );

    expect(root.textContent).toContain("规则引擎生成（大模型暂未连通）");
    expect(root.textContent).toContain("受益环节（谁赚钱）");
    expect(root.textContent).toContain("受损 / 承压环节（谁成本变贵，防买反）");
    expect(root.textContent).toContain("行业风向标 · 未开权限");
    expect(root.textContent).toContain("创业板龙头");
    expect(root.textContent).toContain(
      "已自动折叠 1 只高位爆炒/解禁暗雷/未过排雷风险股（点击谨慎展开查看原因）",
    );
    // 默认收起时不渲染风险股明细
    expect(root.textContent).not.toContain("高位爆炒票");

    // 切换隐藏未开权限板块开关后隐藏风向标
    root.querySelector<HTMLElement>(".n-switch")!.click();
    await flush();
    expect(root.textContent).not.toContain("创业板龙头");

    // 点击「加入自选并立即测算 Kronos」并轮询就地回显 8 日目标与盈亏比
    const kronosBtn = [...root.querySelectorAll("button")].find((b) =>
      b.textContent?.includes("加入自选并立即测算 Kronos"),
    )!;
    kronosBtn.click();
    await new Promise((r) => setTimeout(r, 1400));

    expect(
      fetchMock.mock.calls.some(([u]) => String(u).includes("/radar/kronos-tasks/k-task-1")),
    ).toBe(true);
    expect(root.textContent).toContain("4.12 ~ 4.25");
    expect(root.textContent).toContain("4.95");
    expect(root.textContent).toContain("2.48");
    expect(root.textContent).toContain("跳转单股详情");
  });

  it("子页签 3：沙盘 10 字校验、本地关键词降级按钮与 1/3/5/10 日待满复盘展示", async () => {
    const fetchMock = await renderView(RadarSandbox, {
      "radar/sandbox/history": {
        items: [
          {
            id: 11,
            createdTradeDate: "2026-12-16",
            createdAt: "2026-12-16 14:20:00",
            inputText: "北美云厂商宣布追加百亿资本开支扩建算力集群",
            inputPreview: "北美云厂商宣布追加百亿资本开支扩建算力集群",
            onlyAllowedBoards: true,
            foldRiskStocks: true,
            llmUsed: false,
            llmDegraded: true,
            zhTitle: "算力基建扩产催化",
            plainEssence: "光模块与液冷链条订单加速",
            benefitChain: [],
            pressureChain: [],
            anchoredSectors: ["算力基础设施"],
            crowdingStage: "LURKING",
            crowdingLabel: "萌芽潜伏期",
            benchmarkLeaders: [],
            coreCandidates: [],
            riskFoldedCandidates: [],
            riskFoldedCount: 0,
            top3Stocks: ["中际旭创"],
            ret1dSector: "2.15",
            ret1dTop3: "3.40",
            ret3dSector: null,
            ret3dTop3: null,
            ret5dSector: null,
            ret5dTop3: null,
            ret10dSector: null,
            ret10dTop3: null,
          },
        ],
        total: 1,
        page: 1,
        pageSize: 50,
      },
      "radar/sandbox/analyze": {
        id: 12,
        createdTradeDate: "2026-12-16",
        createdAt: "2026-12-16 15:00:00",
        inputText: "测试一段超过十个字的氧化铝期货涨价新闻文本",
        inputPreview: "测试一段超过十个字的氧化铝期货涨价新闻文本",
        onlyAllowedBoards: true,
        foldRiskStocks: true,
        llmUsed: false,
        llmDegraded: true,
        zhTitle: "氧化铝涨价推演",
        plainEssence: "规则引擎生成推演结果",
        benefitChain: [],
        pressureChain: [],
        anchoredSectors: ["工业金属·铝"],
        crowdingStage: "LURKING",
        crowdingLabel: "萌芽潜伏期",
        benchmarkLeaders: [],
        coreCandidates: [],
        riskFoldedCandidates: [],
        riskFoldedCount: 0,
        top3Stocks: [],
      },
    });

    // 历史台账展示 1 日真实涨跌 + 未满 3/5/10 日显示「待满 N 日」
    expect(root.textContent).toContain("+2.15%");
    expect(root.textContent).toContain("待满 3 日");
    expect(root.textContent).toContain("待满 5 日");
    expect(root.textContent).toContain("待满 10 日");

    // 少于 10 字拦截
    const textarea = root.querySelector<HTMLTextAreaElement>(
      'textarea[aria-label="新闻文本或大白话想法"]',
    )!;
    setInput(textarea, "不足十字");
    const runBtn = [...root.querySelectorAll("button")].find((b) =>
      b.textContent?.includes("开始实时推演"),
    )!;
    runBtn.click();
    await flush();
    expect(root.textContent).toContain("请输入至少 10 字的新闻内容或推演想法");

    // 合法输入提交后降级展示「按本地关键词匹配板块」按钮
    setInput(textarea, "测试一段超过十个字的氧化铝期货涨价新闻文本");
    runBtn.click();
    await flush();
    expect(root.textContent).toContain("按本地关键词匹配板块");
    const fallbackBtn = [...root.querySelectorAll("button")].find((b) =>
      b.textContent?.includes("按本地关键词匹配板块"),
    )!;
    fallbackBtn.click();
    await flush();
    const analyzeCalls = fetchMock.mock.calls.filter(([u]) =>
      String(u).includes("/radar/sandbox/analyze"),
    );
    expect(JSON.parse(String(analyzeCalls.at(-1)?.[1]?.body))).toMatchObject({
      forceLocalFallback: true,
    });
  });
});

describe("V2.0 对 V1.0 四处非侵入联动验证", () => {
  it("今日作战台展示全球隔夜风向条且持仓卡展示行业风向与暗雷徽章", async () => {
    await renderView(Home, {
      dashboard: {
        temperature: {
          tradeDate: "2026-12-16",
          snapshotPhase: "INTRADAY",
          level: "GREEN",
          levelLabel: "进攻期",
          suggestedPosMin: 70,
          suggestedPosMax: 100,
          shChangePct: "0.72",
          hs300ChangePct: "0.48",
          limitDownCount: 5,
          plainSummary: "指数站上 20 日均线",
        },
        sentinel: {
          quoteSourceState: "PRIMARY_THS",
          llmStatus: "OK",
          marketPhase: "TRADING",
        },
        globalMacro: {
          tradeDate: "2026-12-16",
          capturedAt: "2026-12-16 08:45:00",
          regime: "TAILWIND",
          regimeLabel: "外围顺风",
          totalScore: 4,
          cnhRate: "7.19",
          cnhChangePct: "-0.83",
          cnhDirection: "APPRECIATION",
          cnhDirectionLabel: "人民币升值利好",
          tnxYield: "4.10",
          tnxChangeBp: "-6",
          hxcChangePct: "2.40",
          soxChangePct: "1.90",
          usMarketClosed: false,
          plainSummary: "外资回流顺风",
          usTechBenchmarks: [],
          sourceNotes: [],
        },
        positions: [
          {
            code: "600219",
            thscode: "600219.SH",
            name: "南山铝业",
            board: "MAIN",
            totalShares: 2000,
            sellableShares: 2000,
            frozenShares: 0,
            avgCostInclFee: "4.10",
            latestPrice: "4.28",
            dayChangePct: "2.15",
            marketValue: "8560.00",
            unrealizedPnl: "360.00",
            unrealizedPnlPct: "4.39",
            stopLossPrice: "3.85",
            targetProfitPrice: "4.80",
            trailingActivated: false,
            trailingEnabled: true,
            holdingTradingDays: 5,
            nearStopLossWarning: false,
            upstreamCommodityHint: "沪铝主连 +2.8% · 仓单 5 日去库 -7.0%",
            radarBadges: [
              { key: "unlock", label: "隐形核弹·解禁预警", tone: "DANGER" },
            ],
          },
        ],
        topCandidates: [],
        nearMissCount: 0,
        candidateEmptyReason: "NO_QUALIFIED_STOCK",
      },
    });

    expect(root.textContent).toContain("外围顺风");
    expect(root.textContent).toContain("人民币升值利好");
    expect(root.textContent).toContain("进入产业风口雷达");
    expect(root.textContent).toContain("沪铝主连 +2.8% · 仓单 5 日去库 -7.0%");
    expect(root.textContent).toContain("隐形核弹·解禁预警");
  });

  it("单股雷达体检卡当日历源暂缺时明确显示灰标解禁/财报日历暂缺", async () => {
    await renderView(
      RadarStockCheckup,
      {
        "radar/stocks/600219/checkup": {
          code: "600219",
          name: "南山铝业",
          sectors: ["工业金属·铝"],
          sectorCrowding: {
            tradeDate: "2026-12-16",
            sectorCode: "881168",
            sectorName: "工业金属·铝",
            change1dPct: "1.90",
            turnover: "12000000000",
            marketTotalTurnover: "1000000000000",
            turnoverSharePct: "1.20",
            activePercentile: "38.0",
            historyDays: 120,
            crowdingStage: "LURKING",
            crowdingLabel: "萌芽潜伏期",
            catalystCount: 3,
          },
          upstreamCommodities: [],
          usTechMappings: [],
          checkupItems: [],
          badges: [],
          recentEvents: [],
          calendarSourceOk: false,
          calendarNote: "外部日历源暂未返回数据，请以交易所公告为准",
        },
      },
      { code: "600219" },
    );

    expect(root.textContent).toContain("解禁/财报日历暂缺");
    expect(root.textContent).toContain("萌芽潜伏期");
  });

  it("警报流水支持 RADAR 产业雷达队列与全部 V2.0 雷达警报中文映射", async () => {
    expect(queues.RADAR).toBe("产业雷达");
    expect(queueLabel("RADAR")).toBe("产业雷达");
    expect(cn("RADAR_S_TIER")).toBe("产业雷达 S 级催化");
    expect(cn("RADAR_UNLOCK_WARN")).toBe("持仓限售股解禁暗雷");
    expect(signals.RADAR_COMMODITY_SURGE).toBe("上游商品涨价强共振");

    await renderView(Alerts, {
      "sentinel/status": {
        marketPhase: "TRADING",
        isPaused: false,
        statusText: "盘中巡检中",
        quoteSourceState: "PRIMARY_THS",
        llmStatus: "OK",
        portfolioCount: 1,
        watchlistCount: 2,
        mutedCodesToday: [],
      },
      alerts: {
        items: [
          {
            id: 501,
            tradeDate: "2026-12-16",
            triggeredAt: "2026-12-16 10:15:00",
            level: "ORANGE",
            queueType: "RADAR",
            code: "600219",
            name: "南山铝业",
            signalType: "RADAR_UNLOCK_WARN",
            title: "持仓解禁预警",
            plainAdvice: "未来 18 天存在大额解禁",
            markdownPayload: "# 解禁预警",
            pushStatus: "DELIVERED",
            retryCount: 0,
          },
        ],
        total: 1,
        page: 1,
        pageSize: 50,
      },
    });

    expect(root.textContent).toContain("产业雷达");
    expect(root.textContent).toContain("持仓限售股解禁暗雷");
    expect(root.textContent).not.toContain("RADAR_UNLOCK_WARN");
  });

  it("V2.0 雷达配置面板校验 SEC UA 并支持连通体检与恢复默认弹窗", async () => {
    const fetchMock = await renderView(RadarSettingsPanel, {
      "radar/settings": {
        yahooEnabled: true,
        secEnabled: true,
        secUserAgent: "",
        rssEnabled: true,
        akshareEnabled: true,
        usTechSymbols: ["^SOX", "NVDA"],
        premarketBatchTime: "08:45",
        postmarketBatchTime: "15:45",
        intradayIntervalMin: 15,
        sTierPushEnabled: true,
        sTierDailyLimit: 3,
        commodity1dPctThreshold: "2.5",
        commodity5dPctThreshold: "5.0",
        receipt5dDropThreshold: "-5.0",
        crowdingOverheatPct: 85,
        crowdingWindowDays: 120,
        highPos10dPct: 20,
        highPos20dPct: 35,
        unlockRatioThresholdPct: "5.0",
        earningsBlindboxDays: 5,
        rssSources: [
          {
            id: 1,
            name: "CNBC 财经",
            url: "https://example.com/cnbc.xml",
            category: "财经",
            isPreset: true,
            enabled: true,
            consecutiveFailures: 0,
          },
        ],
        sourceHealth: [
          {
            sourceKey: "YAHOO",
            displayName: "Yahoo Finance",
            status: "UP",
            consecutiveFailures: 0,
            message: "正常",
          },
        ],
      },
      "radar/settings/test-source": {
        ok: true,
        latencyMs: 320,
        message: "ok",
        sampleCount: 9,
      },
    });

    // 保存时拦截空 SEC UA
    const saveBtn = [...root.querySelectorAll("button")].find((b) =>
      b.textContent?.includes("保存 V2.0 雷达配置"),
    )!;
    saveBtn.click();
    await flush();
    expect(root.textContent).toContain(
      "开启 SEC EDGAR 必须填写包含联系邮箱的合规 User-Agent",
    );

    // 点击立即连通体检
    const testBtn = [...root.querySelectorAll("button")].find((b) =>
      b.textContent?.includes("立即连通体检"),
    )!;
    testBtn.click();
    await flush();
    expect(
      fetchMock.mock.calls.some(([u]) =>
        String(u).includes("/radar/settings/test-source"),
      ),
    ).toBe(true);
    expect(root.textContent).toContain("连通正常！");
  });
});
