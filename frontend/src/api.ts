import { ref, shallowRef, watchEffect, onScopeDispose } from "vue";
import { defineStore } from "pinia";
import {
  routes,
  type Operations,
  type ErrorResponse,
  type TradeSide,
  type TemperatureDto,
  type SentinelStatusDto,
  type RadarRunTriggerRequest,
  type RadarSandboxAnalyzeRequest,
  type RadarQuickAddWatchlistRequest,
  type RadarSettingsUpdateRequest,
  type RadarSourceTestRequest,
  type RadarRssCreateRequest,
  type RadarRssUpdateRequest,
  type StrategyStyle,
  type TriggerFunnelRequest,
  type V3EngineSettingsUpdateRequest,
} from "./contract";

export const errors: Record<string, string> = {
  VALIDATION_ERROR: "请核对输入内容",
  T1_INSUFFICIENT: "今日可卖股数不足",
  LOT_SIZE_INVALID: "股数不符合整手规则",
  TASK_CONFLICT: "当前已有选股任务正在运行，请等待本轮完成后再操作",
  RATE_LIMITED: "操作过于频繁，请稍后再试",
  NOT_FOUND: "暂无对应记录",
  UPSTREAM_ERROR: "上游服务暂不可用",
};

export class Fault extends Error {
  constructor(
    public code: string,
    public fields: Record<string, string> = {},
    message = "",
    public status = 0,
  ) {
    super(message || errors[code] || "请求失败，请稍后重试");
  }
}

