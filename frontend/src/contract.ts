// Generated from OpenAPI v3.0.0 by generate.mjs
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
  radarBadges?: RadarBadgeDto[];
  upstreamCommodityHint?: string | null;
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
  pickStyle?: PickStyle;
  initialStyle?: PickStyle;
  stageStatus?: V3StageStatus;
  stageReason?: string;
  inWideNet?: boolean;
  passedPreliminary?: boolean;
  sLurk?: number;
  sBreak?: number;
  sTrack?: number;
  sKronos?: number;
  sAi?: number | null;
  sFinal?: number;
  kronosP20?: string | null;
  kronosP50?: string | null;
  kronosP80?: string | null;
  techSupportPrice?: string | null;
  stopAnchorSource?: string;
  targetFormulaNote?: string;
  sectorCrowdingStage?: string;
  catalystMatched?: boolean;
  catalystSummary?: string;
  preliminaryReason?: string;
  aiVeto?: boolean;
  aiVetoReason?: string;
  aiCoreLogic?: string;
  aiRiskAudit?: string;
  noticeTitles?: string[];
  noticeMissing?: boolean;
  redTrialMode?: boolean;
  positionScalePct?: number;
  scoreBreakdown?: object;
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
  globalMacro?: RadarMacroSummaryDto | null;
  activeStyle?: StrategyStyle;
  redTrialBanner?: string | null;
  latestRunSummary?: V3DashboardRunSummaryDto | null;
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
  strategyStyle?: StrategyStyle;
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
  engineVersion?: string;
  activeStyle?: StrategyStyle;
  n1BoardSafe?: number;
  n2WideNet?: number;
  n3Preliminary?: number;
  n4FinalSelected?: number;
  llmCallsUsed?: number;
  llmCallsBudget?: number;
  llmDegradedReason?: string;
  vetoCount?: number;
  sectorCapReplacedCount?: number;
  hallucinationDroppedCount?: number;
  recalculatedAt?: string | null;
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
  pickStyle?: PickStyle;
  initialStyle?: PickStyle;
  stageStatus?: V3StageStatus;
  stageReason?: string;
  inWideNet?: boolean;
  passedPreliminary?: boolean;
  sLurk?: number;
  sBreak?: number;
  sTrack?: number;
  sKronos?: number;
  sAi?: number | null;
  sFinal?: number;
  kronosP20?: string | null;
  kronosP50?: string | null;
  kronosP80?: string | null;
  techSupportPrice?: string | null;
  stopAnchorSource?: string;
  targetFormulaNote?: string;
  sectorCrowdingStage?: string;
  catalystMatched?: boolean;
  catalystSummary?: string;
  preliminaryReason?: string;
  aiVeto?: boolean;
  aiVetoReason?: string;
  aiCoreLogic?: string;
  aiRiskAudit?: string;
  noticeTitles?: string[];
  noticeMissing?: boolean;
  redTrialMode?: boolean;
  positionScalePct?: number;
  scoreBreakdown?: object;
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
  pickStyle?: PickStyle;
  stopAnchorSource?: string;
  targetFormulaNote?: string;
  kronosP20?: string | null;
  kronosP50?: string | null;
  kronosP80?: string | null;
  techSupportPrice?: string | null;
  aiCommitteeArchive?: AiCommitteeArchiveDto | null;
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
  queueType:
    "PORTFOLIO" | "WATCHLIST" | "MARKET" | "BRIEF" | "SYSTEM" | "RADAR";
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
  pickStyle?: PickStyle;
  entryTempLevel?: TemperatureLevel;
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
  styleStats?: DualStyleStatsDto | null;
  recentMatchLogs?: PaperMatchLogDto[];
  showV3ResetHint?: boolean;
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
  pickStyle?: PickStyle;
  entryTempLevel?: TemperatureLevel;
  stopLossPrice?: string | null;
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
  strategyStyle?: StrategyStyle;
  stopCorridorMinPct?: string;
  stopCorridorMaxPct?: string;
  enableRedTrial?: boolean;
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
  strategyStyle?: StrategyStyle;
  styleStats?: DualStyleStatsDto | null;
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
  pickStyle?: PickStyle;
  entryTempLevel?: TemperatureLevel;
  stopLossPrice?: string | null;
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
export type RadarBadgeDto = {
  key: string;
  label: string;
  tone: "POSITIVE" | "WARNING" | "DANGER" | "INFO" | "NEUTRAL";
  detail?: string | null;
};
export type RadarUsTechBenchmarkDto = {
  symbol: string;
  name: string;
  latestPrice?: string | null;
  changePct: string | null;
  highlight: boolean;
  mappedSectors: string[];
  updatedAt?: string | null;
};
export type RadarMacroSummaryDto = {
  tradeDate: string;
  capturedAt: string;
  regime: "TAILWIND" | "NEUTRAL" | "HEADWIND";
  regimeLabel: string;
  totalScore: number;
  cnhRate?: string | null;
  cnhChangePct?: string | null;
  cnhDirection: "APPRECIATION" | "DEPRECIATION" | "FLAT" | "UNKNOWN";
  cnhDirectionLabel: string;
  tnxYield?: string | null;
  tnxChangeBp?: string | null;
  dxyValue?: string | null;
  dxyChangePct?: string | null;
  hxcChangePct?: string | null;
  hstechChangePct?: string | null;
  soxChangePct?: string | null;
  usMarketClosed: boolean;
  plainSummary: string;
  usTechBenchmarks: RadarUsTechBenchmarkDto[];
  sourceNotes: string[];
};
export type RadarSourceHealthDto = {
  sourceKey: string;
  displayName: string;
  status: "UP" | "DEGRADED" | "PAUSED";
  lastOkAt?: string | null;
  lastErrorAt?: string | null;
  consecutiveFailures: number;
  latencyMs?: number | null;
  message: string;
};
export type RadarRunDto = {
  id: number;
  mode: "PREMARKET" | "POSTMARKET" | "INTRADAY" | "FULL";
  status: "RUNNING" | "SUCCESS" | "PARTIAL" | "FAILED";
  rawItemsCount: number;
  filteredItemsCount: number;
  noiseReductionPct: string;
  llmCallsCount: number;
  eventsCreatedCount: number;
  alertsSentCount: number;
  errorMessage?: string | null;
  startedAt: string;
  finishedAt?: string | null;
};
export type RadarRunTriggerRequest = {
  mode?: "PREMARKET" | "POSTMARKET" | "INTRADAY" | "FULL";
  useExternal?: boolean;
};
export type RadarRunApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: RadarRunDto;
};
export type RadarRunNullableApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: RadarRunDto | null;
};
export type RadarSectorCrowdingDto = {
  tradeDate: string;
  sectorCode: string;
  sectorName: string;
  change1dPct?: string | null;
  turnover: string;
  marketTotalTurnover: string;
  turnoverSharePct: string;
  percentile120d?: string | null;
  percentile250d?: string | null;
  activePercentile?: string | null;
  volumeRatio5To20?: string | null;
  historyDays: number;
  crowdingStage: "LURKING" | "MAIN_DIVERGENCE" | "OVERHEATED" | "NEW_CONCEPT";
  crowdingLabel: string;
  catalystCount: number;
};
export type RadarSectorCrowdingListApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: { windowDays: number; items: RadarSectorCrowdingDto[] };
};
export type RadarCommoditySignalDto = {
  id: number;
  tradeDate: string;
  symbol: string;
  name: string;
  marketSource: "YAHOO_GLOBAL" | "THS_FUTURES" | "AKSHARE_SPOT";
  marketSourceLabel: string;
  latestPrice?: string | null;
  unit?: string;
  change1dPct?: string | null;
  change5dPct?: string | null;
  is60dHigh: boolean;
  receipt5dChangePct?: string | null;
  basisValue?: string | null;
  basisStatus: "PREMIUM" | "DISCOUNT" | "FLAT" | "UNKNOWN";
  basisLabel: string;
  resonanceLevel:
    | "STRONG_RESONANCE"
    | "PRICE_WATCH"
    | "DESTOCK_LURK"
    | "NORMAL"
    | "DROP_WARN";
  resonanceLabel: string;
  benefitSectors: string[];
  pressureSectors: string[];
  holdingRelated: boolean;
  dataDelayed: boolean;
  updatedAt: string;
};
export type RadarCommodityPageApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: {
    items: RadarCommoditySignalDto[];
    total: number;
    page: number;
    pageSize: number;
  };
};
export type RadarOverviewApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: {
    macro: RadarMacroSummaryDto | null;
    topCrowdingSectors: RadarSectorCrowdingDto[];
    strongCommodities: RadarCommoditySignalDto[];
    sourceHealth: RadarSourceHealthDto[];
    latestRun: RadarRunDto | null;
  };
};
export type RadarChainItemDto = {
  segment: string;
  logic: string;
  sectors: string[];
};
export type RadarStockCardDto = {
  rank: number;
  code: string;
  thscode: string;
  name: string;
  board: BoardCode;
  boardAllowed: boolean;
  isBenchmarkLeader: boolean;
  benchmarkNote?: string | null;
  sectorName: string;
  latestClose?: string | null;
  change1dPct?: string | null;
  return10dPct?: string | null;
  rsRatio?: string | null;
  avgTurnover20d?: string | null;
  score: number;
  positionStage: "LOW_LURK" | "MILD_START" | "HIGH_SPECULATION" | "UNKNOWN";
  badges: RadarBadgeDto[];
  riskFolded: boolean;
  foldReasons: string[];
  inWatchlist: boolean;
};
export type RadarEventSummaryDto = {
  id: number;
  tradeDate: string;
  publishedAt: string;
  tier: "S" | "A" | "B";
  sourceType:
    | "THS_FLASH"
    | "THS_TOPIC"
    | "THS_ANOMALY"
    | "SEC_8K"
    | "GLOBAL_RSS"
    | "COMMODITY";
  sourceTypeLabel: string;
  sourceName: string;
  originalTitle: string;
  zhTitle: string;
  sourceUrl?: string | null;
  anchoredSectors: string[];
  crowdingStage: "LURKING" | "MAIN_DIVERGENCE" | "OVERHEATED" | "NEW_CONCEPT";
  crowdingLabel: string;
  holdingRelated: boolean;
  bookmarked: boolean;
  riskFoldedCount: number;
  llmUsed: boolean;
  llmDegraded: boolean;
  pushStatus: string;
};
export type RadarEventDetailDto = {
  id: number;
  tradeDate: string;
  publishedAt: string;
  tier: "S" | "A" | "B";
  sourceType:
    | "THS_FLASH"
    | "THS_TOPIC"
    | "THS_ANOMALY"
    | "SEC_8K"
    | "GLOBAL_RSS"
    | "COMMODITY";
  sourceTypeLabel: string;
  sourceName: string;
  originalTitle: string;
  zhTitle: string;
  originalSnippet: string;
  sourceUrl?: string | null;
  plainEssence: string;
  benefitChain: RadarChainItemDto[];
  pressureChain: RadarChainItemDto[];
  anchoredSectors: string[];
  crowdingStage: "LURKING" | "MAIN_DIVERGENCE" | "OVERHEATED" | "NEW_CONCEPT";
  crowdingLabel: string;
  benchmarkLeaders: RadarStockCardDto[];
  coreCandidates: RadarStockCardDto[];
  riskFoldedCandidates: RadarStockCardDto[];
  riskFoldedCount: number;
  llmUsed: boolean;
  llmDegraded: boolean;
  holdingRelated: boolean;
  bookmarked: boolean;
  pushStatus: string;
};
export type RadarEventPageApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: {
    items: RadarEventSummaryDto[];
    total: number;
    page: number;
    pageSize: number;
  };
};
export type RadarEventDetailApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: RadarEventDetailDto;
};
export type RadarSandboxAnalyzeRequest = {
  inputText: string;
  onlyAllowedBoards?: boolean;
  foldRiskStocks?: boolean;
  forceLocalFallback?: boolean;
};
export type RadarSandboxRecordDto = {
  id: number;
  createdTradeDate: string;
  createdAt: string;
  inputText: string;
  inputPreview: string;
  onlyAllowedBoards: boolean;
  foldRiskStocks: boolean;
  llmUsed: boolean;
  llmDegraded: boolean;
  zhTitle: string;
  plainEssence: string;
  benefitChain: RadarChainItemDto[];
  pressureChain: RadarChainItemDto[];
  anchoredSectors: string[];
  crowdingStage: "LURKING" | "MAIN_DIVERGENCE" | "OVERHEATED" | "NEW_CONCEPT";
  crowdingLabel: string;
  benchmarkLeaders: RadarStockCardDto[];
  coreCandidates: RadarStockCardDto[];
  riskFoldedCandidates: RadarStockCardDto[];
  riskFoldedCount: number;
  top3Stocks: string[];
  ret1dSector?: string | null;
  ret1dTop3?: string | null;
  ret3dSector?: string | null;
  ret3dTop3?: string | null;
  ret5dSector?: string | null;
  ret5dTop3?: string | null;
  ret10dSector?: string | null;
  ret10dTop3?: string | null;
};
export type RadarSandboxDetailApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: RadarSandboxRecordDto;
};
export type RadarSandboxPageApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: {
    items: RadarSandboxRecordDto[];
    total: number;
    page: number;
    pageSize: number;
  };
};
export type RadarQuickAddWatchlistRequest = {
  code: string;
  runKronosNow?: boolean;
  confirmUnallowedBoard?: boolean;
};
export type RadarKronosTaskResultDto = {
  code: string;
  name: string;
  asOfDate?: string | null;
  latestClose?: string | null;
  buyLow?: string | null;
  buyHigh?: string | null;
  stopLossPrice?: string | null;
  targetPrice?: string | null;
  rrRatio?: string | null;
  kronosStatus: "OK" | "UNAVAILABLE" | "SKIPPED";
  deviceUsed: string;
  inferenceMs?: number | null;
  points: KronosPointDto[];
};
export type RadarQuickAddWatchlistApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: {
    code: string;
    name: string;
    board: BoardCode;
    boardAllowed: boolean;
    added: boolean;
    alreadyExists: boolean;
    requiresBoardConfirm: boolean;
    hint: string;
    taskId?: string | null;
    taskStatus?: string | null;
    immediateResult?: RadarKronosTaskResultDto | null;
  };
};
export type RadarKronosTaskApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: {
    taskId: string;
    code: string;
    status: "PENDING" | "RUNNING" | "SUCCESS" | "FAILED";
    result?: RadarKronosTaskResultDto | null;
    errorMessage?: string | null;
    createdAt: string;
    finishedAt?: string | null;
  };
};
export type RadarStockCheckupDto = {
  code: string;
  name: string;
  sectors: string[];
  sectorCrowding?: RadarSectorCrowdingDto | null;
  upstreamCommodities: RadarCommoditySignalDto[];
  usTechMappings: RadarUsTechBenchmarkDto[];
  checkupItems: RadarBadgeDto[];
  badges: RadarBadgeDto[];
  recentEvents: RadarEventSummaryDto[];
  calendarSourceOk: boolean;
  calendarNote?: string | null;
};
export type RadarStockCheckupApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: RadarStockCheckupDto;
};
export type RadarRssSourceDto = {
  id: number;
  name: string;
  url: string;
  category: string;
  isPreset: boolean;
  enabled: boolean;
  consecutiveFailures: number;
  lastOkAt?: string | null;
  lastErrorAt?: string | null;
  lastErrorMsg?: string | null;
};
export type RadarRssCreateRequest = {
  name: string;
  url: string;
  category?: string;
  enabled?: boolean;
};
export type RadarRssUpdateRequest = {
  name?: string;
  url?: string;
  category?: string;
  enabled?: boolean;
};
export type RadarRssItemApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: RadarRssSourceDto;
};
export type RadarSettingsDto = {
  yahooEnabled: boolean;
  secEnabled: boolean;
  secUserAgent: string;
  rssEnabled: boolean;
  akshareEnabled: boolean;
  usTechSymbols: string[];
  premarketBatchTime: string;
  postmarketBatchTime: string;
  intradayIntervalMin: number;
  sTierPushEnabled: boolean;
  sTierDailyLimit: number;
  commodity1dPctThreshold: string;
  commodity5dPctThreshold: string;
  receipt5dDropThreshold: string;
  crowdingOverheatPct: number;
  crowdingWindowDays: 120 | 250;
  highPos10dPct: number;
  highPos20dPct: number;
  unlockRatioThresholdPct: string;
  earningsBlindboxDays: number;
  rssSources: RadarRssSourceDto[];
  sourceHealth: RadarSourceHealthDto[];
};
export type RadarSettingsUpdateRequest = {
  yahooEnabled?: boolean;
  secEnabled?: boolean;
  secUserAgent?: string;
  rssEnabled?: boolean;
  akshareEnabled?: boolean;
  usTechSymbols?: string[];
  premarketBatchTime?: string;
  postmarketBatchTime?: string;
  intradayIntervalMin?: number;
  sTierPushEnabled?: boolean;
  sTierDailyLimit?: number;
  commodity1dPctThreshold?: string;
  commodity5dPctThreshold?: string;
  receipt5dDropThreshold?: string;
  crowdingOverheatPct?: number;
  crowdingWindowDays?: 120 | 250;
  highPos10dPct?: number;
  highPos20dPct?: number;
  unlockRatioThresholdPct?: string;
  earningsBlindboxDays?: number;
};
export type RadarSettingsApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: RadarSettingsDto;
};
export type RadarSourceTestRequest = {
  source: "YAHOO" | "SEC_EDGAR" | "RSS" | "THS_FUTURES" | "AKSHARE";
  rssId?: number | null;
  secUserAgent?: string | null;
};
export type RadarSourceTestApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: {
    ok: boolean;
    latencyMs: number;
    message: string;
    sampleCount: number;
  };
};
export type StrategyStyle = "CONSERVATIVE" | "BALANCED" | "AGGRESSIVE";
export type PickStyle = "LURK" | "BREAKOUT" | "WATCHING";
export type V3StageStatus =
  | "FINAL_SELECTED"
  | "FINAL_ELIMINATED"
  | "VETOED"
  | "PRELIMINARY_ELIMINATED"
  | "LOW_RR"
  | "SECTOR_CAP_REPLACED"
  | "WATCHLIST_ONLY";
