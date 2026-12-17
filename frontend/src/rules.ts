import Decimal from "decimal.js";
import { date, type Seed } from "./api";
import type {
  PortfolioPositionDto,
  PortfolioTradeCreateRequest,
  RadarSettingsUpdateRequest,
  SettingsDto,
  SettingsUpdateRequest,
  TradeSide,
  V3EngineSettingsUpdateRequest,
} from "./contract";

export const cash = (s: unknown) =>
  /^\d+(\.\d{1,2})?$/.test(String(s)) && Number(s) > 0;

export const priceValid = (s: unknown) => {
  const raw = s == null ? "" : String(s).trim();
  return /^\d+(\.\d{1,4})?$/.test(raw) && Number(raw) > 0;
};

export function checkPrice(s: unknown, label = "成交价格"): string | undefined {
  const raw = s == null ? "" : String(s).trim();
  if (!raw || !/^\d+(\.\d+)?$/.test(raw)) return `请填写大于 0 的${label}`;
  const num = Number(raw);
  if (!Number.isFinite(num) || !(num > 0)) return `请填写大于 0 的${label}`;
  if (!/^\d+(\.\d{1,4})?$/.test(raw)) return "价格最多支持 4 位小数";
  return undefined;
}

export function checkMoney(
  s: unknown,
  opts: { allowZero?: boolean; invalidMessage: string },
): string | undefined {
  const raw = s == null ? "" : String(s).trim();
  const allowZero = Boolean(opts.allowZero);
  if (raw && /^\d+(\.\d+)?$/.test(raw)) {
    const num = Number(raw);
    if (Number.isFinite(num) && (allowZero ? num >= 0 : num > 0)) {
      return /^\d+(\.\d{1,2})?$/.test(raw) ? undefined : "金额最多支持 2 位小数";
    }
  }
  return opts.invalidMessage;
}

export function prefill(
  s: Seed,
  side: TradeSide,
  p?: PortfolioPositionDto,
): PortfolioTradeCreateRequest {
  return {
    code: s.code ?? "",
    side,
    price: s.latestPrice ?? s.latestClose ?? p?.latestPrice ?? "",
    shares:
      side === "SELL" ? (p?.sellableShares ?? 0) : (s.suggestedShares ?? 100),
    tradeDate: date(),
    ...(side === "BUY"
      ? {
          stopLossPrice: p?.stopLossPrice ?? s.stopLossPrice ?? "",
          targetProfitPrice:
            s.targetPrice ?? p?.targetProfitPrice ?? s.targetProfitPrice ?? "",
        }
      : {}),
    note: "",
    allowLowerStopLoss: false,
  };
}

const PRICE_STEP = new Decimal("0.0001");
function formatPrice(d: Decimal): string {
  return d
    .toDecimalPlaces(4, Decimal.ROUND_HALF_UP)
    .toFixed(4)
    .replace(/(\.\d{2,}?)0+$/, "$1");
}

export function lines(price: string, config: SettingsDto) {
  const x = new Decimal(price),
    loss = x.mul(config.defaultStopLossPct).div(100);
  let stop = x.minus(loss).toDecimalPlaces(4, Decimal.ROUND_HALF_UP);
  if (stop.gte(x)) stop = x.minus(PRICE_STEP);
  if (stop.lte(0) && x.gt(PRICE_STEP)) stop = PRICE_STEP;
  let target = x
    .plus(loss.mul(config.minRrRatio))
    .toDecimalPlaces(4, Decimal.ROUND_HALF_UP);
  if (target.lte(x)) target = x.plus(PRICE_STEP);
  return {
    stopLossPrice: formatPrice(stop),
    targetProfitPrice: formatPrice(target),
  };
}

