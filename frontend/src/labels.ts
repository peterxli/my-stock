export const temperature = {
  GREEN: "绿灯·进攻期",
  YELLOW: "黄灯·震荡期",
  RED: "红灯·防守期",
};
export const levels = {
  RED: "红牌止损 / 利空",
  ORANGE: "橙牌止盈 / 滞涨",
  GREEN: "绿色低吸",
  BLUE: "蓝色简报",
};
export const sources = {
  SYSTEM: "系统初筛",
  WATCHLIST: "我的自选",
  BOTH: "系统初筛 + 我的自选",
};
export const patterns = {
  PULLBACK: "回调低吸型",
  BREAKOUT: "温和启动型",
  WATCHING: "观察中",
};
export const pushes = {
  DELIVERED: "已送达",
  SUPPRESSED: "已抑制",
  MUTED: "已静默",
  FAILED: "推送失败",
  SKIPPED_NO_WEBHOOK: "未配置机器人",
};
export const signals = {
  STOP_LOSS: "铁律止损",
  NEGATIVE_NEWS: "突发利空",
  MARKET_RED: "大盘转红",
  TARGET_PROFIT: "目标止盈",
  TRAILING_STOP: "移动止盈",
  TIME_STOP: "时间止损",
  POSITIVE_NEWS: "突发利好",
  LOW_BUY: "低吸买点",
  BRIEF_PREMARKET: "盘前速览",
  BRIEF_CLOSE: "收盘小结",
  BRIEF_PLAN: "盘后选股",
  EX_DIVIDEND: "除权折算",
  OPS_QUOTE_DOWN: "行情中断",
  OPS_BOTH_DOWN: "双源中断",
  OPS_NAS: "备份异常",
  OPS_QUOTE_OUTAGE: "实时行情暂断",
  OPS_NAS_FAILED: "备份异常",
};
export const board = {
  MAIN: "沪深主板",
  CHINEXT: "创业板",
  STAR: "科创板",
  BSE: "北交所",
};
export const labels: Record<string, string> = {
  ...signals,
  ...levels,
  ...temperature,
  ...patterns,
  ...board,
  ...sources,
  ...pushes,
  FAILED: "失败",
  PRIMARY_THS: "主源：同花顺",
  FALLBACK_AKSHARE: "已切换备源行情 · 备源：东财/AKShare",
  BOTH_DOWN: "实时行情暂断，正在重连 · 已暂停信号",
  TOP_PICK: "精选候选",
  NEAR_MISS: "接近达标观察股",
  WATCHLIST_ONLY: "仅自选观察",
  FILTERED_L3: "预测未入选",
  BUY: "买入",
  SELL: "卖出",
  FAST_DISCIPLINE: "快速纪律回测",
  FULL_KRONOS_AI: "完整预测回测",
  PENDING: "排队中",
  RUNNING: "运行中",
  SUCCESS: "成功",
  UP: "正常",
  DOWN: "离线",
  DEGRADED: "降级",
  mps: "MPS 加速已启用",
  cpu: "CPU 降级",
  OK: "正常",
  DEGRADED_TEMPLATE: "已降级规则模板",
  UNCONFIGURED: "未配置",
  EOD: "盘后",
  INTRADAY: "盘中",
  TRADING: "盘中巡检中",
  CLOSED_NON_TRADING_DAY: "休市中",
  CLOSED_OFF_HOURS: "已休市",
  PAUSE: "暂停巡检",
  RESUME: "恢复巡检",
  POLL_NOW: "立即巡检",
  UNAVAILABLE: "预测暂缺",
  SKIPPED: "已跳过预测",
  LLM: "大模型解读",
  RULE_TEMPLATE: "规则白话生成（大模型暂未连通）",
  NO_QUALIFIED_STOCK:
    "今日盘后未筛出同时满足排雷与盈亏比 ≥ 2.0 的高胜算标的，宁缺毋滥建议观望",
  NOT_RUN_YET: "尚未运行盘后选股",
  SCHEDULED: "定时执行",
  MANUAL: "手动执行",
  WAKE_CATCHUP: "唤醒补跑",
  PARTIAL: "部分完成",
  POSITIVE: "利好",
  NEGATIVE: "利空",
  NEUTRAL: "中性",
  PORTFOLIO: "实盘持仓",
  MARKET: "大盘",
  BRIEF: "定时简报",
  INTRADAY_LIVE: "盘中实时",
  EOD_BACKFILL: "盘后补录",
  LIMIT_DOWN_NEXT_OPEN: "跌停顺延",
  mini: "迷你版",
  small: "小型版",
  base: "基础版",
  WARN: "警告",
  ALL: "全部",
  PROFIT: "盈利",
  LOSS: "亏损",
  TAKE_PROFIT: "目标止盈",
  OPS_QUOTES: "行情中断",
  OPS_JOB_FAILED: "任务失败",
  OPS_NAS_BACKUP_FAILED: "网络备份失败",
};
export function cn(k: string = ""): string {
  return Object.hasOwn(labels, k)
    ? labels[k]
    : k.startsWith("OPS_")
      ? "运维提醒"
      : k.startsWith("BRIEF_")
        ? "定时简报"
        : "其他";
}
export const tone = (x: unknown) =>
  Number(x) > 0 ? "up" : Number(x) < 0 ? "down" : "muted";
export const signed = (x: unknown, unit = "") =>
  x == null ? "—" : (Number(x) > 0 ? "+" : "") + x + unit;
const formatter = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Shanghai",
  dateStyle: "short",
  timeStyle: "medium",
});
export function timestamp(raw: string) {
  const iso = raw.replace(" ", "T");
  const instant = new Date(
    /(Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : iso + "+08:00",
  );
  return Number.isNaN(+instant) ? "—" : formatter.format(instant);
}
