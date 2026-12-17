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
  BREAKOUT: "强势突破",
  WATCHING: "观察中",
};
export const strategyStyles = {
  CONSERVATIVE: "保守稳健",
  BALANCED: "均衡波段",
  AGGRESSIVE: "进取猎手",
};
export const pickStyles = {
  LURK: "低位潜伏",
  BREAKOUT: "强势突破",
  WATCHING: "观察中",
};
export const v3StageStatuses = {
  FINAL_SELECTED: "终审入选",
  FINAL_ELIMINATED: "终审淘汰",
  VETOED: "一票否决",
  PRELIMINARY_ELIMINATED: "初审淘汰",
  LOW_RR: "盈亏比低于底线",
  SECTOR_CAP_REPLACED: "集中度递补",
  WATCHLIST_ONLY: "仅自选观察",
};
export const paperMatchActions = {
  FILLED: "已自动撮合",
  SKIPPED_GAP_TOO_HIGH: "跳空过高放弃",
  SKIPPED_LIMIT_UP: "封涨停未成交",
  SKIPPED_NO_CASH: "资金不足跳过",
  SKIPPED_RED_CAP: "红灯仓位上限跳过",
};
export const pushes = {
  DELIVERED: "已送达",
  SUPPRESSED: "已抑制",
  MUTED: "已静默",
  FAILED: "推送失败",
  SKIPPED_NO_WEBHOOK: "未配置机器人",
};
export const queues = {
  PORTFOLIO: "实盘持仓",
  WATCHLIST: "观察池",
  MARKET: "大盘",
  BRIEF: "定时简报",
  SYSTEM: "系统",
  RADAR: "产业雷达",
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
  BREAKOUT_BUY: "突破买点",
  BRIEF_PREMARKET: "盘前速览",
  BRIEF_CLOSE: "收盘小结",
  BRIEF_PLAN: "盘后选股",
  EX_DIVIDEND: "除权折算",
  OPS_QUOTE_DOWN: "行情中断",
  OPS_BOTH_DOWN: "双源中断",
  OPS_NAS: "备份异常",
  OPS_QUOTE_OUTAGE: "实时行情暂断",
  OPS_NAS_FAILED: "备份异常",
  // V2.0 Industry Catalyst Radar Alert Signal Types
  RADAR_S_TIER: "产业雷达 S 级催化",
  RADAR_S_EVENT: "产业雷达 S 级催化",
  RADAR_COMMODITY_SURGE: "上游商品涨价强共振",
  RADAR_COMMODITY_DROP: "上游商品大跌警示",
  RADAR_COMMODITY_RESONANCE: "商品涨价去库共振",
  RADAR_OVERHEATED: "板块极度拥挤过热预警",
  RADAR_SECTOR_OVERHEATED: "板块极度拥挤过热预警",
  RADAR_UNLOCK_WARN: "持仓限售股解禁暗雷",
  RADAR_REDUCTION_WARN: "持仓大股东减持暗雷",
  RADAR_EARNINGS_BLINDBOX: "持仓临近财报盲盒",
  RADAR_HOLDING_RISK: "持仓暗雷预警",
  RADAR_HOLDING_ALERT: "持仓行业风向提醒",
  RADAR_BUYBACK: "持仓回购增持利好",
};
export const board = {
  MAIN: "沪深主板",
  CHINEXT: "创业板",
  STAR: "科创板",
  BSE: "北交所",
};
export const macroRegimes = {
  TAILWIND: "外围顺风",
  NEUTRAL: "外围中性",
  HEADWIND: "外围逆风",
};
export const cnhDirections = {
  APPRECIATION: "人民币升值利好",
  DEPRECIATION: "人民币贬值承压",
  FLAT: "人民币汇率平稳",
  UNKNOWN: "暂缺",
};
export const crowdingStages = {
  LURKING: "萌芽潜伏期",
  MAIN_DIVERGENCE: "主升分歧期",
  OVERHEATED: "极度拥挤过热预警·只卖不买",
  NEW_CONCEPT: "新概念·暂无历史分位",
};
export const resonanceLevels = {
  STRONG_RESONANCE: "强共振",
  PRICE_WATCH: "涨价关注",
  DESTOCK_LURK: "去库潜伏",
  NORMAL: "常规平稳",
  DROP_WARN: "跌价警示",
};
export const commoditySources = {
  YAHOO_GLOBAL: "外盘全球",
  THS_FUTURES: "国内期货主连",
  AKSHARE_SPOT: "细分现货",
};
export const basisStatuses = {
  PREMIUM: "现货升水",
  DISCOUNT: "现货贴水",
  FLAT: "平水",
  UNKNOWN: "暂缺",
};
export const eventTiers = {
  S: "S 级重磅",
  A: "A 级重点",
  B: "B 级关注",
};
export const eventSources = {
  THS_FLASH: "同花顺快讯",
  THS_TOPIC: "同花顺热门专题",
  THS_ANOMALY: "同花顺异动解读",
  SEC_8K: "SEC 8-K 公告",
  GLOBAL_RSS: "全球财经 RSS",
  COMMODITY: "商品涨价链",
};
export const positionStages = {
  LOW_LURK: "低位潜伏",
  MILD_START: "温和启动",
  HIGH_SPECULATION: "高位爆炒·防利好兑现",
  UNKNOWN: "暂缺",
};
export const radarSourceKeys = {
  YAHOO: "Yahoo 全球行情",
  SEC_EDGAR: "SEC EDGAR 公告",
  RSS: "全球财经 RSS",
  THS_FUTURES: "同花顺期货公开源",
  AKSHARE: "AKShare 现货与日历",
};
export const radarRunModes = {
  PREMARKET: "盘前全球映射",
  POSTMARKET: "盘后深度风口",
  INTRADAY: "盘中轻巡检",
  FULL: "全量雷达扫描",
};
export const radarPushStatuses: Record<string, string> = {
  ...pushes,
  NOT_PUSHED: "仅网页记录",
  WEB_ONLY: "仅网页展示",
  DAILY_LIMIT_REACHED: "已达每日上限不推送",
  SKIPPED_LIMIT: "已达每日上限不推送",
  OVERHEATED_SKIP: "板块过热不推送",
  PENDING: "待处理",
};

