import type { StockDetailDto } from "./contract";
export function options(s: StockDetailDto, dark: boolean) {
  const { bars: b, kronosPoints: p } = s;
  const gridColor = dark ? "#334155" : "#e6ebf3",
    text = dark ? "#bbc9de" : "#536581",
    accent = dark ? "#87b6ff" : "#235bd6",
    up = dark ? "#ff727c" : "#d52a40",
    down = dark ? "#34d3a0" : "#008458";
  const dates = [...b, ...p].map((x) => x.date);
  const future = (path: number[], anchor = b.at(-1)?.close) => [
    ...Array(Math.max(0, b.length - 1)).fill(null),
    anchor,
    ...path,
  ];
  const priceLines = [
    { v: s.stopLossPrice, color: up, name: "止损" },
    { v: s.targetPrice, color: "#e88319", name: "目标" },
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
        itemStyle: { color: "rgba(32,181,130,.13)" },
        data:
          s.buyLow && s.buyHigh
            ? [[{ yAxis: +s.buyLow }, { yAxis: +s.buyHigh }]]
            : [],
      },
      markLine: {
        symbol: "none",
        silent: true,
        label: { position: "insideEndTop", formatter: "{b} {c}" },
        data: priceLines.map((x) => ({
          name: x.name,
          yAxis: Number(x.v),
          lineStyle: { color: x.color, type: "dashed" },
        })),
      },
    },
    ...([5, 10, 20, 60] as const).map((n, i) => ({
      name: n + " 日均线",
      type: "line",
      showSymbol: false,
      lineStyle: { width: 1.2 },
      color: ["#d99123", "#9770e1", "#28a5bd", "#bc669e"][i],
      data: b.map(
        (x, j) =>
          x[`ma${n}`] ??
          (j + 1 < n
            ? null
            : +(
                b.slice(j + 1 - n, j + 1).reduce((a, c) => a + c.close, 0) / n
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
      formatter: (a: { dataIndex: number }[]) => {
        const i = a[0]?.dataIndex,
          x = b[i],
          y = p[i - b.length];
        return x
          ? [
              x.date,
              "开 " + x.open + "  收 " + x.close,
              "高 " + x.high + "  低 " + x.low,
              "成交量 " + x.volume,
            ].join("\n")
          : y
            ? [
                y.date,
                "乐观上轨 " + y.upperBand.toFixed(2),
                "预测中位 " + y.medianClose.toFixed(2),
                "风险下轨 " + y.lowerBand.toFixed(2),
              ].join("\n")
            : "";
      },
    },
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: [
      { top: 40, bottom: 112, left: 48, right: 14 },
      { height: 58, bottom: 32, left: 48, right: 14 },
    ],
    legend: {
      data: series.slice(1, 5).map((x) => x.name),
      textStyle: { color: text },
      itemWidth: 12,
      itemGap: 6,
    },
    xAxis: [0, 1].map((gridIndex) => ({
      gridIndex,
      type: "category",
      data: dates,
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