export function validate(
  f: PortfolioTradeCreateRequest,
  p?: PortfolioPositionDto,
) {
  const errors: Record<string, string> = {};
  const n = f.shares;
  if (!/^\d{6}$/.test(f.code)) errors.code = "请选择或输入有效的 A 股股票";
  const priceErr = checkPrice(f.price, "成交价格");
  if (priceErr) errors.price = priceErr;
  if (f.side === "BUY") {
    if (!Number.isSafeInteger(n) || n <= 0 || n % 100)
      errors.shares = "A 股买入股数必须为 100 股的整数倍";
    const stopErr = checkPrice(f.stopLossPrice, "铁律止损价");
    if (stopErr) errors.stopLossPrice = stopErr;
    else if (!priceErr && Number(f.stopLossPrice) >= Number(f.price))
      errors.stopLossPrice = "铁律止损价必须低于本次买入成交价";
    else if (
      p &&
      Number(f.stopLossPrice) < +p.stopLossPrice &&
      !f.allowLowerStopLoss
    )
      errors.stopLossPrice = "请确认主动下调止损价";
    const targetErr = checkPrice(f.targetProfitPrice, "第一目标止盈价");
    if (targetErr) errors.targetProfitPrice = targetErr;
    else if (!priceErr && Number(f.targetProfitPrice) <= Number(f.price))
      errors.targetProfitPrice = "第一目标止盈价必须高于本次买入成交价";
  } else if (!p || !Number.isSafeInteger(n) || n <= 0 || n > p.sellableShares)
    errors.shares =
      "当前可卖股数为 " +
      (p?.sellableShares ?? 0) +
      " 股（另有 " +
      (p?.frozenShares ?? 0) +
      " 股受 T+1 限制今日不可卖），请核对卖出股数";
  else if (
    (n % 100 && (n !== p.totalShares || p.frozenShares)) ||
    (p.totalShares > n && p.totalShares - n < 100)
  )
    errors.shares = "零股须一次性全部卖出，不可留下不足 100 股";
  if (
    !f.tradeDate ||
    f.tradeDate > date() ||
    [0, 6].includes(new Date(f.tradeDate).getUTCDay())
  )
    errors.tradeDate = "请选择不晚于今天的 A 股交易日";
  if (f.totalFeeOverride != null) {
    const feeErr = checkMoney(f.totalFeeOverride, {
      allowZero: true,
      invalidMessage: "请填写非负税费",
    });
    if (feeErr) errors.totalFeeOverride = feeErr;
  }
  if ((f.note?.length ?? 0) > 100) errors.note = "备注最长 100 字";
  return errors;
}

export const briefs = [
  "briefPremarketEnabled",
  "briefCloseEnabled",
  "briefPlanEnabled",
] as const;

export function validUrl(s: string, secure = false) {
  try {
    const u = new URL(s);
    return (
      /^https?:\/\/[^/\s]/i.test(s) &&
      !/[\s\\]/.test(s) &&
      !u.username &&
      !u.password &&
      (!secure || u.protocol === "https:")
    );
  } catch {
    return false;
  }
}

export const webhookError = "请先配置有效的钉钉机器人 Webhook URL";

export function checkSettings(s: SettingsUpdateRequest) {
  const e: Record<string, string> = {};
  const capErr = checkMoney(s.totalCapital, {
    allowZero: false,
    invalidMessage: "请填写大于 0 的实盘总本金",
  });
  if (capErr) e.totalCapital = capErr;
  if (
    !(
      s.boardMainEnabled ||
      s.boardBseEnabled ||
      s.boardChinextEnabled ||
      s.boardStarEnabled
    )
  )
    e.boardMainEnabled = "请至少保留开启一个 A 股板块";
  if (
    (s.llmBaseUrl || s.llmApiKeyPlain || s.llmModelName) &&
    !validUrl(s.llmBaseUrl ?? "")
  )
    e.llmBaseUrl = "请输入合法的大模型 Base URL";
  if (
    (s.dingtalkWebhookUrl || briefs.some((k) => s[k])) &&
    !validUrl(s.dingtalkWebhookUrl ?? "", true)
  )
    e.dingtalkWebhookUrl = webhookError;
  if (s.intranetBaseUrl && !validUrl(s.intranetBaseUrl))
    e.intranetBaseUrl = "请输入合法的内网访问基础 URL";
  return e;
}

export function changes(s: SettingsUpdateRequest, old: SettingsUpdateRequest) {
  const patch: SettingsUpdateRequest = Object.fromEntries(
    Object.entries(s).filter(
      ([k, v]) =>
        v !== old[k as keyof SettingsUpdateRequest] &&
        (!k.endsWith("Plain") || v),
    ),
  );
  if (patch.dingtalkWebhookUrl === "") for (const k of briefs) patch[k] = false;
  return patch;
}

// ===== V2.0 PRD_V2.0 Appendix A.3 Validation Rules =====

export function checkSandboxInput(raw: string): string | undefined {
  const trimmed = raw.trim();
  if (trimmed.length < 10) return "请输入至少 10 字的新闻内容或推演想法";
  if (trimmed.length > 3000) return "单次输入最多支持 3000 字，请精简后重试";
  return undefined;
}

export function validSecUserAgent(raw: string): boolean {
  const trimmed = raw.trim();
  if (!trimmed) return false;
  const emailMatch = trimmed.match(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/i);
  if (!emailMatch) return false;
  const withoutEmail = trimmed
    .replace(emailMatch[0], "")
    .replace(/[()<>[\]\s]/g, "");
  return withoutEmail.length >= 2;
}

