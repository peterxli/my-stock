import type { EChartsType } from "echarts/core";
export function chartEvents(node: HTMLElement, chart: EChartsType) {
  const observer = new ResizeObserver(() => chart.resize());
  observer.observe(node);
  let timer = 0;
  function touch(e: TouchEvent) {
    clearTimeout(timer);
    const t = e.touches[0],
      rect = node!.getBoundingClientRect();
    timer = window.setTimeout(
      () =>
        chart.dispatchAction({
          type: "showTip",
          x: t.clientX - rect.left,
          y: t.clientY - rect.top,
        }),
      400,
    );
  }
  function stop() {
    clearTimeout(timer);
  }
  node.addEventListener("touchstart", touch, { passive: true });
  node.addEventListener("touchcancel", stop);
  node.addEventListener("touchend", stop);
  node.addEventListener("touchmove", stop);
  return () => {
    stop();
    node.removeEventListener("touchstart", touch);
    node.removeEventListener("touchmove", stop);
    node.removeEventListener("touchcancel", stop);
    node.removeEventListener("touchend", stop);
    observer.disconnect();
    chart.dispose();
  };
}
