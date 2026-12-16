import Decimal from "decimal.js";
import { date, type Seed } from "./api";
import type {
  PortfolioPositionDto,
  PortfolioTradeCreateRequest,
  SettingsDto,
  SettingsUpdateRequest,
  TradeSide,
} from "./contract";
export const cash = (s: unknown) =>
  /^\d+(\.\d{1,2})?$/.test(String(s)) && Number(s) > 0;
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
export function lines(price: string, config: SettingsDto) {
  const x = new Decimal(price),
    loss = x.mul(config.defaultStopLossPct).div(100);
  return {
    stopLossPrice: x.minus(loss).toFixed(2),
    targetProfitPrice: x.plus(loss.mul(config.minRrRatio)).toFixed(2),
  };
}
export function validate(
  f: PortfolioTradeCreateRequest,
  p?: PortfolioPositionDto,
) {
  const errors: Record<string, string> = {};
  const n = f.shares;
  if (!/^\d{6}$/.test(f.code)) errors.code = "请选择或输入有效的 A 股股票";
  if (!cash(f.price)) errors.price = "请填写大于 0 的成交价格";
  if (f.side === "BUY") {
    if (!Number.isSafeInteger(n) || n <= 0 || n % 100)
      errors.shares = "A 股买入股数必须为 100 股的整数倍";
    if (!cash(f.stopLossPrice) || Number(f.stopLossPrice) >= +f.price)
      errors.stopLossPrice = "铁律止损价必须低于本次买入成交价";
    else if (
      p &&
      Number(f.stopLossPrice) < +p.stopLossPrice &&
      !f.allowLowerStopLoss
    )
      errors.stopLossPrice = "请确认主动下调止损价";
    if (!cash(f.targetProfitPrice) || Number(f.targetProfitPrice) <= +f.price)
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
  if (
    f.totalFeeOverride != null &&
    !/^\d+(\.\d{1,2})?$/.test(f.totalFeeOverride)
  )
    errors.totalFeeOverride = "请填写非负税费，最多 2 位小数";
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
  if (!cash(s.totalCapital)) e.totalCapital = "请填写大于 0 的实盘总本金";
  if (!(
    s.boardMainEnabled ||
    s.boardBseEnabled ||
    s.boardChinextEnabled ||
    s.boardStarEnabled
  ))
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
