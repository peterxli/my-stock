import type { StockDetailDto } from "./contract";
import { echartsThemeColors } from "./theme";

const DEFAULT_STOP_NOTE =
  "动态止损价自动取近期技术支撑位与 Kronos P20 下轨的较优锚点，并约束在安全走廊内";
const DEFAULT_TARGET_NOTE =
  "低位潜伏型以 Kronos P50 中位路径评估稳健空间；强势突破型融合 P50 与 P80 乐观上轨评估右侧爆发空间";

export function options(s: StockDetailDto, dark: boolean) {
  const { bars: b, kronosPoints: p } = s;
  const c = echartsThemeColors(dark);
  const gridColor = c.grid,
    text = c.text,
    accent = c.primary,
    up = c.up,
    down = c.down;
  const dates = [...b, ...p].map((x) => x.date);
  const future = (path: number[], anchor = b.at(-1)?.close) => [
    ...Array(Math.max(0, b.length - 1)).fill(null),
    anchor,
    ...path,
  ];
  const isBreakout = s.pickStyle === "BREAKOUT";
  const stopNote = s.stopAnchorSource || DEFAULT_STOP_NOTE;
  const targetNote = s.targetFormulaNote || DEFAULT_TARGET_NOTE;

  const priceLines = [
    {
      v: s.stopLossPrice,
      color: up,
      name: "动态支撑止损",
      note: stopNote,
    },
    {
      v: s.targetPrice,
      color: c.warn,
      name: isBreakout ? "有效目标(P50/P80)" : "有效目标(P50)",
      note: targetNote,
    },
  ].filter((x) => x.v);

  const series = [
    {
      type: "candlestick",
      name: "日 K",
      data: b.map((x) => ({
        value: [x.open, x.close, x.low, x.high],
        itemStyle:
          x.close === x.open ? { color: text, borderColor: text } : undefined,
      })),
      itemStyle: {
        color: up,
        color0: down,
        borderColor: up,
        borderColor0: down,
      },
      markArea: {
        silent: true,
        itemStyle: {
          color: dark
            ? "rgba(20, 184, 166, 0.14)"
            : "rgba(15, 118, 110, 0.12)",
        },
        data:
          s.buyLow && s.buyHigh
            ? [[{ yAxis: +s.buyLow }, { yAxis: +s.buyHigh }]]
            : [],
      },
      markLine: {
        symbol: "none",
        silent: false,
        label: {
          position: "insideEndTop",
          formatter: "{b} {c}",
          color: c.ink,
          fontSize: 11,
        },
        tooltip: {
          trigger: "item",
          formatter: (param: { name?: string; value?: number; data?: { note?: string } }) =>
            [
              `${param.name ?? ""} ${param.value ?? ""}`,
              param.data?.note ?? "",
            ]
              .filter(Boolean)
              .join("\n"),
        },
        data: priceLines.map((x) => ({
          name: x.name,
          yAxis: Number(x.v),
          note: x.note,
          lineStyle: { color: x.color, type: "dashed", width: 1.6 },
        })),
      },
    },
    ...([5, 10, 20, 60] as const).map((n, i) => ({
      name: n + " 日均线",
      type: "line",
      showSymbol: false,
      lineStyle: { width: 1.2 },
      color: c.ma[i],
      data: b.map(
        (x, j) =>
          x[`ma${n}`] ??
          (j + 1 < n
            ? null
            : +(
                b.slice(j + 1 - n, j + 1).reduce((a, cur) => a + cur.close, 0) /
                n
              ).toFixed(3)),
      ),
    })),
    {
      name: "风险下轨",
      type: "line",
      stack: "预测",
      showSymbol: false,
      lineStyle: { opacity: 0 },
      data: future(p.map((x) => x.lowerBand)),
    },
    {
      name: "乐观上轨",
      type: "line",
      stack: "预测",
      showSymbol: false,
      lineStyle: { opacity: 0 },
      areaStyle: { color: accent, opacity: 0.2 },
      data: future(
        p.map((x) => x.upperBand - x.lowerBand),
        0,
      ),
    },
    {
      name: "Kronos 中位",
      type: "line",
      showSymbol: false,
      lineStyle: { type: "dashed", width: 2, color: accent },
      color: accent,
      data: future(p.map((x) => x.medianClose)),
    },
    {
      name: "成交量",
      type: "bar",
      xAxisIndex: 1,
      yAxisIndex: 1,
      data: b.map((x) => ({
        value: x.volume,
        itemStyle: {
          color: x.close === x.open ? text : x.close > x.open ? up : down,
        },
      })),
    },
  ];
  const bounds = [
    ...b.flatMap((x) => [x.low, x.high]),
    ...p.flatMap((x) => [x.lowerBand, x.upperBand]),
    ...priceLines.map((x) => Number(x.v)),
    ...[s.buyLow, s.buyHigh].filter(Boolean).map(Number),
  ];
  return {
    animation: false,
    textStyle: { color: text },
    tooltip: {
      trigger: "axis",
      confine: true,
      renderMode: "richText",
      backgroundColor: c.tooltipBg,
      borderColor: c.tooltipBorder,
      textStyle: { color: c.ink },
      axisPointer: {
        type: "cross",
        lineStyle: { color: text, type: "dashed" },
        crossStyle: { color: text },
      },
      formatter: (a: { dataIndex: number }[]) => {
        const i = a[0]?.dataIndex,
          x = b[i],
          y = p[i - b.length];
        if (x) {
          const lines = [
            x.date,
            "开 " + x.open + "  收 " + x.close,
            "高 " + x.high + "  低 " + x.low,
            "成交量 " + x.volume,
          ];
          if (s.stopLossPrice && s.stopAnchorSource) {
            lines.push(`动态止损 ${s.stopLossPrice}（${s.stopAnchorSource}）`);
          }
          return lines.join("\n");
        }
        if (y) {
          const lines = [
            y.date,
            "乐观上轨 " + y.upperBand.toFixed(2),
            "预测中位 " + y.medianClose.toFixed(2),
            "风险下轨 " + y.lowerBand.toFixed(2),
          ];
          if (s.targetPrice && s.targetFormulaNote) {
            lines.push(`风格化目标 ${s.targetPrice}（${s.targetFormulaNote}）`);
          }
          return lines.join("\n");
        }
        return "";
      },
    },
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: [
      { top: 40, bottom: 112, left: 52, right: 14 },
      { height: 58, bottom: 32, left: 52, right: 14 },
    ],
    legend: {
      data: series.slice(1, 5).map((x) => x.name),
      textStyle: { color: text },
      itemWidth: 12,
      itemGap: 8,
    },
    xAxis: [0, 1].map((gridIndex) => ({
      gridIndex,
      type: "category",
      data: dates,
      axisLine: { lineStyle: { color: gridColor } },
      axisLabel: {
        show: !!gridIndex,
        hideOverlap: true,
        color: text,
        formatter: (x: string) => x.slice(5),
      },
    })),
    yAxis: [
      {
        type: "value",
        scale: true,
        min: +(Math.min(...bounds) * 0.985).toFixed(2),
        max: +(Math.max(...bounds) * 1.02).toFixed(2),
        splitLine: { lineStyle: { color: gridColor } },
        axisLabel: { color: text },
      },
      { gridIndex: 1, type: "value", show: false },
    ],
    series,
  };
}
