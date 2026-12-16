import type {
  PaperOverviewDto,
  BacktestRunDto,
  BacktestCreateRequest,
} from "./contract";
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
  const text = dark ? "#bbc9de" : "#536581",
    line = dark ? "#334155" : "#e6ebf3";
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
    color: dark
      ? ["#91baff", "#ffb053", "#bb99ff"]
      : ["#215bd5", "#bf5900", "#7952cc"],
    legend: { top: 0, textStyle: { color: text }, itemWidth: 16 },
    tooltip: {
      trigger: "axis",
      triggerOn: "mousemove|click",
      confine: true,
      renderMode: "richText",
      backgroundColor: dark ? "#141f31" : "#fff",
      textStyle: { color: text },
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
      left: 4,
      right: 9,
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
        areaStyle: idx ? { opacity: 0.22 } : undefined,
      };
    }),
  };
}