export type V3EngineSettingsDto = {
  strategyStyle: StrategyStyle;
  quotaGreen: number;
  quotaYellow: number;
  quotaRed: number;
  redPositionScalePct: number;
  wideNetSize: number;
  stopCorridorMinPct: string;
  stopCorridorMaxPct: string;
  breakoutP80WeightPct: number;
  minRrBalanced: string;
  minRrConservative: string;
  minRrAggressive: string;
  maxLlmCallsPerRun: number;
  maxPerSector: number;
  breakoutGapAbortPct: string;
  updatedAt: string;
};
export type V3EngineSettingsUpdateRequest = {
  strategyStyle?: StrategyStyle;
  quotaGreen?: number;
  quotaYellow?: number;
  quotaRed?: number;
  redPositionScalePct?: number;
  wideNetSize?: number;
  stopCorridorMinPct?: string;
  stopCorridorMaxPct?: string;
  breakoutP80WeightPct?: number;
  minRrBalanced?: string;
  minRrConservative?: string;
  minRrAggressive?: string;
  maxLlmCallsPerRun?: number;
  maxPerSector?: number;
  breakoutGapAbortPct?: string;
};
export type V3EngineSettingsApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: V3EngineSettingsDto;
};
export type StrategyStyleSwitchRequest = {
  strategyStyle: StrategyStyle;
  recalculateNow?: boolean;
};
export type StrategyStyleSwitchDto = {
  strategyStyle: StrategyStyle;
  recalculated: boolean;
  llmCallsUsed: number;
  message: string;
  run?: FunnelRunDto | null;
  topCandidates: CandidateDto[];
};
export type StrategyStyleSwitchApiResponse = {
  code: "OK";
  message: string;
  requestId: string;
  data: StrategyStyleSwitchDto;
};
export type V3DashboardRunSummaryDto = {
  runId: number;
  tradeDate: string;
  activeStyle: StrategyStyle;
  n0Universe: number;
  n1BoardSafe: number;
  n2WideNet: number;
  n3Preliminary: number;
  n4FinalSelected: number;
  llmCallsUsed: number;
  llmDegraded: boolean;
  quotaLabel: string;
};
export type AiCommitteeArchiveDto = {
  runId: number;
  tradeDate: string;
  stageStatus: V3StageStatus;
  stageReason: string;
  initialStyle: PickStyle;
  finalStyle: PickStyle;
  sTrack: number;
  sKronos: number;
  sAi?: number | null;
  sFinal: number;
  aiVeto: boolean;
  aiVetoReason: string;
  aiCoreLogic: string;
  aiRiskAudit: string;
  noticeTitles: string[];
  noticeMissing: boolean;
  preliminaryReason?: string;
  catalystSummary?: string;
};
export type StyleMetricDto = {
  pickStyle: "LURK" | "BREAKOUT";
  totalTrades: number;
  closedTrades: number;
  winRatePct?: string | null;
  profitLossRatio?: string | null;
  netPnl: string;
  avgReturnPct?: string | null;
};
export type DualStyleStatsDto = {
  lurk: StyleMetricDto;
  breakout: StyleMetricDto;
};
export type PaperMatchLogDto = {
  id: number;
  tradeDate: string;
  code: string;
  name: string;
  pickStyle: "LURK" | "BREAKOUT";
  action:
    | "FILLED"
    | "SKIPPED_GAP_TOO_HIGH"
    | "SKIPPED_LIMIT_UP"
    | "SKIPPED_NO_CASH"
    | "SKIPPED_RED_CAP";
  openPrice?: string | null;
  limitPrice?: string | null;
  gapPct?: string | null;
  reason: string;
  createdAt: string;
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
      pickStyles?: string;
      stageStatuses?: string;
      catalystOnly?: boolean;
      wideNetOnly?: boolean;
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
      pickStyles?: string;
      stageStatuses?: string;
      catalystOnly?: boolean;
      wideNetOnly?: boolean;
    };
    result: Blob;
  };
  switchStrategyStyle: {
    params: { body: StrategyStyleSwitchRequest };
    result: StrategyStyleSwitchApiResponse["data"];
  };
  getV3Settings: { params: {}; result: V3EngineSettingsApiResponse["data"] };
  updateV3Settings: {
    params: { body: V3EngineSettingsUpdateRequest };
    result: V3EngineSettingsApiResponse["data"];
  };
  resetV3Settings: {
    params: { body: ConfirmActionRequest };
    result: V3EngineSettingsApiResponse["data"];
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
      queueTypes?: string;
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
      queueTypes?: string;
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
    params: {
      pickStyle?: "LURK" | "BREAKOUT";
      page?: number;
      pageSize?: 50 | 200;
    };
    result: PaperTradePageApiResponse["data"];
  };
  exportPaperTrades: {
    params: { pickStyle?: "LURK" | "BREAKOUT" };
    result: Blob;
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
  getRadarOverview: { params: {}; result: RadarOverviewApiResponse["data"] };
  triggerRadarRun: {
    params: { body?: RadarRunTriggerRequest };
    result: RadarRunApiResponse["data"];
  };
  getLatestRadarRun: {
    params: {};
    result: RadarRunNullableApiResponse["data"];
  };
  listRadarCommodities: {
    params: {
      keyword?: string;
      resonanceLevels?: string;
      marketSources?: string;
      holdingOnly?: boolean;
      page?: number;
      pageSize?: 50 | 200;
    };
    result: RadarCommodityPageApiResponse["data"];
  };
  exportRadarCommodities: {
    params: {
      keyword?: string;
      resonanceLevels?: string;
      marketSources?: string;
      holdingOnly?: boolean;
    };
    result: Blob;
  };
  listRadarSectorCrowding: {
    params: { tradeDate?: string; windowDays?: 120 | 250 };
    result: RadarSectorCrowdingListApiResponse["data"];
  };
  listRadarEvents: {
    params: {
      startDate?: string;
      endDate?: string;
      keyword?: string;
      tiers?: string;
      sourceTypes?: string;
      crowdingStages?: string;
      sectorName?: string;
      holdingOnly?: boolean;
      bookmarkedOnly?: boolean;
      page?: number;
      pageSize?: 50 | 200;
    };
    result: RadarEventPageApiResponse["data"];
  };
  exportRadarEvents: {
    params: {
      startDate?: string;
      endDate?: string;
      keyword?: string;
      tiers?: string;
      sourceTypes?: string;
      crowdingStages?: string;
      sectorName?: string;
      holdingOnly?: boolean;
    };
    result: Blob;
  };
  getRadarEventDetail: {
    params: { eventId: number; hideUnallowedBoards?: boolean };
    result: RadarEventDetailApiResponse["data"];
  };
  toggleRadarEventBookmark: {
    params: { eventId: number; body: { bookmarked: boolean } };
    result: RadarEventDetailApiResponse["data"];
  };
  analyzeRadarSandbox: {
    params: { body: RadarSandboxAnalyzeRequest };
    result: RadarSandboxDetailApiResponse["data"];
  };
  listRadarSandboxHistory: {
    params: {
      startDate?: string;
      endDate?: string;
      keyword?: string;
      page?: number;
      pageSize?: 50 | 200;
    };
    result: RadarSandboxPageApiResponse["data"];
  };
  exportRadarSandboxHistory: {
    params: { startDate?: string; endDate?: string; keyword?: string };
    result: Blob;
  };
  getRadarSandboxDetail: {
    params: { runId: number };
    result: RadarSandboxDetailApiResponse["data"];
  };
  deleteRadarSandboxRun: {
    params: { runId: number };
    result: EmptyOkResponse["data"];
  };
  quickAddWatchlistFromRadar: {
    params: { body: RadarQuickAddWatchlistRequest };
    result: RadarQuickAddWatchlistApiResponse["data"];
  };
  getRadarKronosTask: {
    params: { taskId: string };
    result: RadarKronosTaskApiResponse["data"];
  };
  getStockRadarCheckup: {
    params: { code: string };
    result: RadarStockCheckupApiResponse["data"];
  };
  getRadarSettings: { params: {}; result: RadarSettingsApiResponse["data"] };
  updateRadarSettings: {
    params: { body: RadarSettingsUpdateRequest };
    result: RadarSettingsApiResponse["data"];
  };
  resetRadarSettings: { params: {}; result: RadarSettingsApiResponse["data"] };
  testRadarSource: {
    params: { body: RadarSourceTestRequest };
    result: RadarSourceTestApiResponse["data"];
  };
  createRadarRssSource: {
    params: { body: RadarRssCreateRequest };
    result: RadarRssItemApiResponse["data"];
  };
  updateRadarRssSource: {
    params: { rssId: number; body: RadarRssUpdateRequest };
    result: RadarRssItemApiResponse["data"];
  };
  deleteRadarRssSource: {
    params: { rssId: number };
    result: EmptyOkResponse["data"];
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
  switchStrategyStyle: ["POST", "/screener/style"],
  getV3Settings: ["GET", "/screener/v3/settings"],
  updateV3Settings: ["PUT", "/screener/v3/settings"],
  resetV3Settings: ["POST", "/screener/v3/settings/reset"],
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
  exportPaperTrades: ["GET", "/paper/trades/export"],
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
  getRadarOverview: ["GET", "/radar/overview"],
  triggerRadarRun: ["POST", "/radar/runs/trigger"],
  getLatestRadarRun: ["GET", "/radar/runs/latest"],
  listRadarCommodities: ["GET", "/radar/commodities"],
  exportRadarCommodities: ["GET", "/radar/commodities/export"],
  listRadarSectorCrowding: ["GET", "/radar/sectors/crowding"],
  listRadarEvents: ["GET", "/radar/events"],
  exportRadarEvents: ["GET", "/radar/events/export"],
  getRadarEventDetail: ["GET", "/radar/events/{eventId}"],
  toggleRadarEventBookmark: ["PUT", "/radar/events/{eventId}/bookmark"],
  analyzeRadarSandbox: ["POST", "/radar/sandbox/analyze"],
  listRadarSandboxHistory: ["GET", "/radar/sandbox/history"],
  exportRadarSandboxHistory: ["GET", "/radar/sandbox/history/export"],
  getRadarSandboxDetail: ["GET", "/radar/sandbox/history/{runId}"],
  deleteRadarSandboxRun: ["DELETE", "/radar/sandbox/history/{runId}"],
  quickAddWatchlistFromRadar: ["POST", "/radar/watchlist/quick-add"],
  getRadarKronosTask: ["GET", "/radar/kronos-tasks/{taskId}"],
  getStockRadarCheckup: ["GET", "/radar/stocks/{code}/checkup"],
  getRadarSettings: ["GET", "/radar/settings"],
  updateRadarSettings: ["PUT", "/radar/settings"],
  resetRadarSettings: ["POST", "/radar/settings/reset-defaults"],
  testRadarSource: ["POST", "/radar/settings/test-source"],
  createRadarRssSource: ["POST", "/radar/rss"],
  updateRadarRssSource: ["PUT", "/radar/rss/{rssId}"],
  deleteRadarRssSource: ["DELETE", "/radar/rss/{rssId}"],
} as const;