export const labels: Record<string, string> = {
  ...signals,
  ...levels,
  ...temperature,
  ...patterns,
  ...strategyStyles,
  ...pickStyles,
  ...v3StageStatuses,
  ...paperMatchActions,
  ...board,
  ...sources,
  ...pushes,
  ...queues,
  ...cnhDirections,
  ...crowdingStages,
  ...resonanceLevels,
  ...commoditySources,
  ...basisStatuses,
  ...eventTiers,
  ...eventSources,
  ...positionStages,
  ...radarSourceKeys,
  ...radarRunModes,
  TAILWIND: "外围顺风",
  HEADWIND: "外围逆风",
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
  PAUSED: "已暂停",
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
  WARNING: "注意",
  DANGER: "警示",
  INFO: "提示",
  PORTFOLIO: "实盘持仓",
  MARKET: "大盘",
  BRIEF: "定时简报",
  RADAR: "产业雷达",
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
  NOT_PUSHED: "仅网页记录",
  WEB_ONLY: "仅网页展示",
  DAILY_LIMIT_REACHED: "已达每日上限不推送",
  SKIPPED_LIMIT: "已达每日上限不推送",
  OVERHEATED_SKIP: "板块过热不推送",
};

export function cn(k: string = ""): string {
  if (Object.hasOwn(labels, k)) return labels[k];
  if (k.startsWith("RADAR_")) return "产业雷达提醒";
  if (k.startsWith("OPS_")) return "运维提醒";
  if (k.startsWith("BRIEF_")) return "定时简报";
  return "其他";
}

export function queueLabel(k: string): string {
  if (k === "WATCHLIST") return "观察池";
  if (k === "SYSTEM") return "系统";
  if (Object.hasOwn(queues, k)) return queues[k as keyof typeof queues];
  return cn(k);
}

export function macroRegimeLabel(regime?: string | null): string {
  if (regime && Object.hasOwn(macroRegimes, regime))
    return macroRegimes[regime as keyof typeof macroRegimes];
  return "外围中性";
}

export function radarPushLabel(status?: string | null): string {
  if (!status) return "仅网页记录";
  if (Object.hasOwn(radarPushStatuses, status))
    return radarPushStatuses[status];
  return /[\u4e00-\u9fa5]/.test(status) ? status : cn(status);
}

export const tone = (x: unknown) =>
  Number(x) > 0 ? "up" : Number(x) < 0 ? "down" : "muted";