export function checkRssSource(
  input: { name: string; url: string },
  existingUrls: string[],
  selfUrl = "",
): Record<string, string> {
  const errs: Record<string, string> = {};
  if (!input.name.trim()) errs.name = "请填写 RSS 源名称";
  const url = input.url.trim();
  if (!validUrl(url)) {
    errs.url = "请输入合法的 RSS 地址";
  } else {
    const lower = url.toLowerCase();
    const selfLower = selfUrl.trim().toLowerCase();
    if (
      existingUrls.some(
        (u) =>
          u.trim().toLowerCase() === lower &&
          u.trim().toLowerCase() !== selfLower,
      )
    ) {
      errs.url = "该 RSS 源已存在";
    }
  }
  return errs;
}

export function checkRadarSettings(
  s: RadarSettingsUpdateRequest,
): Record<string, string> {
  const errs: Record<string, string> = {};

  if (s.secEnabled && !validSecUserAgent(s.secUserAgent ?? "")) {
    errs.secUserAgent = "开启 SEC EDGAR 必须填写包含联系邮箱的合规 User-Agent";
  }

  const limit = Number(s.sTierDailyLimit);
  if (!Number.isInteger(limit) || limit < 1 || limit > 10) {
    errs.sTierDailyLimit = "S 级每日推送上限须在 1–10 条之间";
  }

  const interval = Number(s.intradayIntervalMin);
  if (!Number.isInteger(interval) || interval < 5 || interval > 30) {
    errs.intradayIntervalMin = "盘中巡检间隔须在 5–30 分钟之间";
  }

  const overheat = Number(s.crowdingOverheatPct);
  if (!Number.isInteger(overheat) || overheat < 70 || overheat > 95) {
    errs.crowdingOverheatPct = "过热分位阈值须设在 70%–95% 之间";
  }

  const unlockRaw =
    s.unlockRatioThresholdPct == null
      ? ""
      : String(s.unlockRatioThresholdPct).trim();
  const unlockNum = Number(unlockRaw);
  if (
    !unlockRaw ||
    !/^\d+(\.\d)?$/.test(unlockRaw) ||
    !Number.isFinite(unlockNum) ||
    unlockNum < 1.0 ||
    unlockNum > 20.0
  ) {
    errs.unlockRatioThresholdPct = "解禁比例阈值须在 1.0%–20.0% 之间";
  }

  const h10 = Number(s.highPos10dPct);
  const h20 = Number(s.highPos20dPct);
  if (!Number.isInteger(h10) || h10 < 10 || h10 > 40 || (Number.isInteger(h20) && h10 >= h20)) {
    errs.highPos10dPct = "10 日高位阈值须在 10%–40% 之间且小于 20 日阈值";
  }
  if (!Number.isInteger(h20) || h20 < 15 || h20 > 80) {
    errs.highPos20dPct = "20 日高位阈值须在 15%–80% 之间";
  }

  const blindbox = Number(s.earningsBlindboxDays);
  if (!Number.isInteger(blindbox) || blindbox < 1 || blindbox > 10) {
    errs.earningsBlindboxDays = "财报盲盒提前交易日须在 1–10 日之间";
  }

  const c1d = Number(s.commodity1dPctThreshold);
  if (!Number.isFinite(c1d) || c1d <= 0 || c1d > 30) {
    errs.commodity1dPctThreshold = "商品单日涨价阈值须在 0–30% 之间";
  }

  const c5d = Number(s.commodity5dPctThreshold);
  if (!Number.isFinite(c5d) || c5d <= 0 || c5d > 60) {
    errs.commodity5dPctThreshold = "商品 5 日涨价阈值须在 0–60% 之间";
  }

  const r5d = Number(s.receipt5dDropThreshold);
  if (!Number.isFinite(r5d) || r5d < -50 || r5d >= 0) {
    errs.receipt5dDropThreshold = "仓单 5 日去库阈值须为负数（如 -5.0）";
  }

  if (!s.premarketBatchTime) errs.premarketBatchTime = "请选择盘前批处理时间";
  if (!s.postmarketBatchTime) errs.postmarketBatchTime = "请选择盘后批处理时间";

  return errs;
}

// ===== V3.0 PRD_V3.0 Section 6.1 & Appendix A.3 Validation Rules =====
const VALID_V3_STYLES = new Set(["CONSERVATIVE", "BALANCED", "AGGRESSIVE"]);