export async function api<K extends keyof Operations>(
  key: K,
  ...args: {} extends Operations[K]["params"]
    ? [Operations[K]["params"]?]
    : [Operations[K]["params"], AbortSignal?]
): Promise<Operations[K]["result"]> {
  const [method, path] = routes[key];
  let url = String(path);
  const query = new URLSearchParams();
  const { body, ...params } = (args[0] ?? {}) as Record<string, unknown>;
  for (const [k, v] of Object.entries(params)) {
    if (v == null || v === "") continue;
    if (url.includes("{" + k + "}"))
      url = url.replace("{" + k + "}", encodeURIComponent(String(v)));
    else query.set(k, String(v));
  }
  try {
    const r = await fetch("/api/v1" + url + (query.size ? "?" + query : ""), {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: JSON.stringify(body),
      cache: "no-store",
      redirect: "error",
      signal: args[1]
        ? AbortSignal.any([args[1], AbortSignal.timeout(65000)])
        : AbortSignal.timeout(65000),
    });
    if (
      key.startsWith("export") &&
      r.ok &&
      !r.headers.get("content-type")?.includes("json")
    ) {
      const blob = await r.blob();
      if (
        !blob.size ||
        /^[\s\uFEFF]*[<{[]/.test(await blob.slice(0, 512).text())
      )
        throw new Fault("EXPORT", {}, "导出失败，未收到 Excel 文件");
      const name = excelName(r.headers.get("content-disposition") || "");
      if (name) filenames.set(blob, name);
      return blob;
    }
    const payload = await r.json();
    if (!r.ok || payload.code !== "OK") {
      const e = payload as ErrorResponse;
      const sensitive =
        /^(?:updateSettings|resetThresholdDefaults|test|checkNasPath|triggerBackup)/i.test(
          key,
        );
      throw new Fault(
        e.code,
        Object.fromEntries(
          (e.data?.fieldErrors ?? []).map((f) => [
            f.field,
            sensitive ? "请核对此项设置" : f.message,
          ]),
        ),
        sensitive ? "" : e.message,
        r.status,
      );
    }
    if (key.startsWith("export"))
      throw new Fault("EXPORT", {}, "导出失败，未收到 Excel 文件");
    return payload.data;
  } catch (e) {
    if (e instanceof Fault) throw e;
    throw new Fault(
      "NETWORK",
      {},
      method === "GET"
        ? "网络或服务异常，请重试"
        : "请求结果未知，请刷新核对后再操作",
    );
  }
}

// ===== V2.0 Industry Catalyst Radar Typed Client Helpers =====
export const radarApi = {
  getOverview: () => api("getRadarOverview"),
  triggerRun: (body?: RadarRunTriggerRequest) =>
    api("triggerRadarRun", body ? { body } : undefined),
  getLatestRun: () => api("getLatestRadarRun"),
  listCommodities: (params?: Operations["listRadarCommodities"]["params"]) =>
    api("listRadarCommodities", params),
  exportCommodities: (params?: Operations["exportRadarCommodities"]["params"]) =>
    api("exportRadarCommodities", params),
  listSectorCrowding: (
    params?: Operations["listRadarSectorCrowding"]["params"],
  ) => api("listRadarSectorCrowding", params),
  listEvents: (params?: Operations["listRadarEvents"]["params"]) =>
    api("listRadarEvents", params),
  exportEvents: (params?: Operations["exportRadarEvents"]["params"]) =>
    api("exportRadarEvents", params),
  getEventDetail: (eventId: number, hideUnallowedBoards = false) =>
    api("getRadarEventDetail", { eventId, hideUnallowedBoards }),
  toggleEventBookmark: (eventId: number, bookmarked: boolean) =>
    api("toggleRadarEventBookmark", { eventId, body: { bookmarked } }),
  analyzeSandbox: (body: RadarSandboxAnalyzeRequest) =>
    api("analyzeRadarSandbox", { body }),
  listSandboxHistory: (
    params?: Operations["listRadarSandboxHistory"]["params"],
  ) => api("listRadarSandboxHistory", params),
  exportSandboxHistory: (
    params?: Operations["exportRadarSandboxHistory"]["params"],
  ) => api("exportRadarSandboxHistory", params),
  getSandboxDetail: (runId: number) =>
    api("getRadarSandboxDetail", { runId }),
  deleteSandboxRun: (runId: number) =>
    api("deleteRadarSandboxRun", { runId }),
  quickAddWatchlist: (body: RadarQuickAddWatchlistRequest) =>
    api("quickAddWatchlistFromRadar", { body }),
  getKronosTask: (taskId: string) => api("getRadarKronosTask", { taskId }),
  getStockCheckup: (code: string) => api("getStockRadarCheckup", { code }),
  getSettings: () => api("getRadarSettings"),
  updateSettings: (body: RadarSettingsUpdateRequest) =>
    api("updateRadarSettings", { body }),
  resetSettings: () => api("resetRadarSettings"),
  testSource: (body: RadarSourceTestRequest) =>
    api("testRadarSource", { body }),
  createRssSource: (body: RadarRssCreateRequest) =>
    api("createRadarRssSource", { body }),
  updateRssSource: (rssId: number, body: RadarRssUpdateRequest) =>
    api("updateRadarRssSource", { rssId, body }),
  deleteRssSource: (rssId: number) => api("deleteRadarRssSource", { rssId }),
};

// ===== V3.0 Two-Stage AI Investment Committee & Dual-Style Screener Helpers =====
export const v3Api = {
  switchStrategyStyle: (
    strategyStyle: StrategyStyle,
    recalculateNow = true,
  ) =>
    api("switchStrategyStyle", { body: { strategyStyle, recalculateNow } }),
  triggerFunnelRun: (body?: TriggerFunnelRequest) =>
    api("triggerFunnelRun", body ? { body } : undefined),
  getSettings: () => api("getV3Settings"),
  updateSettings: (body: V3EngineSettingsUpdateRequest) =>
    api("updateV3Settings", { body }),
  resetSettings: () => api("resetV3Settings", { body: { confirmed: true } }),
  exportPaperTrades: (params?: Operations["exportPaperTrades"]["params"]) =>
    api("exportPaperTrades", params),
};

export function resource<T>(load: () => Promise<T>) {
  const data = shallowRef<T>(),
    error = ref(""),
    loading = ref(false),
    version = ref(0);
  watchEffect((cancel) => {
    version.value;
    let active = true;
    cancel(() => (active = false));
    error.value = "";
    loading.value = true;
    load()
      .then((v) => {
        if (active) data.value = v;
      })
      .catch((e) => {
        if (active) error.value = e.message;
      })
      .finally(() => {
        if (active) loading.value = false;
      });
  });
  return { data, error, loading, retry: () => version.value++ };
}

export function poll(ms: number, fn: () => void) {
  const id = setInterval(() => {
    if (!document.hidden) fn();
  }, ms);
  onScopeDispose(() => clearInterval(id));
}

export interface Seed {
  code?: string;
  name?: string;
  latestPrice?: string | null;
  latestClose?: string;
  stopLossPrice?: string | null;
  targetPrice?: string | null;
  targetProfitPrice?: string;
  suggestedShares?: number;
}

export const useDesk = defineStore("desk", () => {
  const dark = ref(window.localStorage.getItem("theme") === "dark"),
    sidebarCollapsed = ref(false),
    notice = ref(""),
    revision = ref(0),
    trade = ref<{ seed: Seed; side: TradeSide | "risk" }>(),
    busy = ref(false),
    headerTemperature = shallowRef<TemperatureDto | null>(null),
    headerSentinel = shallowRef<SentinelStatusDto | null>(null);
  let timer: number;

  function tell(msg: string) {
    notice.value = msg;
    clearTimeout(timer);
    timer = window.setTimeout(() => (notice.value = ""), 6000);
  }

  async function act(fn: () => Promise<string | void>) {
    if (busy.value) return;
    busy.value = true;
    try {
      tell((await fn()) || "已更新");
    } catch (e) {
      tell((e as Error).message);
    } finally {
      busy.value = false;
    }
  }

  function book(seed: Seed = {}, side: TradeSide | "risk" = "BUY") {
    trade.value = { seed, side };
  }

  function syncHeader(
    temperature?: TemperatureDto | null,
    sentinel?: SentinelStatusDto | null,
  ) {
    if (temperature !== undefined) headerTemperature.value = temperature;
    if (sentinel !== undefined) headerSentinel.value = sentinel;
  }

  return {
    dark,
    sidebarCollapsed,
    trade,
    notice,
    revision,
    headerTemperature,
    headerSentinel,
    book,
    tell,
    act,
    syncHeader,
    busy,
  };
});

export function date(offset = 0) {
  return new Date(Date.now() + offset * 86400000).toLocaleDateString("sv-SE", {
    timeZone: "Asia/Shanghai",
  });
}

const filenames = new WeakMap<Blob, string>();
export function excelName(header: string) {
  const encoded = header.match(
    /(?:^|;)\s*filename\*=UTF-8'[^']*'([^;]+)/i,
  )?.[1];
  const plain = header.match(/(?:^|;)\s*filename=(?:"([^"]+)"|([^;]+))/i);
  for (const candidate of [encoded, plain?.[1] ?? plain?.[2]]) {
    if (!candidate) continue;
    try {
      const value = (
        candidate === encoded ? decodeURIComponent(candidate) : candidate
      )
        .trim()
        .split(/[\\/]/)
        .pop();
      if (value && /^.+\.xlsx$/i.test(value) && !/[\x00-\x1f]/.test(value))
        return value;
    } catch {
      /* malformed UTF-8, try plain filename */
    }
  }
}

export async function download(blob: Blob, title: string) {
  const magic = new Uint8Array(await blob.slice(0, 4).arrayBuffer());
  if (magic.join() !== "80,75,3,4")
    throw new Fault("EXPORT", {}, "导出失败，Excel 文件格式错误");

  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download =
    filenames.get(blob) ?? title + "_" + date().replaceAll("-", "") + ".xlsx";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  return "已导出：" + a.download;
}