export const signed = (x: unknown, unit = "") =>
  x == null || x === "" ? "—" : (Number(x) > 0 ? "+" : "") + x + unit;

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

export function badgeTagType(
  toneValue?: string,
): "success" | "warning" | "error" | "info" | "default" {
  switch (toneValue) {
    case "POSITIVE":
      return "success";
    case "WARNING":
      return "warning";
    case "DANGER":
      return "error";
    case "INFO":
      return "info";
    default:
      return "default";
  }
}

export function crowdingTagType(
  stage?: string,
): "success" | "warning" | "error" | "info" | "default" {
  switch (stage) {
    case "LURKING":
      return "success";
    case "MAIN_DIVERGENCE":
      return "warning";
    case "OVERHEATED":
      return "error";
    default:
      return "default";
  }
}

export function resonanceTagType(
  level?: string,
): "success" | "warning" | "error" | "info" | "default" {
  switch (level) {
    case "STRONG_RESONANCE":
      return "error";
    case "PRICE_WATCH":
      return "warning";
    case "DESTOCK_LURK":
      return "success";
    case "DROP_WARN":
      return "info";
    default:
      return "default";
  }
}

export function strategyStyleLabel(style?: string | null): string {
  if (style && Object.hasOwn(strategyStyles, style))
    return strategyStyles[style as keyof typeof strategyStyles];
  return "均衡波段";
}

export function pickStyleLabel(style?: string | null): string {
  if (style && Object.hasOwn(pickStyles, style))
    return pickStyles[style as keyof typeof pickStyles];
  if (style === "PULLBACK") return "低位潜伏";
  return "观察中";
}

export function pickStyleTagType(
  style?: string | null,
): "success" | "warning" | "error" | "info" | "default" {
  if (style === "LURK" || style === "PULLBACK") return "success";
  if (style === "BREAKOUT") return "warning";
  return "default";
}

export function stageStatusLabel(status?: string | null): string {
  if (status && Object.hasOwn(v3StageStatuses, status))
    return v3StageStatuses[status as keyof typeof v3StageStatuses];
  return status ? cn(status) : "仅自选观察";
}

export function stageStatusTagType(
  status?: string | null,
): "success" | "warning" | "error" | "info" | "default" {
  switch (status) {
    case "FINAL_SELECTED":
      return "success";
    case "VETOED":
      return "error";
    case "SECTOR_CAP_REPLACED":
      return "info";
    case "LOW_RR":
      return "warning";
    default:
      return "default";
  }
}

export function paperMatchActionLabel(action?: string | null): string {
  if (action && Object.hasOwn(paperMatchActions, action))
    return paperMatchActions[action as keyof typeof paperMatchActions];
  return action ? cn(action) : "其他";
}

export function paperMatchActionTagType(
  action?: string | null,
): "success" | "warning" | "error" | "info" | "default" {
  switch (action) {
    case "FILLED":
      return "success";
    case "SKIPPED_GAP_TOO_HIGH":
      return "warning";
    case "SKIPPED_LIMIT_UP":
    case "SKIPPED_RED_CAP":
      return "error";
    case "SKIPPED_NO_CASH":
      return "info";
    default:
      return "default";
  }
}

export function tempTagType(
  level?: string | null,
): "success" | "warning" | "error" | "default" {
  if (level === "GREEN") return "success";
  if (level === "RED") return "error";
  if (level === "YELLOW") return "warning";
  return "default";
}

export function formatBoardsBadge(boards?: string[] | null): string {
  if (!boards?.length) return "仅沪深主板 60/00 · 每日精选 100% 可买";
  if (boards.length === 1 && boards[0] === "MAIN")
    return "仅沪深主板 60/00 · 每日精选 100% 可买";
  return `已开 ${boards.map((b) => cn(b)).join(" / ")} · 每日精选 100% 可买`;
}

export function formatRunDuration(
  startedAt?: string | null,
  finishedAt?: string | null,
): string {
  if (!startedAt || !finishedAt) return "";
  const parse = (raw: string) => {
    const iso = raw.replace(" ", "T");
    return Date.parse(/(Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : iso + "+08:00");
  };
  const start = parse(startedAt);
  const end = parse(finishedAt);
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) return "";
  const totalSec = Math.max(1, Math.round((end - start) / 1000));
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  return mins > 0 ? `${mins}分${secs}秒` : `${secs}秒`;
}