function parseDecimal(raw: unknown): { ok: boolean; value: number; text: string } {
  const text = raw == null ? "" : String(raw).trim();
  if (!text || !/^\d+(\.\d+)?$/.test(text)) return { ok: false, value: NaN, text };
  const value = Number(text);
  return { ok: Number.isFinite(value), value, text };
}

export function checkV3Settings(
  s: V3EngineSettingsUpdateRequest,
): Record<string, string> {
  const errs: Record<string, string> = {};

  if (!s.strategyStyle || !VALID_V3_STYLES.has(s.strategyStyle)) {
    errs.strategyStyle = "请选择有效的默认作战风格";
  }

  const qg = Number(s.quotaGreen);
  const qy = Number(s.quotaYellow);
  const qr = Number(s.quotaRed);
  const qgValid = Number.isInteger(qg) && qg >= 2 && qg <= 6;
  const qyValid = Number.isInteger(qy) && qy >= 1 && qy <= 5;
  const qrValid = Number.isInteger(qr) && qr >= 0 && qr <= 2;

  if (!qgValid) errs.quotaGreen = "绿灯每日精选配额上限须在 2–6 之间";
  if (!qyValid) errs.quotaYellow = "黄灯每日精选配额上限须在 1–5 之间";
  if (!qrValid) errs.quotaRed = "红灯每日精选配额上限须在 0–2 之间";
  if (qgValid && qyValid && qrValid) {
    if (qr > qy) {
      errs.quotaRed = "每日精选配额须满足红灯不高于黄灯、黄灯不高于绿灯";
    } else if (qy > qg) {
      errs.quotaYellow = "每日精选配额须满足红灯不高于黄灯、黄灯不高于绿灯";
    }
  }

  const redScale = Number(s.redPositionScalePct);
  if (!Number.isInteger(redScale) || redScale < 20 || redScale > 60) {
    errs.redPositionScalePct = "红灯仓位折算比例须在 20%–60% 之间";
  }

  const wideNet = Number(s.wideNetSize);
  if (!Number.isInteger(wideNet) || wideNet < 20 || wideNet > 50) {
    errs.wideNetSize = "宽网候选池数量须在 20–50 只之间";
  }

  const stopMin = parseDecimal(s.stopCorridorMinPct);
  const stopMax = parseDecimal(s.stopCorridorMaxPct);
  const stopMinInRange =
    stopMin.ok && stopMin.value >= 2.0 && stopMin.value <= 5.0;
  const stopMaxInRange =
    stopMax.ok && stopMax.value >= 5.0 && stopMax.value <= 12.0;
  if (!stopMinInRange || (stopMax.ok && stopMin.value >= stopMax.value)) {
    errs.stopCorridorMinPct = "止损走廊下限须在 2%–5% 之间且低于上限";
  }
  if (!stopMaxInRange) {
    errs.stopCorridorMaxPct = "止损走廊上限须在 5%–12% 之间";
  }

  const p80 = Number(s.breakoutP80WeightPct);
  if (!Number.isInteger(p80) || p80 < 0 || p80 > 80) {
    errs.breakoutP80WeightPct = "突破型有效目标价 P80 权重须在 0%–80% 之间";
  }

  const rrFields = [
    ["minRrBalanced", "均衡波段盈亏比底线须在 1.0–3.0 之间"],
    ["minRrConservative", "保守稳健盈亏比底线须在 1.0–3.0 之间"],
    ["minRrAggressive", "进取猎手盈亏比底线须在 1.0–3.0 之间"],
  ] as const;
  for (const [k, msg] of rrFields) {
    const parsed = parseDecimal(s[k]);
    if (!parsed.ok || parsed.value < 1.0 || parsed.value > 3.0) {
      errs[k] = msg;
    }
  }

  const maxLlm = Number(s.maxLlmCallsPerRun);
  if (!Number.isInteger(maxLlm) || maxLlm < 4 || maxLlm > 15) {
    errs.maxLlmCallsPerRun = "单轮大模型调用上限须在 4–15 次之间";
  }

  const maxSector = Number(s.maxPerSector);
  if (!Number.isInteger(maxSector) || maxSector < 1 || maxSector > 3) {
    errs.maxPerSector = "同一细分板块最多入选数须在 1–3 只之间";
  }

  const gap = parseDecimal(s.breakoutGapAbortPct);
  if (
    !gap.ok ||
    !/^\d+(\.\d)?$/.test(gap.text) ||
    gap.value < 1.0 ||
    gap.value > 5.0
  ) {
    errs.breakoutGapAbortPct = "突破跳空放弃阈值须在 1.0%–5.0% 之间";
  }

  return errs;
}
