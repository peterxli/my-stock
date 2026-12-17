import type { GlobalThemeOverrides } from "naive-ui";

export interface ThemePalette {
  bg: string;
  card: string;
  inner: string;
  border: string;
  borderStrong: string;
  ink: string;
  muted: string;
  primary: string;
  primaryHover: string;
  primaryPressed: string;
  primarySoft: string;
  /** A-share Red-Up (涨/利好/强共振/高危警示) */
  up: string;
  upSoft: string;
  /** A-share Green-Down (跌/低位安全绿标) */
  down: string;
  downSoft: string;
  /** Warning Amber / Orange */
  warn: string;
  warnSoft: string;
  /** Info / Neutral Accent */
  info: string;
  infoSoft: string;
  /** Chart helpers */
  grid: string;
  tooltipBg: string;
  tooltipBorder: string;
}

export const LIGHT_PALETTE: ThemePalette = {
  bg: "#F3F6FA",
  card: "#FFFFFF",
  inner: "#F8FAFC",
  border: "#E2E8F0",
  borderStrong: "#CBD5E1",
  ink: "#0F172A",
  muted: "#475569",
  primary: "#0F766E",
  primaryHover: "#0D9488",
  primaryPressed: "#115E59",
  primarySoft: "rgba(15, 118, 110, 0.10)",
  up: "#DC2626",
  upSoft: "rgba(220, 38, 38, 0.10)",
  down: "#059669",
  downSoft: "rgba(5, 150, 105, 0.10)",
  warn: "#B45309",
  warnSoft: "rgba(180, 83, 9, 0.11)",
  info: "#1D4ED8",
  infoSoft: "rgba(29, 78, 216, 0.10)",
  grid: "#E2E8F0",
  tooltipBg: "#FFFFFF",
  tooltipBorder: "#CBD5E1",
};

export const DARK_PALETTE: ThemePalette = {
  bg: "#090E1A",
  card: "#111827",
  inner: "#1E293B",
  border: "#1F2937",
  borderStrong: "#334155",
  ink: "#F8FAFC",
  muted: "#94A3B8",
  primary: "#14B8A6",
  primaryHover: "#2DD4BF",
  primaryPressed: "#0D9488",
  primarySoft: "rgba(20, 184, 166, 0.16)",
  up: "#F87171",
  upSoft: "rgba(248, 113, 113, 0.16)",
  down: "#34D399",
  downSoft: "rgba(52, 211, 153, 0.16)",
  warn: "#FBBF24",
  warnSoft: "rgba(251, 191, 36, 0.16)",
  info: "#60A5FA",
  infoSoft: "rgba(96, 165, 250, 0.16)",
  grid: "#1F2937",
  tooltipBg: "#111827",
  tooltipBorder: "#334155",
};

export function palette(dark: boolean): ThemePalette {
  return dark ? DARK_PALETTE : LIGHT_PALETTE;
}

export function naiveThemeOverrides(dark: boolean): GlobalThemeOverrides {
  const c = palette(dark);
  return {
    common: {
      fontFamily:
        '-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Fira Sans", sans-serif',
      fontFamilyMono:
        '"Fira Code", ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace',
      primaryColor: c.primary,
      primaryColorHover: c.primaryHover,
      primaryColorPressed: c.primaryPressed,
      primaryColorSuppl: c.primaryHover,
      infoColor: c.info,
      infoColorHover: c.info,
      infoColorPressed: c.info,
      successColor: c.down,
      successColorHover: c.down,
      successColorPressed: c.down,
      warningColor: c.warn,
      warningColorHover: c.warn,
      warningColorPressed: c.warn,
      errorColor: c.up,
      errorColorHover: c.up,
      errorColorPressed: c.up,
      bodyColor: c.bg,
      cardColor: c.card,
      modalColor: c.card,
      popoverColor: c.card,
      tableColor: c.card,
      tableHeaderColor: c.inner,
      tableColorHover: c.primarySoft,
      tableColorStriped: c.inner,
      inputColor: dark ? "#0F172A" : "#FFFFFF",
      inputColorDisabled: c.inner,
      borderColor: c.border,
      dividerColor: c.border,
      textColorBase: c.ink,
      textColor1: c.ink,
      textColor2: c.ink,
      textColor3: c.muted,
      placeholderColor: c.muted,
      borderRadius: "10px",
      borderRadiusSmall: "8px",
      heightMedium: "36px",
      heightSmall: "32px",
    },
    Card: {
      color: c.card,
      borderColor: c.border,
      borderRadius: "14px",
      paddingMedium: "18px 20px",
      paddingSmall: "14px 16px",
      titleFontWeight: "600",
      titleTextColor: c.ink,
    },
    Button: {
      borderRadiusMedium: "9px",
      borderRadiusSmall: "8px",
      fontWeight: "550",
    },
    DataTable: {
      tdColor: c.card,
      thColor: c.inner,
      tdColorHover: c.primarySoft,
      borderColor: c.border,
      thTextColor: c.muted,
      tdTextColor: c.ink,
      thFontWeight: "600",
      borderRadius: "12px",
    },
    Tabs: {
      tabTextColorLine: c.muted,
      tabTextColorActiveLine: c.primary,
      tabTextColorHoverLine: c.primaryHover,
      barColor: c.primary,
      tabColorSegment: c.inner,
      colorSegment: c.inner,
      tabTextColorSegment: c.muted,
      tabTextColorActiveSegment: c.ink,
      tabBorderRadius: "10px",
    },
    Tag: {
      borderRadius: "7px",
      fontWeightStrong: "600",
    },
    Modal: {
      color: c.card,
      borderRadius: "16px",
    },
    Drawer: {
      color: c.card,
    },
    Alert: {
      borderRadius: "10px",
    },
    Input: {
      borderRadius: "9px",
      border: `1px solid ${c.borderStrong}`,
      borderHover: `1px solid ${c.primary}`,
      borderFocus: `1px solid ${c.primary}`,
    },
  };
}

export function echartsThemeColors(dark: boolean) {
  const c = palette(dark);
  return {
    text: c.muted,
    ink: c.ink,
    grid: c.grid,
    up: c.up,
    down: c.down,
    primary: c.primary,
    accent: c.info,
    warn: c.warn,
    tooltipBg: c.tooltipBg,
    tooltipBorder: c.tooltipBorder,
    series: dark
      ? ["#14B8A6", "#F87171", "#60A5FA", "#FBBF24", "#A78BFA"]
      : ["#0F766E", "#DC2626", "#1D4ED8", "#B45309", "#7C3AED"],
    ma: dark
      ? ["#FBBF24", "#A78BFA", "#38BDF8", "#F472B6"]
      : ["#D97706", "#7C3AED", "#0284C7", "#DB2777"],
  };
}
