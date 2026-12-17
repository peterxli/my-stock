// Generated from OpenAPI v1.0.3 by generate.mjs
export type ErrorFieldDetail = { field: string; message: string };
export type ErrorResponse = {
  code: string;
  message: string;
  requestId: string;
  data: { fieldErrors?: ErrorFieldDetail[] } | null;
};
export type EmptyOkResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: object | null;
};
export type BoardCode = "MAIN" | "CHINEXT" | "STAR" | "BSE";
export type TemperatureLevel = "GREEN" | "YELLOW" | "RED";
export type QuoteSourceState = "PRIMARY_THS" | "FALLBACK_AKSHARE" | "BOTH_DOWN";
export type CandidateSource = "SYSTEM" | "WATCHLIST" | "BOTH";
export type PatternType = "PULLBACK" | "BREAKOUT" | "WATCHING";
export type CandidateTier =
  "TOP_PICK" | "NEAR_MISS" | "WATCHLIST_ONLY" | "FILTERED_L3";
export type AlertLevel = "RED" | "ORANGE" | "GREEN" | "BLUE";
export type PushStatus =
  "DELIVERED" | "SUPPRESSED" | "MUTED" | "FAILED" | "SKIPPED_NO_WEBHOOK";
export type TradeSide = "BUY" | "SELL";
export type BacktestMode = "FAST_DISCIPLINE" | "FULL_KRONOS_AI";
export type BacktestStatus = "PENDING" | "RUNNING" | "SUCCESS" | "FAILED";
export type HealthDto = {
  status: "UP" | "DEGRADED";
  version: string;
  sqliteStatus: "UP" | "DOWN";
  duckdbStatus: "UP" | "DOWN";
  residentMemoryMb: number;
  kronosDevice: "mps" | "cpu";
  launchdAutoStart: boolean;
  latestDailySyncAt: string | null;
  quoteSourceState: QuoteSourceState;
  llmStatus: "OK" | "DEGRADED_TEMPLATE" | "UNCONFIGURED";
};
export type HealthApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: HealthDto;
};
export type TemperatureDto = {
  tradeDate: string;
  snapshotPhase: "EOD" | "INTRADAY";
  level: TemperatureLevel;
  levelLabel: string;
  suggestedPosMin: number;
  suggestedPosMax: number;
  shClose: string;
  shMa20: string;
  shChangePct: string;
  hs300Close: string;
  hs300Ma20: string;
  hs300ChangePct: string;
  upCount: number;
  downCount: number;
  upRatioPct: string;
  limitUpCount: number;
  limitDownCount: number;
  totalTurnover: string;
  turnoverVs5dPct: string;
  plainSummary: string;
};
export type SentinelStatusDto = {
  marketPhase: "TRADING" | "CLOSED_NON_TRADING_DAY" | "CLOSED_OFF_HOURS";
  isPaused: boolean;
  statusText: string;
  lastPollAt: string | null;
  nextSessionAt: string | null;
  quoteSourceState: QuoteSourceState;
  quoteSourceLabel: string;
  llmStatus: "OK" | "DEGRADED_TEMPLATE" | "UNCONFIGURED";
  portfolioCount: number;
  watchlistCount: number;
  mutedCodesToday: string[];
};
export type SentinelStatusApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: SentinelStatusDto;
};
export type SentinelControlRequest = {
  action: "PAUSE" | "RESUME" | "POLL_NOW";
};
export type PortfolioPositionDto = {
  code: string;
  thscode: string;
  name: string;
  board: BoardCode;
  totalShares: number;
  sellableShares: number;
  frozenShares: number;
  avgCostInclFee: string;
  latestPrice: string | null;
  dayChangePct: string | null;
  marketValue: string;
  unrealizedPnl: string;
  unrealizedPnlPct: string;
  stopLossPrice: string;
  targetProfitPrice: string;
  trailingActivated: boolean;
  trailingHighPrice?: string | null;
  trailingStopPrice?: string | null;
  trailingEnabled: boolean;
  holdingTradingDays: number;
  nearStopLossWarning: boolean;
};
export type PortfolioPositionApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: PortfolioPositionDto;
};
export type CandidateDto = {
  id: number;
  tradeDate: string;
  code: string;
  thscode: string;
  name: string;
  board: BoardCode;
  sectorName: string;
  source: CandidateSource;
  patternType: PatternType;
  tier: CandidateTier;
  boardAllowed: boolean;
  latestClose: string;
  buyLow?: string | null;
  buyHigh?: string | null;
  buyMid?: string | null;
  stopLossPrice?: string | null;
  stopLossPct?: string | null;
  targetPrice?: string | null;
  targetGainPct?: string | null;
  rrRatio?: string | null;
  suggestedShares: number;
  suggestedAmount: string;
  capitalInsufficient: boolean;
  kronosStatus: "OK" | "UNAVAILABLE" | "SKIPPED";
  summarySource: "LLM" | "RULE_TEMPLATE";
  plainWhyFocus: string;
  plainRiskTips: string;
  plainTomorrowPlan: string;
  intradayWatchEnabled: boolean;
  removedFromToday: boolean;
};
export type CandidateApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: CandidateDto;
};
export type DashboardDto = {
  temperature: TemperatureDto | null;
  sentinel: SentinelStatusDto;
  positions: PortfolioPositionDto[];
  topCandidates: CandidateDto[];
  nearMissCount: number;
  candidateEmptyReason:
    "MARKET_RED" | "NO_QUALIFIED_STOCK" | "NOT_RUN_YET" | null | null;
};
export type DashboardApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: DashboardDto;
};
export type QuoteRefreshApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: {
    updatedCount: number;
    quoteSourceState: QuoteSourceState;
    refreshedAt: string;
  };
};
export type TriggerFunnelRequest = {
  syncMarketData?: boolean;
  tradeDate?: string | null;
};
export type FunnelRunDto = {
  id: number;
  tradeDate: string;
  triggerType: "SCHEDULED" | "MANUAL" | "WAKE_CATCHUP";
  status: "RUNNING" | "SUCCESS" | "PARTIAL" | "FAILED";
  temperatureLevel: TemperatureLevel;
  activeBoards: BoardCode[];
  n0Universe: number;
  n1AfterL1: number;
  n2AfterL2: number;
  n3AfterKronos: number;
  n4FinalTop: number;
  kronosDevice: string;
  llmDegraded: boolean;
  durationSec: number;
  errorMessage?: string | null;
  startedAt: string;
  finishedAt?: string | null;
};
export type FunnelRunApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: FunnelRunDto;
};
export type LatestFunnelRunApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: FunnelRunDto | null;
};
export type CandidatePageDto = {
  items: CandidateDto[];
  total: number;
  page: number;
  pageSize: number;
  availableSectors: string[];
};
export type CandidatePageApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: CandidatePageDto;
};
export type CandidateWatchToggleRequest = {
  intradayWatchEnabled?: boolean;
  removedFromToday?: boolean;
};
export type L1CheckRuleItem = {
  ruleKey: string;
  label: string;
  passed: boolean;
  detail: string;
};
export type L1CheckDetailDto = {
  code: string;
  thscode: string;
  name: string;
  board: BoardCode;
  overallPassed: boolean;
  rules: L1CheckRuleItem[];
};
export type L1CheckDetailApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: L1CheckDetailDto;
};
export type StockSearchItemDto = {
  code: string;
  thscode: string;
  name: string;
  board: BoardCode;
  boardAllowed: boolean;
  latestPrice?: string | null;
};
export type StockSearchApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: StockSearchItemDto[];
};
export type DailyBarDto = {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  turnover: number;
  ma5?: number | null;
  ma10?: number | null;
  ma20?: number | null;
  ma60?: number | null;
};
export type KronosPointDto = {
  date: string;
  medianClose: number;
  upperBand: number;
  lowerBand: number;
};
export type StockNewsItemDto = {
  id: string;
  publishedAt: string;
  title: string;
  sentiment: "POSITIVE" | "NEUTRAL" | "NEGATIVE";
  plainInterpretation: string;
};
export type StockDetailDto = {
  code: string;
  thscode: string;
  name: string;
  board: BoardCode;
  boardAllowed: boolean;
  sectorName: string;
  latestPrice: string | null;
  dayChangePct: string | null;
  buyLow?: string | null;
  buyHigh?: string | null;
  stopLossPrice?: string | null;
  targetPrice?: string | null;
  rrRatio?: string | null;
  bars: DailyBarDto[];
  kronosPoints: KronosPointDto[];
  kronosStatus: "OK" | "UNAVAILABLE" | "SKIPPED";
  l1Checks: L1CheckRuleItem[];
  valuationSummary: string;
  summarySource: "LLM" | "RULE_TEMPLATE";
  plainWhyFocus: string;
  plainRiskTips: string;
  plainTomorrowPlan: string;
  newsList: StockNewsItemDto[];
};
export type StockDetailApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: StockDetailDto;
};
export type WatchlistItemDto = {
  id: number;
  code: string;
  thscode: string;
  name: string;
  board: BoardCode;
  boardAllowed: boolean;
  latestPrice?: string | null;
  customBuyLow?: string | null;
  customBuyHigh?: string | null;
  customStopLoss?: string | null;
  customTargetPrice?: string | null;
  latestRrRatio?: string | null;
  intradayWatchEnabled: boolean;
  notes: string;
  createdAt: string;
};
export type WatchlistItemApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: WatchlistItemDto;
};
export type WatchlistPageDto = {
  items: WatchlistItemDto[];
  total: number;
  page: number;
  pageSize: number;
};
export type WatchlistPageApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: WatchlistPageDto;
};
export type WatchlistCreateRequest = {
  code: string;
  customBuyLow?: string | null;
  customBuyHigh?: string | null;
  customStopLoss?: string | null;
  customTargetPrice?: string | null;
  intradayWatchEnabled?: boolean;
  notes?: string;
};
export type WatchlistUpdateRequest = {
  customBuyLow?: string | null;
  customBuyHigh?: string | null;
  customStopLoss?: string | null;
  customTargetPrice?: string | null;
  intradayWatchEnabled?: boolean;
  notes?: string;
};
export type AlertItemDto = {
  id: number;
  tradeDate: string;
  triggeredAt: string;
  level: AlertLevel;
  queueType: "PORTFOLIO" | "WATCHLIST" | "MARKET" | "BRIEF" | "SYSTEM";
  code?: string | null;
  name?: string | null;
  signalType: string;
  triggerPrice?: string | null;
  referencePrice?: string | null;
  t1SellableShares?: number | null;
  t1FrozenShares?: number | null;
  title: string;
  plainAdvice: string;
  markdownPayload: string;
  pushStatus: PushStatus;
  retryCount: number;
  errorDetail?: string | null;
};
export type AlertItemApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: AlertItemDto;
};
export type AlertPageDto = {
  items: AlertItemDto[];
  total: number;
  page: number;
  pageSize: number;
};
export type AlertPageApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: AlertPageDto;
};
export type DailyMuteRequest = { muted: boolean };
export type PortfolioOverviewDto = {
  totalCapital: string;
  totalMarketValue: string;
  availableCash: string;
  totalUnrealizedPnl: string;
  totalUnrealizedPnlPct: string;
  totalRealizedNetPnl: string;
  positionRatioPct: string;
  suggestedPosMaxPct: number | null;
  overPositionWarning: boolean;
  positions: PortfolioPositionDto[];
};
export type PortfolioOverviewApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: PortfolioOverviewDto;
};
export type PortfolioTradeDto = {
  id: number;
  code: string;
  thscode: string;
  name: string;
  board: BoardCode;
  side: TradeSide;
  tradeDate: string;
  price: string;
  shares: number;
  grossAmount: string;
  commission: string;
  transferFee: string;
  stampDuty: string;
  totalFee: string;
  realizedNetPnl?: string | null;
  stopLossPrice?: string | null;
  targetProfitPrice?: string | null;
  note: string;
  createdAt: string;
};
export type PortfolioTradePageDto = {
  items: PortfolioTradeDto[];
  total: number;
  page: number;
  pageSize: number;
};
export type PortfolioTradePageApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: PortfolioTradePageDto;
};
export type PortfolioTradeCreateRequest = {
  side: TradeSide;
  code: string;
  tradeDate: string;
  price: string;
  shares: number;
  totalFeeOverride?: string | null;
  stopLossPrice?: string | null;
  targetProfitPrice?: string | null;
  allowLowerStopLoss?: boolean;
  note?: string;
};
export type PortfolioTradeCreateApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: { trade: PortfolioTradeDto; overview: PortfolioOverviewDto };
};
export type PositionDisciplineUpdateRequest = {
  stopLossPrice?: string;
  targetProfitPrice?: string;
  trailingEnabled?: boolean;
};
export type FeePreviewRequest = {
  side: TradeSide;
  price: string;
  shares: number;
};
export type FeePreviewApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: {
    grossAmount: string;
    commission: string;
    transferFee: string;
    stampDuty: string;
    totalFee: string;
  };
};
export type NavComparePointDto = {
  date: string;
  paperReturnPct: number;
  realReturnPct: number;
  hs300ReturnPct?: number | null;
};
export type PaperPositionDto = {
  code: string;
  thscode: string;
  name: string;
  totalShares: number;
  buyDate: string;
  avgCostInclFee: string;
  latestPrice?: string | null;
  unrealizedPnlPct?: string | null;
  stopLossPrice: string;
  targetProfitPrice: string;
  trailingActivated: boolean;
  trailingStopPrice?: string | null;
  pendingLimitDownSell: boolean;
};
export type PaperOverviewDto = {
  initialCapital: string;
  cashBalance: string;
  totalAssets: string;
  totalReturnPct: string;
  winRatePct?: string | null;
  profitLossRatio?: string | null;
  maxDrawdownPct?: string | null;
  totalClosedTrades: number;
  positions: PaperPositionDto[];
  navCurve: NavComparePointDto[];
};
export type PaperOverviewApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: PaperOverviewDto;
};
export type PaperTradeDto = {
  id: number;
  code: string;
  name: string;
  side: TradeSide;
  matchMode: "INTRADAY_LIVE" | "EOD_BACKFILL" | "LIMIT_DOWN_NEXT_OPEN";
  triggerReason: string;
  tradeDate: string;
  price: string;
  shares: number;
  grossAmount: string;
  totalFee: string;
  realizedNetPnl?: string | null;
  returnPct?: string | null;
};
export type PaperTradePageDto = {
  items: PaperTradeDto[];
  total: number;
  page: number;
  pageSize: number;
};
export type PaperTradePageApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: PaperTradePageDto;
};
export type ConfirmActionRequest = { confirmed: true };
export type BacktestCreateRequest = {
  mode: BacktestMode;
  startDate: string;
  endDate: string;
  initialCapital?: string;
  boards?: BoardCode[];
  maxSinglePositionPct?: string;
  stopLossPct?: string;
  trailingActivatePct?: string;
  trailingDrawdownPct?: string;
  timeStopTradingDays?: number;
  enableTemperatureGate?: boolean;
};
export type BacktestCurvePointDto = {
  date: string;
  strategyNav: number;
  hs300Nav?: number | null;
  drawdownPct: number;
};
export type BacktestRunDto = {
  id: number;
  mode: BacktestMode;
  status: BacktestStatus;
  progressPct: number;
  estimatedRemainSec?: number | null;
  startDate: string;
  endDate: string;
  totalReturnPct?: string | null;
  annualReturnPct?: string | null;
  winRatePct?: string | null;
  profitLossRatio?: string | null;
  maxDrawdownPct?: string | null;
  totalTrades: number;
  equityCurve: BacktestCurvePointDto[];
  errorMessage?: string | null;
  startedAt: string;
  finishedAt?: string | null;
};
export type BacktestRunApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: BacktestRunDto;
};
export type BacktestRunPageDto = {
  items: BacktestRunDto[];
  total: number;
  page: number;
  pageSize: number;
};
export type BacktestRunPageApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: BacktestRunPageDto;
};
export type BacktestTradeDto = {
  id: number;
  code: string;
  name: string;
  buyDate: string;
  buyPrice: string;
  sellDate: string;
  sellPrice: string;
  shares: number;
  sellReason: string;
  totalFee: string;
  netPnl: string;
  returnPct: string;
};
export type BacktestTradePageDto = {
  items: BacktestTradeDto[];
  total: number;
  page: number;
  pageSize: number;
};
export type BacktestTradePageApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: BacktestTradePageDto;
};
export type SecretMaskedDto = { configured: boolean; maskedPreview: string };
export type SettingsDto = {
  totalCapital: string;
  maxSinglePositionPct: string;
  boardMainEnabled: boolean;
  boardChinextEnabled: boolean;
  boardStarEnabled: boolean;
  boardBseEnabled: boolean;
  defaultStopLossPct: string;
  minRrRatio: string;
  trailingActivatePct: string;
  trailingDrawdownPct: string;
  timeStopTradingDays: number;
  timeStopMinPnlPct: string;
  timeStopMaxPnlPct: string;
  commissionRate: string;
  minCommission: string;
  transferFeeRate: string;
  stampDutyRate: string;
  tempMaPeriod: number;
  tempRedDropPct: string;
  tempIntradayRedDropPct: string;
  tempRedLimitDownCount: number;
  tempRedUpRatioPct: string;
  tempGreenUpRatioPct: string;
  tempGreenTurnoverRatio: string;
  minAvgTurnover20d: string;
  minListingDays: number;
  portfolioPollIntervalSec: number;
  watchlistPollIntervalSec: number;
  kronosModelTier: "mini" | "small" | "base";
  kronosPredDays: number;
  thsApiKey: SecretMaskedDto;
  llmBaseUrl: string;
  llmApiKey: SecretMaskedDto;
  llmModelName: string;
  llmTimeoutSec: number;
  dingtalkWebhookUrl: string;
  dingtalkSecret: SecretMaskedDto;
  intranetBaseUrl: string;
  briefPremarketEnabled: boolean;
  briefPremarketTime: string;
  briefCloseEnabled: boolean;
  briefCloseTime: string;
  briefPlanEnabled: boolean;
  briefPlanTime: string;
  backupRetentionDays: number;
  nasBackupDir: string;
};
export type SettingsUpdateRequest = {
  totalCapital?: string;
  maxSinglePositionPct?: string;
  boardMainEnabled?: boolean;
  boardChinextEnabled?: boolean;
  boardStarEnabled?: boolean;
  boardBseEnabled?: boolean;
  defaultStopLossPct?: string;
  minRrRatio?: string;
  trailingActivatePct?: string;
  trailingDrawdownPct?: string;
  timeStopTradingDays?: number;
  timeStopMinPnlPct?: string;
  timeStopMaxPnlPct?: string;
  commissionRate?: string;
  minCommission?: string;
  transferFeeRate?: string;
  stampDutyRate?: string;
  tempMaPeriod?: number;
  tempRedDropPct?: string;
  tempIntradayRedDropPct?: string;
  tempRedLimitDownCount?: number;
  tempRedUpRatioPct?: string;
  tempGreenUpRatioPct?: string;
  tempGreenTurnoverRatio?: string;
  minAvgTurnover20d?: string;
  minListingDays?: number;
  portfolioPollIntervalSec?: number;
  watchlistPollIntervalSec?: number;
  kronosModelTier?: "mini" | "small" | "base";
  kronosPredDays?: number;
  thsApiKeyPlain?: string | null;
  llmBaseUrl?: string;
  llmApiKeyPlain?: string | null;
  llmModelName?: string;
  llmTimeoutSec?: number;
  dingtalkWebhookUrl?: string;
  dingtalkSecretPlain?: string | null;
  intranetBaseUrl?: string;
  briefPremarketEnabled?: boolean;
  briefPremarketTime?: string;
  briefCloseEnabled?: boolean;
  briefCloseTime?: string;
  briefPlanEnabled?: boolean;
  briefPlanTime?: string;
  backupRetentionDays?: number;
  nasBackupDir?: string;
};
export type SettingsApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: SettingsDto;
};
export type TestLlmRequest = {
  llmBaseUrl?: string;
  llmApiKeyPlain?: string | null;
  llmModelName?: string;
  llmTimeoutSec?: number;
};
export type TestDingtalkRequest = {
  dingtalkWebhookUrl?: string;
  dingtalkSecretPlain?: string | null;
  intranetBaseUrl?: string;
};
export type CheckNasPathRequest = { nasBackupDir: string };
export type ConnectivityTestDto = {
  ok: boolean;
  latencyMs: number;
  message: string;
};
export type ConnectivityTestApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: ConnectivityTestDto;
};
export type DatasourceCheckApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: {
    thsOk: boolean;
    thsMessage: string;
    akshareOk: boolean;
    akshareMessage: string;
    latestDailySyncAt: string | null;
  };
};
export type BackupResultDto = {
  localOk: boolean;
  localPath: string;
  nasStatus: "SUCCESS" | "FAILED" | "UNCONFIGURED";
  nasMessage?: string | null;
  executedAt: string;
};
export type BackupResultApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: BackupResultDto;
};
export type SystemJobLogDto = {
  id: number;
  jobName: string;
  tradeDate?: string | null;
  status: "SUCCESS" | "WARN" | "FAILED";
  durationMs: number;
  summary: string;
  localPath?: string | null;
  nasStatus?: string | null;
  createdAt: string;
};
export type SystemJobsApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: { health: HealthDto; jobs: SystemJobLogDto[] };
};
export interface Operations {
  getHealth: { params: {}; result: HealthApiResponse["data"] };
  getDashboard: { params: {}; result: DashboardApiResponse["data"] };
  refreshQuotesNow: { params: {}; result: QuoteRefreshApiResponse["data"] };
  getLatestFunnelRun: {
    params: {};
    result: LatestFunnelRunApiResponse["data"];
  };
  triggerFunnelRun: {
    params: { body?: TriggerFunnelRequest };
    result: FunnelRunApiResponse["data"];
  };
  listScreenerCandidates: {
    params: {
      tradeDate?: string;
      keyword?: string;
      sources?: string;
      patterns?: string;
      sectors?: string;
      tier?: CandidateTier;
      minRrOnly?: boolean;
      page?: number;
      pageSize?: 50 | 200;
    };
    result: CandidatePageApiResponse["data"];
  };
  exportScreenerCandidates: {
    params: {
      tradeDate?: string;
      keyword?: string;
      sources?: string;
      patterns?: string;
      sectors?: string;
      minRrOnly?: boolean;
    };
    result: Blob;
  };
  toggleCandidateWatch: {
    params: { candidateId: number; body: CandidateWatchToggleRequest };
    result: CandidateApiResponse["data"];
  };
  getStockL1Check: {
    params: { code: string; runId?: number };
    result: L1CheckDetailApiResponse["data"];
  };
  searchStocks: {
    params: { q: string; limit?: number };
    result: StockSearchApiResponse["data"];
  };
  getStockDetail: {
    params: { code: string; bars?: 60 | 120 };
    result: StockDetailApiResponse["data"];
  };
  listWatchlist: {
    params: { keyword?: string; page?: number; pageSize?: 50 | 200 };
    result: WatchlistPageApiResponse["data"];
  };
  addWatchlistItem: {
    params: { body: WatchlistCreateRequest };
    result: WatchlistItemApiResponse["data"];
  };
  updateWatchlistItem: {
    params: { code: string; body: WatchlistUpdateRequest };
    result: WatchlistItemApiResponse["data"];
  };
  deleteWatchlistItem: {
    params: { code: string };
    result: EmptyOkResponse["data"];
  };
  getSentinelStatus: { params: {}; result: SentinelStatusApiResponse["data"] };
  controlSentinel: {
    params: { body: SentinelControlRequest };
    result: SentinelStatusApiResponse["data"];
  };
  listAlerts: {
    params: {
      startDate?: string;
      endDate?: string;
      keyword?: string;
      levels?: string;
      signalTypes?: string;
      pushStatuses?: string;
      page?: number;
      pageSize?: 50 | 200;
    };
    result: AlertPageApiResponse["data"];
  };
  exportAlerts: {
    params: {
      startDate?: string;
      endDate?: string;
      keyword?: string;
      levels?: string;
      signalTypes?: string;
      pushStatuses?: string;
    };
    result: Blob;
  };
  resendAlert: {
    params: { alertId: number };
    result: AlertItemApiResponse["data"];
  };
  setDailyMute: {
    params: { code: string; body: DailyMuteRequest };
    result: EmptyOkResponse["data"];
  };
  getPortfolioOverview: {
    params: {};
    result: PortfolioOverviewApiResponse["data"];
  };
  listPortfolioTrades: {
    params: {
      code?: string;
      startDate?: string;
      endDate?: string;
      pnlFilter?: "ALL" | "PROFIT" | "LOSS";
      page?: number;
      pageSize?: 50 | 200;
    };
    result: PortfolioTradePageApiResponse["data"];
  };
  createPortfolioTrade: {
    params: { body: PortfolioTradeCreateRequest };
    result: PortfolioTradeCreateApiResponse["data"];
  };
  exportPortfolioTrades: {
    params: {
      code?: string;
      startDate?: string;
      endDate?: string;
      pnlFilter?: "ALL" | "PROFIT" | "LOSS";
    };
    result: Blob;
  };
  deletePortfolioTrade: {
    params: { tradeId: number };
    result: PortfolioOverviewApiResponse["data"];
  };
  updatePositionDiscipline: {
    params: { code: string; body: PositionDisciplineUpdateRequest };
    result: PortfolioPositionApiResponse["data"];
  };
  previewTradeFee: {
    params: { body: FeePreviewRequest };
    result: FeePreviewApiResponse["data"];
  };
  getPaperOverview: { params: {}; result: PaperOverviewApiResponse["data"] };
  listPaperTrades: {
    params: { page?: number; pageSize?: 50 | 200 };
    result: PaperTradePageApiResponse["data"];
  };
  resetPaperAccount: {
    params: { body: ConfirmActionRequest };
    result: PaperOverviewApiResponse["data"];
  };
  listBacktests: {
    params: { page?: number; pageSize?: 50 | 200 };
    result: BacktestRunPageApiResponse["data"];
  };
  createBacktest: {
    params: { body: BacktestCreateRequest };
    result: BacktestRunApiResponse["data"];
  };
  getBacktestDetail: {
    params: { runId: number };
    result: BacktestRunApiResponse["data"];
  };
  listBacktestTrades: {
    params: {
      runId: number;
      pnlFilter?: "ALL" | "PROFIT" | "LOSS";
      page?: number;
      pageSize?: 50 | 200;
    };
    result: BacktestTradePageApiResponse["data"];
  };
  exportBacktestTrades: {
    params: { runId: number; pnlFilter?: "ALL" | "PROFIT" | "LOSS" };
    result: Blob;
  };
  getSettings: { params: {}; result: SettingsApiResponse["data"] };
  updateSettings: {
    params: { body: SettingsUpdateRequest };
    result: SettingsApiResponse["data"];
  };
  resetThresholdDefaults: { params: {}; result: SettingsApiResponse["data"] };
  testDatasource: { params: {}; result: DatasourceCheckApiResponse["data"] };
  testLlm: {
    params: { body?: TestLlmRequest };
    result: ConnectivityTestApiResponse["data"];
  };
  testDingtalk: {
    params: { body?: TestDingtalkRequest };
    result: ConnectivityTestApiResponse["data"];
  };
  checkNasPath: {
    params: { body: CheckNasPathRequest };
    result: ConnectivityTestApiResponse["data"];
  };
  triggerBackupNow: { params: {}; result: BackupResultApiResponse["data"] };
  listSystemJobs: {
    params: { days?: number };
    result: SystemJobsApiResponse["data"];
  };
}
export const routes = {
  getHealth: ["GET", "/health"],
  getDashboard: ["GET", "/dashboard"],
  refreshQuotesNow: ["POST", "/dashboard/refresh-quotes"],
  getLatestFunnelRun: ["GET", "/screener/runs/latest"],
  triggerFunnelRun: ["POST", "/screener/runs/trigger"],
  listScreenerCandidates: ["GET", "/screener/candidates"],
  exportScreenerCandidates: ["GET", "/screener/candidates/export"],
  toggleCandidateWatch: [
    "PATCH",
    "/screener/candidates/{candidateId}/watch-toggle",
  ],
  getStockL1Check: ["GET", "/screener/l1-checks/{code}"],
  searchStocks: ["GET", "/stocks/search"],
  getStockDetail: ["GET", "/stocks/{code}/detail"],
  listWatchlist: ["GET", "/watchlist"],
  addWatchlistItem: ["POST", "/watchlist"],
  updateWatchlistItem: ["PUT", "/watchlist/{code}"],
  deleteWatchlistItem: ["DELETE", "/watchlist/{code}"],
  getSentinelStatus: ["GET", "/sentinel/status"],
  controlSentinel: ["POST", "/sentinel/control"],
  listAlerts: ["GET", "/alerts"],
  exportAlerts: ["GET", "/alerts/export"],
  resendAlert: ["POST", "/alerts/{alertId}/resend"],
  setDailyMute: ["PUT", "/alerts/mutes/{code}"],
  getPortfolioOverview: ["GET", "/portfolio/overview"],
  listPortfolioTrades: ["GET", "/portfolio/trades"],
  createPortfolioTrade: ["POST", "/portfolio/trades"],
  exportPortfolioTrades: ["GET", "/portfolio/trades/export"],
  deletePortfolioTrade: ["DELETE", "/portfolio/trades/{tradeId}"],
  updatePositionDiscipline: ["PATCH", "/portfolio/positions/{code}/discipline"],
  previewTradeFee: ["POST", "/portfolio/fee-preview"],
  getPaperOverview: ["GET", "/paper/overview"],
  listPaperTrades: ["GET", "/paper/trades"],
  resetPaperAccount: ["POST", "/paper/reset"],
  listBacktests: ["GET", "/backtests"],
  createBacktest: ["POST", "/backtests"],
  getBacktestDetail: ["GET", "/backtests/{runId}"],
  listBacktestTrades: ["GET", "/backtests/{runId}/trades"],
  exportBacktestTrades: ["GET", "/backtests/{runId}/trades/export"],
  getSettings: ["GET", "/settings"],
  updateSettings: ["PUT", "/settings"],
  resetThresholdDefaults: ["POST", "/settings/reset-thresholds"],
  testDatasource: ["POST", "/settings/test-datasource"],
  testLlm: ["POST", "/settings/test-llm"],
  testDingtalk: ["POST", "/settings/test-dingtalk"],
  checkNasPath: ["POST", "/settings/check-nas-path"],
  triggerBackupNow: ["POST", "/system/backups/trigger"],
  listSystemJobs: ["GET", "/system/jobs"],
} as const;
