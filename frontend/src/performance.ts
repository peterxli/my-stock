import type {
  PaperOverviewDto,
  BacktestRunDto,
  BacktestCreateRequest,
} from "./contract";
import { echartsThemeColors } from "./theme";

export function periodError(v: BacktestCreateRequest) {
  const days = (Date.parse(v.endDate) - Date.parse(v.startDate)) / 86400000 + 1;
  if (!(days > 0)) return "请选择有效的起止日期";
  return v.mode === "FULL_KRONOS_AI" && days > 95
    ? "含 Kronos AI 回测最多 95 个自然日（含首尾）"
    : "";
}

export function monthsAgo(today: string, count: number) {
  const d = new Date(today),
    day = d.getUTCDate();
  d.setUTCMonth(d.getUTCMonth() - count, 1);
  const last = new Date(d);
  last.setUTCMonth(last.getUTCMonth() + 1, 0);
  d.setUTCDate(Math.min(day, last.getUTCDate()));
  return d.toISOString().slice(0, 10);
}

export type PerformanceData = PaperOverviewDto | BacktestRunDto;

export function performanceOptions(data: PerformanceData, dark: boolean) {
  const paper = "navCurve" in data;
  const points = paper ? data.navCurve : data.equityCurve;
  const dates = points.map((p) => p.date);
  const c = echartsThemeColors(dark);
  const text = c.text,
    line = c.grid;
  const rows = paper
    ? [
        { name: "模拟仓", values: data.navCurve.map((p) => p.paperReturnPct) },
        { name: "实盘", values: data.navCurve.map((p) => p.realReturnPct) },
        { name: "沪深300", values: data.navCurve.map((p) => p.hs300ReturnPct) },
      ]
    : [
        {
          name: "策略净值",
          values: data.equityCurve.map((p) => p.strategyNav),
        },
        { name: "沪深300", values: data.equityCurve.map((p) => p.hs300Nav) },
        { name: "回撤", values: data.equityCurve.map((p) => p.drawdownPct) },
      ];
  const axis = paper ? [0] : [0, 1];
  return {
    animation: false,
    color: [c.primary, c.up, c.accent],
    legend: { top: 0, textStyle: { color: text }, itemWidth: 16 },
    tooltip: {
      trigger: "axis",
      triggerOn: "mousemove|click",
      confine: true,
      renderMode: "richText",
      backgroundColor: c.tooltipBg,
      borderColor: c.tooltipBorder,
      textStyle: { color: c.ink },
      axisPointer: {
        type: "cross",
        lineStyle: { color: text, type: "dashed" },
      },
      formatter: (params: { dataIndex: number }[]) => {
        const i = params[0]?.dataIndex;
        return [
          dates[i],
          ...rows.map(
            ({ name, values }, j) =>
              name +
              "  " +
              (values[i] == null
                ? "—"
                : values[i].toFixed(paper || j === 2 ? 2 : 4) +
                  (paper || j === 2 ? "%" : "")),
          ),
        ].join("\n");
      },
    },
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: axis.map((i) => ({
      left: 6,
      right: 12,
      containLabel: true,
      top: i ? "69%" : 48,
      bottom: i || paper ? 8 : "37%",
    })),
    xAxis: axis.map((i) => ({
      type: "category",
      gridIndex: i,
      data: dates,
      boundaryGap: false,
      axisLabel: {
        color: text,
        hideOverlap: true,
        formatter: (v: string) => v.slice(5),
      },
      axisLine: { lineStyle: { color: line } },
    })),
    yAxis: axis.map((i) => ({
      type: "value",
      scale: !i,
      gridIndex: i,
      splitNumber: i ? 2 : 4,
      axisLabel: {
        color: text,
        formatter: paper || i ? "{value}%" : "{value}",
      },
      splitLine: { lineStyle: { color: line } },
    })),
    series: rows.map(({ name, values }, j) => {
      const idx = !paper && j === 2 ? 1 : 0;
      return {
        name,
        type: "line",
        data: values,
        showSymbol: dates.length === 1,
        xAxisIndex: idx,
        yAxisIndex: idx,
        lineStyle: { width: 2 },
        areaStyle: idx ? { opacity: 0.22 } : undefined,
      };
    }),
  };
}
