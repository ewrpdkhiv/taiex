import * as echarts from "echarts";
import type {
  DefaultLabelFormatterCallbackParams as CallbackDataParams,
  TooltipComponentFormatterCallbackParams,
} from "echarts";
import { byId, query } from "./dom";
import {
  addEventBand,
  layoutEventLabels,
  type KlineOption,
  type MarkAreaPair,
} from "./kline-events";
import { loadOhlc } from "./ohlc";
import { chartTheme } from "./theme";
import { exportPng } from "./export";
import type {
  Bear,
  ChristmasEvent,
  BearData,
  DayRecord,
  InstitutionKey,
  InstitutionYear,
  HolidayEvent,
  MarginRecord,
  Ohlc,
  PostEvent,
  RankingKey,
  Stats,
  Streak,
  TaiexData,
  TodayIndex,
  TodayInstitution,
  TodayMaintenance,
  TodayMargin,
  NsfEpisode,
  SameLevel,
  SameLevelDay,
  LeveragedMargin,
  LeverageYear,
  YtdRow,
  YearVolume,
  IndexMonth,
  MarginMonth,
} from "./types";

const REFRESH_MS = 3600 * 1000;
let currentType = "drops-pct";
let currentPeriod = "20y";
let _data: TaiexData | null = null;
const _sortState: Record<string, SortMode> = {};

const fmt = (n: number) =>
  n.toLocaleString("zh-TW", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

const recStr = (days: number | null | undefined, none = "—") =>
  days === 0 ? "當日" : days != null ? days + " 天" : none;

function pctRow(r: DayRecord, cls: string) {
  return `<tr class="clickable-drop" data-drop="${encodeURIComponent(JSON.stringify(r))}">
    <td>${r.rank}</td>
    <td class="date">${r.date}</td>
    <td class="col-close">${fmt(r.close)}</td>
    <td class="col-prev">${fmt(r.prev_close)}</td>
    <td class="${cls} col-pct">${r.change_pct.toFixed(2)}%</td>
    <td class="recovery">${recStr(r.fallback_days, "未回落")}</td>
    <td class="event col-event">${r.event}</td>
  </tr>`;
}

function dropPctRow(r: DayRecord, cls: string) {
  return `<tr class="clickable-drop" data-drop="${encodeURIComponent(JSON.stringify(r))}">
    <td>${r.rank}</td>
    <td class="date">${r.date}</td>
    <td class="col-close">${fmt(r.close)}</td>
    <td class="col-prev">${fmt(r.prev_close)}</td>
    <td class="${cls} col-pct">${r.change_pct.toFixed(2)}%</td>
    <td class="recovery">${recStr(r.recovery_days)}</td>
    <td class="event col-event">${r.event}</td>
  </tr>`;
}

function ptRow(r: DayRecord, cls: string) {
  return `<tr class="clickable-drop" data-drop="${encodeURIComponent(JSON.stringify(r))}">
    <td>${r.rank}</td>
    <td class="date">${r.date}</td>
    <td class="col-close">${fmt(r.close)}</td>
    <td class="col-prev">${fmt(r.prev_close)}</td>
    <td class="${cls}">${fmt(r.change_pt)}</td>
    <td class="col-pct pct">${r.change_pct.toFixed(2)}%</td>
    <td class="recovery">${recStr(r.fallback_days, "未回落")}</td>
    <td class="event col-event">${r.event}</td>
  </tr>`;
}

function dropPtRow(r: DayRecord, cls: string) {
  return `<tr class="clickable-drop" data-drop="${encodeURIComponent(JSON.stringify(r))}">
    <td>${r.rank}</td>
    <td class="date">${r.date}</td>
    <td class="col-close">${fmt(r.close)}</td>
    <td class="col-prev">${fmt(r.prev_close)}</td>
    <td class="${cls}">${fmt(r.change_pt)}</td>
    <td class="col-pct pct">${r.change_pct.toFixed(2)}%</td>
    <td class="recovery">${recStr(r.recovery_days)}</td>
    <td class="event col-event">${r.event}</td>
  </tr>`;
}

// 外資／投信的買超、賣超列（key 為金額欄位）；回落／回升天數欄位買超看回落、賣超看回升
function institutionRow(key: InstitutionKey, buy: boolean) {
  return (r: DayRecord) => {
    const net = r[key] ?? 0;
    const pctCls = r.change_pct < 0 ? "drop" : "gain";
    const sign = r.change_pct > 0 ? "+" : "";
    return `<tr class="clickable-drop" data-drop="${encodeURIComponent(JSON.stringify(r))}">
    <td>${r.rank}</td>
    <td class="date">${r.date}</td>
    <td class="${buy ? "gain" : "drop"}">${buy ? "+" : ""}${fmt(net)}</td>
    <td class="col-close">${fmt(r.close)}</td>
    <td class="col-prev">${fmt(r.prev_close)}</td>
    <td class="${pctCls} col-pct">${sign}${r.change_pct.toFixed(2)}%</td>
    <td class="recovery">${buy ? recStr(r.fallback_days, "未回落") : recStr(r.recovery_days)}</td>
    <td class="event col-event">${r.event}</td>
  </tr>`;
  };
}

const foreignBuyRow = institutionRow("foreign_net", true);
const foreignSellRow = institutionRow("foreign_net", false);
const trustBuyRow = institutionRow("trust_net", true);
const trustSellRow = institutionRow("trust_net", false);

function marginRow(r: MarginRecord) {
  const isGain = r.margin_change > 0;
  const pctCls = r.change_pct < 0 ? "drop" : "gain";
  const sign = r.change_pct > 0 ? "+" : "";
  return `<tr class="clickable-drop" data-drop="${encodeURIComponent(JSON.stringify(r))}">
    <td>${r.rank}</td>
    <td class="date">${r.date}</td>
    <td class="${isGain ? "gain" : "drop"}">${isGain ? "+" : ""}${fmt(r.margin_change)}</td>
    <td>${fmt(r.margin_balance)}</td>
    <td class="col-close">${fmt(r.close)}</td>
    <td class="col-prev">${fmt(r.prev_close)}</td>
    <td class="${pctCls} col-pct">${sign}${r.change_pct.toFixed(2)}%</td>
    <td class="recovery">${
      isGain ? recStr(r.fallback_days, "未回落") : recStr(r.recovery_days)
    }</td>
    <td class="event col-event">${r.event}</td>
  </tr>`;
}

interface TableConfig {
  key: RankingKey;
  /* 方法語法：外資／融資的列函式吃的是 DayRecord 的子型別，資料與函式的對應由下表保證 */
  fn(r: DayRecord, cls: string): string;
  cls: string;
  cols: number;
}

const TABLE_CONFIG: Record<string, TableConfig> = {
  "t-drops-pct-20y": { key: "drops_20y", fn: dropPctRow, cls: "drop", cols: 7 },
  "t-drops-pct-10y": { key: "drops_10y", fn: dropPctRow, cls: "drop", cols: 7 },
  "t-drops-pct-5y": { key: "drops_5y", fn: dropPctRow, cls: "drop", cols: 7 },
  "t-drops-pct-all": { key: "drops_all", fn: dropPctRow, cls: "drop", cols: 7 },
  "t-gains-pct-20y": { key: "gains_20y", fn: pctRow, cls: "gain", cols: 7 },
  "t-gains-pct-10y": { key: "gains_10y", fn: pctRow, cls: "gain", cols: 7 },
  "t-gains-pct-5y": { key: "gains_5y", fn: pctRow, cls: "gain", cols: 7 },
  "t-gains-pct-all": { key: "gains_all", fn: pctRow, cls: "gain", cols: 7 },
  "t-drops-pt-20y": { key: "drops_pt_20y", fn: dropPtRow, cls: "drop", cols: 8 },
  "t-drops-pt-10y": { key: "drops_pt_10y", fn: dropPtRow, cls: "drop", cols: 8 },
  "t-drops-pt-5y": { key: "drops_pt_5y", fn: dropPtRow, cls: "drop", cols: 8 },
  "t-drops-pt-all": { key: "drops_pt_all", fn: dropPtRow, cls: "drop", cols: 8 },
  "t-gains-pt-20y": { key: "gains_pt_20y", fn: ptRow, cls: "gain", cols: 8 },
  "t-gains-pt-10y": { key: "gains_pt_10y", fn: ptRow, cls: "gain", cols: 8 },
  "t-gains-pt-5y": { key: "gains_pt_5y", fn: ptRow, cls: "gain", cols: 8 },
  "t-gains-pt-all": { key: "gains_pt_all", fn: ptRow, cls: "gain", cols: 8 },
  "t-foreign-sells-20y": { key: "foreign_sells_20y", fn: foreignSellRow, cls: "drop", cols: 8 },
  "t-foreign-sells-10y": { key: "foreign_sells_10y", fn: foreignSellRow, cls: "drop", cols: 8 },
  "t-foreign-sells-5y": { key: "foreign_sells_5y", fn: foreignSellRow, cls: "drop", cols: 8 },
  "t-foreign-sells-all": { key: "foreign_sells_all", fn: foreignSellRow, cls: "drop", cols: 8 },
  "t-foreign-buys-20y": { key: "foreign_buys_20y", fn: foreignBuyRow, cls: "gain", cols: 8 },
  "t-foreign-buys-10y": { key: "foreign_buys_10y", fn: foreignBuyRow, cls: "gain", cols: 8 },
  "t-foreign-buys-5y": { key: "foreign_buys_5y", fn: foreignBuyRow, cls: "gain", cols: 8 },
  "t-foreign-buys-all": { key: "foreign_buys_all", fn: foreignBuyRow, cls: "gain", cols: 8 },
  "t-trust-sells-20y": { key: "trust_sells_20y", fn: trustSellRow, cls: "drop", cols: 8 },
  "t-trust-sells-10y": { key: "trust_sells_10y", fn: trustSellRow, cls: "drop", cols: 8 },
  "t-trust-sells-5y": { key: "trust_sells_5y", fn: trustSellRow, cls: "drop", cols: 8 },
  "t-trust-sells-all": { key: "trust_sells_all", fn: trustSellRow, cls: "drop", cols: 8 },
  "t-trust-buys-20y": { key: "trust_buys_20y", fn: trustBuyRow, cls: "gain", cols: 8 },
  "t-trust-buys-10y": { key: "trust_buys_10y", fn: trustBuyRow, cls: "gain", cols: 8 },
  "t-trust-buys-5y": { key: "trust_buys_5y", fn: trustBuyRow, cls: "gain", cols: 8 },
  "t-trust-buys-all": { key: "trust_buys_all", fn: trustBuyRow, cls: "gain", cols: 8 },
  "t-margin-increases-20y": { key: "margin_increases_20y", fn: marginRow, cls: "gain", cols: 9 },
  "t-margin-increases-10y": { key: "margin_increases_10y", fn: marginRow, cls: "gain", cols: 9 },
  "t-margin-increases-5y": { key: "margin_increases_5y", fn: marginRow, cls: "gain", cols: 9 },
  "t-margin-increases-all": { key: "margin_increases_all", fn: marginRow, cls: "gain", cols: 9 },
  "t-margin-decreases-20y": { key: "margin_decreases_20y", fn: marginRow, cls: "drop", cols: 9 },
  "t-margin-decreases-10y": { key: "margin_decreases_10y", fn: marginRow, cls: "drop", cols: 9 },
  "t-margin-decreases-5y": { key: "margin_decreases_5y", fn: marginRow, cls: "drop", cols: 9 },
  "t-margin-decreases-all": { key: "margin_decreases_all", fn: marginRow, cls: "drop", cols: 9 },
};

const SORT_MODES = ["original", "time-desc"] as const;
type SortMode = (typeof SORT_MODES)[number];
const SORT_LABELS: Record<SortMode, string> = { original: "依幅度", "time-desc": "時間 ↓" };

function sortedRows(rows: DayRecord[] | undefined, state: SortMode) {
  if (!rows || !rows.length) return rows;
  const r = [...rows];
  if (state === "time-desc") r.sort((a, b) => b.date.localeCompare(a.date));
  else r.sort((a, b) => a.rank - b.rank);
  return r;
}

function renderTable(
  id: string,
  rows: DayRecord[] | undefined,
  rowFn: TableConfig["fn"],
  cls: string,
  cols: number,
) {
  const tbody = byId(id);
  if (!rows || !rows.length) {
    tbody.innerHTML = `<tr><td colspan="${cols}" class="loading">暫無資料</td></tr>`;
    return;
  }
  tbody.innerHTML = rows.map((r) => rowFn(r, cls)).join("");
}

function streakRow(s: Streak, cls: string) {
  return `<tr>
    <td class="left date">${s.start_date} ~ ${s.end_date}</td>
    <td class="pct">${s.days} 天</td>
    <td class="${cls}">${s.cumulative_pct.toFixed(2)}%</td>
  </tr>`;
}

function renderStreaks(streaks: TaiexData["streaks"]) {
  const upBody = byId("t-streak-up");
  const downBody = byId("t-streak-down");
  if (!streaks || !streaks.up || !streaks.up.length) {
    upBody.innerHTML = `<tr><td colspan="3" class="loading">暫無資料</td></tr>`;
  } else {
    upBody.innerHTML = streaks.up.map((s) => streakRow(s, "gain")).join("");
  }
  if (!streaks || !streaks.down || !streaks.down.length) {
    downBody.innerHTML = `<tr><td colspan="3" class="loading">暫無資料</td></tr>`;
  } else {
    downBody.innerHTML = streaks.down.map((s) => streakRow(s, "drop")).join("");
  }
}

// 節日連假（中秋、過年、端午）明細列：連假期間、買進日、賣出日、報酬
function holidayDetailRow(ev: HolidayEvent) {
  const cls = ev.return_pct >= 0 ? "gain" : "drop";
  return `<tr>
    <td class="left date">${ev.holiday_start} ~ ${ev.holiday_end}（${ev.holiday_days} 天）</td>
    <td class="date">${ev.buy_date}（${ev.buy_close.toFixed(2)}）</td>
    <td class="date">${ev.sell_date}（${ev.sell_close.toFixed(2)}）</td>
    <td class="${cls}">${ev.return_pct.toFixed(2)}%</td>
  </tr>`;
}

// 聖誕節前／跨年前買進明細列：買進日、賣出日（附收盤）、報酬
function christmasDetailRow(ev: ChristmasEvent) {
  const cls = ev.return_pct >= 0 ? "gain" : "drop";
  return `<tr>
    <td class="left date">${ev.date}（${ev.buy_close.toFixed(2)}）</td>
    <td class="date">${ev.sell_date}（${ev.sell_close.toFixed(2)}）</td>
    <td class="${cls}">${ev.return_pct.toFixed(2)}%</td>
  </tr>`;
}

// ── 大跌後 / 跌破均線後表現統計：共用渲染邏輯 ──
interface StatsPanel {
  tbodyId: string;
  badgeId: string;
  detailId: string;
  detailInfoId: string;
  detailTbodyId: string;
  /* 預設明細列多顯示的欄位（大跌幅度、大漲幅度、跌破均線幅度）；有 detailRow 時不用 */
  extraField?: "drop_pct" | "gain_pct" | "touch_pct" | "vix" | "change_bp";
  /* 明細列額外欄位的格式（預設為百分比；VIX 是點數） */
  extraFmt?: (v: number) => string;
  extraFieldCls?: string;
  getStats(data: TaiexData | null): Stats | undefined;
  badgeText(s: Stats): string;
  detailInfo(days: number, count: number): string;
  /* 方法語法：節日面板的事件是 HolidayEvent，由 getStats 對應的資料保證 */
  detailRow?(ev: HolidayEvent | ChristmasEvent): string;
}

function vixPanel(level: 30 | 40): StatsPanel {
  const key = `post-vix${level}` as const;
  return {
    tbodyId: `t-${key}-stats`,
    badgeId: `${key}-badge`,
    detailId: `${key}-detail`,
    detailInfoId: `${key}-detail-info`,
    detailTbodyId: `t-${key}-detail`,
    extraField: "vix",
    extraFieldCls: "pct",
    extraFmt: (v) => v.toFixed(1),
    getStats: (data) => data?.[`post_vix${level}_stats`],
    badgeText: (s) => `VIX 首次站上 ${level}（樣本 ${s.sample_size} 次）`,
    detailInfo: (days, count) =>
      `VIX 首次站上 ${level} 之後 ${days} 個交易日的個別報酬（共 ${count} 次）`,
  };
}

function maPanel(maDays: 20 | 60 | 120 | 240 | 1200 | 2400): StatsPanel {
  const key = `ma${maDays}` as const;
  return {
    tbodyId: `t-${key}-stats`,
    badgeId: `${key}-badge`,
    detailId: `${key}-detail`,
    detailInfoId: `${key}-detail-info`,
    detailTbodyId: `t-${key}-detail`,
    extraField: "touch_pct",
    getStats: (data) => data?.ma_touch_stats?.[key],
    badgeText: (s) => `跌破 ${s.ma_window} 日均線（樣本 ${s.sample_size} 次）`,
    detailInfo: (days, count) =>
      `跌破 ${maDays} 日均線之後 ${days} 個交易日的個別報酬（共 ${count} 次）`,
  };
}

function fedPanel(key: string, field: "fed_hike_stats" | "fed_cut_stats", word: string): StatsPanel {
  return {
    tbodyId: `t-${key}-stats`,
    badgeId: `${key}-badge`,
    detailId: `${key}-detail`,
    detailInfoId: `${key}-detail-info`,
    detailTbodyId: `t-${key}-detail`,
    extraField: "change_bp",
    extraFieldCls: "pct",
    extraFmt: (v) => `${v > 0 ? "+" : ""}${v} bp`,
    getStats: (data) => data?.[field],
    badgeText: (s) => `Fed ${word}決議日前收盤買進（樣本 ${s.sample_size} 次）`,
    detailInfo: (days, count) =>
      `Fed ${word}前買進之後 ${days} 個交易日的個別報酬（共 ${count} 次）`,
  };
}

const STATS_PANELS: Record<string, StatsPanel> = {
  "fed-hike": fedPanel("fed-hike", "fed_hike_stats", "升息"),
  "fed-cut": fedPanel("fed-cut", "fed_cut_stats", "降息"),
  christmas: {
    tbodyId: "t-christmas-stats",
    badgeId: "christmas-badge",
    detailId: "christmas-detail",
    detailInfoId: "christmas-detail-info",
    detailTbodyId: "t-christmas-detail",
    getStats: (data) => data?.christmas_stats,
    badgeText: (s) => `聖誕節前一個交易日收盤買進（${s.sample_size} 年）`,
    detailInfo: (days, count) =>
      `聖誕節前買進之後第 ${days} 個交易日收盤賣出的個別報酬（共 ${count} 年）`,
    detailRow: christmasDetailRow,
  },
  "year-end": {
    tbodyId: "t-year-end-stats",
    badgeId: "year-end-badge",
    detailId: "year-end-detail",
    detailInfoId: "year-end-detail-info",
    detailTbodyId: "t-year-end-detail",
    getStats: (data) => data?.year_end_stats,
    badgeText: (s) => `跨年前最後一個交易日收盤買進（${s.sample_size} 年）`,
    detailInfo: (days, count) =>
      `跨年前買進之後第 ${days} 個交易日收盤賣出的個別報酬（共 ${count} 年）`,
    detailRow: christmasDetailRow,
  },
  "post-drop": {
    tbodyId: "t-post-drop-stats",
    badgeId: "post-drop-badge",
    detailId: "post-drop-detail",
    detailInfoId: "post-drop-detail-info",
    detailTbodyId: "t-post-drop-detail",
    extraField: "drop_pct",
    getStats: (data) => data?.post_drop_stats,
    badgeText: (s) => `跌幅 ≥ ${s.threshold}%（樣本 ${s.sample_size} 次）`,
    detailInfo: (days, count) => `大跌之後 ${days} 個交易日的個別報酬（共 ${count} 次）`,
  },
  "post-gain": {
    tbodyId: "t-post-gain-stats",
    badgeId: "post-gain-badge",
    detailId: "post-gain-detail",
    detailInfoId: "post-gain-detail-info",
    detailTbodyId: "t-post-gain-detail",
    extraField: "gain_pct",
    extraFieldCls: "gain",
    getStats: (data) => data?.post_gain_stats,
    badgeText: (s) => `漲幅 ≥ ${s.threshold}%（樣本 ${s.sample_size} 次）`,
    detailInfo: (days, count) => `大漲之後 ${days} 個交易日的個別報酬（共 ${count} 次）`,
  },
  "post-vix30": vixPanel(30),
  "post-vix40": vixPanel(40),
  ma20: maPanel(20),
  ma60: maPanel(60),
  ma120: maPanel(120),
  ma240: maPanel(240),
  ma1200: maPanel(1200),
  ma2400: maPanel(2400),
  "mid-autumn": {
    tbodyId: "t-mid-autumn-stats",
    badgeId: "mid-autumn-badge",
    detailId: "mid-autumn-detail",
    detailInfoId: "mid-autumn-detail-info",
    detailTbodyId: "t-mid-autumn-detail",
    getStats: (data) => data?.mid_autumn_stats,
    badgeText: (s) => `連假前最後一個交易日收盤買進（${s.sample_size} 年）`,
    detailInfo: (days, count) =>
      `連假後第 ${days} 個交易日收盤賣出的個別報酬（共 ${count} 年）`,
    detailRow: holidayDetailRow,
  },
  "lunar-new-year": {
    tbodyId: "t-lunar-new-year-stats",
    badgeId: "lunar-new-year-badge",
    detailId: "lunar-new-year-detail",
    detailInfoId: "lunar-new-year-detail-info",
    detailTbodyId: "t-lunar-new-year-detail",
    getStats: (data) => data?.lunar_new_year_stats,
    badgeText: (s) => `封關日收盤買進（${s.sample_size} 年）`,
    detailInfo: (days, count) =>
      `開紅盤後第 ${days} 個交易日收盤賣出的個別報酬（共 ${count} 年）`,
    detailRow: holidayDetailRow,
  },
  "dragon-boat": {
    tbodyId: "t-dragon-boat-stats",
    badgeId: "dragon-boat-badge",
    detailId: "dragon-boat-detail",
    detailInfoId: "dragon-boat-detail-info",
    detailTbodyId: "t-dragon-boat-detail",
    getStats: (data) => data?.dragon_boat_stats,
    badgeText: (s) => `連假前最後一個交易日收盤買進（${s.sample_size} 年）`,
    detailInfo: (days, count) =>
      `連假後第 ${days} 個交易日收盤賣出的個別報酬（共 ${count} 年）`,
    detailRow: holidayDetailRow,
  },
};

function renderStatsPanel(panelKey: string, stats: Stats | undefined) {
  const cfg = STATS_PANELS[panelKey];
  const tbody = byId(cfg.tbodyId);
  if (!stats || !stats.horizons || !stats.horizons.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="loading">暫無資料</td></tr>`;
    return;
  }
  byId(cfg.badgeId).textContent = cfg.badgeText(stats);
  closeStatsDetail(panelKey);
  tbody.innerHTML = stats.horizons
    .map((h) => {
      if (h.avg_return_pct == null) {
        return `<tr>
          <td class="left date">${h.days} 日</td>
          <td colspan="4" class="loading">樣本不足</td>
        </tr>`;
      }
      const cls = h.avg_return_pct >= 0 ? "gain" : "drop";
      return `<tr class="clickable-horizon" data-panel="${panelKey}" data-days="${h.days}">
        <td class="left date">${h.days} 日</td>
        <td class="${cls}">${h.avg_return_pct.toFixed(2)}%</td>
        <td class="pct">${h.median_return_pct.toFixed(2)}%</td>
        <td class="pct">${h.win_rate_pct.toFixed(1)}%</td>
        <td class="pct">${h.sample_size}</td>
      </tr>`;
    })
    .join("");
}

// 統計分析頂端的分類按鈕：捲動到對應分組（不改網址 hash，避免和分頁切換衝突）
document.addEventListener("click", (e) => {
  const btn = (e.target as Element).closest<HTMLElement>(".stats-nav button[data-target]");
  if (!btn) return;
  byId(btn.dataset.target!).scrollIntoView({ behavior: "smooth", block: "start" });
});

const _activeStatsRow: Record<string, HTMLElement | null> = {};

document.addEventListener("click", (e) => {
  const tr = (e.target as Element).closest<HTMLElement>("tr.clickable-horizon");
  if (!tr) return;
  const panelKey = tr.dataset.panel!;
  // 再點一次展開中的列就收合
  if (_activeStatsRow[panelKey] === tr) return closeStatsDetail(panelKey);
  const days = Number(tr.dataset.days);
  _activeStatsRow[panelKey]?.classList.remove("active");
  _activeStatsRow[panelKey] = tr;
  tr.classList.add("active");
  openStatsDetail(panelKey, days);
});

function closeStatsDetail(panelKey: string) {
  const cfg = STATS_PANELS[panelKey];
  const outer = document.getElementById(cfg.detailId);
  if (outer) outer.style.display = "none";
  const active = _activeStatsRow[panelKey];
  if (active) {
    active.classList.remove("active");
    _activeStatsRow[panelKey] = null;
  }
}

function openStatsDetail(panelKey: string, days: number) {
  const cfg = STATS_PANELS[panelKey];
  const stats = cfg.getStats(_data);
  const horizon = stats && stats.horizons.find((h) => h.days === days);
  if (!horizon || !horizon.events) return;

  const outer = byId(cfg.detailId);
  byId(cfg.detailInfoId).textContent = cfg.detailInfo(days, horizon.events.length);

  const rows = [...horizon.events].reverse();
  const extraCls = cfg.extraFieldCls || "drop";
  byId(cfg.detailTbodyId).innerHTML = rows
    .map((ev) => {
      if (cfg.detailRow) return cfg.detailRow(ev as HolidayEvent | ChristmasEvent);
      const post = ev as PostEvent;
      const extra = cfg.extraField ? post[cfg.extraField] : undefined;
      const cls = post.return_pct >= 0 ? "gain" : "drop";
      return `<tr>
        <td class="left date">${post.date}</td>
        <td class="${extraCls}">${extra != null ? (cfg.extraFmt ? cfg.extraFmt(extra) : extra.toFixed(2) + "%") : "—"}</td>
        <td class="${cls}">${post.return_pct.toFixed(2)}%</td>
      </tr>`;
    })
    .join("");

  outer.style.display = "block";
}

function fmtSigned(v: number, digits = 2) {
  return (v > 0 ? "+" : "") + v.toFixed(digits);
}

// 名次 + 同方向總日數；進前 10 名（排行表上看得到）時加強調色
function todayRankCell(rank: number, total: number) {
  const cls = rank <= 10 ? "today-rank top" : "today-rank";
  return `<span class="${cls}">第 ${rank.toLocaleString()} 名</span>
    <span class="today-total">/ ${total.toLocaleString()}</span>`;
}

// 在卡片標題列的日期旁加「⬇ PNG」按鈕，只輸出這張卡（固定寬度，手機上也是同樣版面）
function addCardExport(el: HTMLElement, name: string, date: string, width = 380) {
  const b = el.querySelector<HTMLElement>(".today-head > b");
  if (!b || el.querySelector(".export-btn")) return;
  const right = document.createElement("span");
  right.className = "today-head-right";
  b.replaceWith(right);
  right.appendChild(b);
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "export-btn";
  btn.textContent = "⬇ PNG";
  btn.addEventListener("click", () => {
    exportPng(el, `TAIEX_${name}_${date}.png`, (c) => {
      c.style.width = `${width}px`;
    });
  });
  right.appendChild(btn);
}

function renderTodayIndex(t: TodayIndex | null | undefined): boolean {
  const el = byId("today-index");
  if (!t) {
    el.innerHTML = "";
    return false;
  }
  const isDrop = t.direction === "drop";
  const word = isDrop ? "跌" : "漲";
  el.dataset.color = t.direction;
  // 排名皆為全時（data.json 只產生 ranks.all）
  const r = t.ranks.all;
  const body =
    t.direction === "flat"
      ? `<div class="today-note">平盤，不列入排名</div>`
      : `<table>
          <thead><tr><th>${word}幅% 排名</th><th>${word}點 排名</th></tr></thead>
          <tbody><tr>
            <td>${todayRankCell(r.pct, r.total)}</td>
            <td>${todayRankCell(r.pt, r.total)}</td>
          </tr></tbody>
        </table>`;
  const dd = t.drawdown;
  const days = t.streak_days || [];
  const streakBtn = days.length
    ? `<button type="button" class="today-rank today-streak-btn ${t.direction}" aria-expanded="false"
         aria-controls="today-streak-index">${t.streak} 天</button>`
    : `<span class="today-rank ${t.direction}">${t.streak} 天</span>`;
  const streakDetail = days.length
    ? `<div class="today-streak-detail" id="today-streak-index" hidden>
        <table>
          <thead><tr><th>日期</th><th>${word}點</th><th>${word}幅</th></tr></thead>
          <tbody>${days
            .slice()
            .reverse()
            .map(
              (x) =>
                `<tr><td>${x.date}</td><td class="${t.direction}">${fmtSigned(x.change_pt)}</td><td class="${t.direction}">${fmtSigned(x.change_pct)}%</td></tr>`,
            )
            .join("")}</tbody>
        </table>
      </div>`
    : "";
  const streakHtml = t.streak
    ? `<table>
        <thead><tr><th>連續${word}</th><th>累計${word}點</th></tr></thead>
        <tbody><tr>
          <td>${streakBtn}</td>
          <td><span class="today-rank ${t.direction}">${fmtSigned(t.streak_pt ?? 0)}</span> <span class="today-total">點（${fmtSigned(t.streak_pct ?? 0)}%）</span></td>
        </tr></tbody>
      </table>${streakDetail}`
    : "";
  const ddHtml = dd
    ? `<table>
        <thead><tr><th>目前 Drawdown</th><th>距高點</th></tr></thead>
        <tbody><tr>
          <td><span class="today-rank ${dd.pct < 0 ? "drop" : ""}">${fmtSigned(dd.pct)}%</span></td>
          <td><span class="today-rank">${fmtSigned(dd.pt)}</span> <span class="today-total">點</span></td>
        </tr></tbody>
      </table>
      <div class="today-note">高點 ${dd.peak_close.toLocaleString()}（${dd.peak_date}）</div>`
    : "";
  el.innerHTML = `
    <div class="today-head"><span>加權指數 收盤 ${t.close.toLocaleString()}</span><b>${t.date}</b></div>
    <div class="today-value ${t.direction}">${fmtSigned(t.change_pct)}%<small>${fmtSigned(t.change_pt)} 點</small></div>
    ${body}${streakHtml}${ddHtml}`;
  addCardExport(el, "加權指數", t.date);
  wireStreakDetail(el);
  return true;
}

const fmtYi = (v: number) =>
  Math.abs(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// 連續天數：有逐日明細時天數做成按鈕，點開列出這幾天（新到舊）的金額與合計
function streakParts(
  listId: string,
  header: string,
  streak: number | undefined,
  days: { date: string; value: number }[],
) {
  const cell = days.length
    ? `<button type="button" class="today-rank today-streak-btn" aria-expanded="false"
         aria-controls="${listId}">${(streak || 0).toLocaleString()} 天</button>`
    : `<span class="today-rank">${(streak || 0).toLocaleString()} 天</span>`;
  const detail = days.length
    ? `<div class="today-streak-detail" id="${listId}" hidden>
        <table>
          <thead><tr><th>日期</th><th>${header}</th></tr></thead>
          <tbody>${days
            .slice()
            .reverse()
            .map((x) => `<tr><td>${x.date}</td><td>${fmtYi(x.value)}</td></tr>`)
            .join("")}</tbody>
          <tfoot><tr><td>合計 ${days.length} 天</td><td>${fmtYi(
            days.reduce((sum, x) => sum + x.value, 0),
          )}</td></tr></tfoot>
        </table>
      </div>`
    : "";
  return { cell, detail };
}

function wireStreakDetail(el: HTMLElement) {
  const btn = el.querySelector<HTMLElement>(".today-streak-btn");
  if (!btn) return;
  btn.addEventListener("click", () => {
    const open = btn.getAttribute("aria-expanded") !== "true";
    btn.setAttribute("aria-expanded", String(open));
    query(".today-streak-detail", el).hidden = !open;
  });
}

// 外資／投信單日買賣超（億元）＋ 在全時同方向排行的名次與連續天數
function renderTodayInstitution(
  id: string,
  name: string,
  key: InstitutionKey,
  f: TodayInstitution | null | undefined,
) {
  const el = byId(id);
  if (!f) {
    el.style.display = "none";
    return;
  }
  el.style.display = "";
  const isSell = f.direction === "sell";
  const word = isSell ? "賣超" : "買超";
  el.dataset.color = isSell ? "drop" : f.direction === "buy" ? "gain" : "";
  const r = f.ranks.all;
  const { cell: streakCell, detail } = streakParts(
    `today-streak-${id}`,
    `${word}金額（億元）`,
    f.streak,
    (f.streak_days || []).map((x) => ({ date: x.date, value: x[key] ?? 0 })),
  );
  const body =
    f.direction === "flat"
      ? `<div class="today-note">買賣超為 0，不列入排名</div>`
      : `<table>
          <thead><tr><th>${word}金額排名</th>${f.streak ? `<th>連續${word}</th>` : ""}</tr></thead>
          <tbody><tr>
            <td>${todayRankCell(r.rank, r.total)}</td>
            ${f.streak ? `<td>${streakCell}</td>` : ""}
          </tr></tbody>
        </table>${detail}`;
  el.innerHTML = `
    <div class="today-head"><span>${name}${f.direction === "flat" ? "買賣超" : word}</span>
      <span class="today-head-right"><b>${f.date}</b><button type="button" class="export-btn">⬇ PNG</button></span></div>
    <div class="today-value ${el.dataset.color}">${fmtYi(f[key] ?? 0)}<small>億元</small></div>
    ${body}`;
  // 只輸出這張卡；固定寬度，手機上輸出也是同樣版面
  query(".export-btn", el).addEventListener("click", () => {
    exportPng(el, `TAIEX_${name}${word}_${f.date}.png`, (c) => {
      c.style.width = "380px";
    });
  });
  wireStreakDetail(el);
}

const fmt2 = (v: number) =>
  v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmtSignedMinus = (v: number) => (v > 0 ? "+" : v < 0 ? "−" : "") + fmt2(Math.abs(v));

// 融資餘額增減（億元）＋ 在全時同方向排行的名次
function renderTodayMargin(margin: TodayMargin | null | undefined) {
  const el = byId("today-margin");
  if (!margin) {
    el.style.display = "none";
    return;
  }
  el.style.display = "";
  const dir = margin.change > 0 ? "gain" : margin.change < 0 ? "drop" : "";
  el.dataset.color = dir;
  const word = margin.change > 0 ? "增加" : margin.change < 0 ? "減少" : "持平";
  // 持平不排名
  const { rank, total } = margin;
  const hasRank = rank != null && total != null;
  const { cell: streakCell, detail } = streakParts(
    "today-streak-margin",
    `${word}金額（億元）`,
    margin.streak,
    (margin.streak_days || []).map((x) => ({ date: x.date, value: x.change })),
  );
  const hasStreak = !!margin.streak;
  const sl = margin.same_level;
  const slRow = (label: string, x: { date: string; balance: number; close?: number } | null | undefined) =>
    `<tr><td>${label}${x ? `<br><span class="today-total">${x.date}${x.date !== margin.date ? `<br>${daysAgo(margin.date, x.date)}` : ""}</span>` : ""}</td>
      <td>${x ? fmt2(x.balance) : "—"}</td><td>${x?.close != null ? Math.round(x.close).toLocaleString() : "—"}</td></tr>`;
  const sameLevelHtml = sl
    ? `<table class="samelevel">
        <thead><tr><th></th><th>餘額</th><th>大盤</th></tr></thead>
        <tbody>${sl.today ? slRow("今日", sl.today) : ""}${slRow("最近一次", sl.latest)}${slRow("最早一次", sl.earliest)}</tbody>
      </table>
      <div class="today-note">共 ${sl.count.toLocaleString()} 個交易日餘額在 ±1% 內（億元），不含今日</div>`
    : "";
  el.innerHTML = `
    <div class="today-head"><span>融資${word}</span><b>${margin.date}</b></div>
    <div class="today-value ${dir}">${fmtSignedMinus(margin.change)}<small>億元</small></div>
    <table>
      <thead><tr>${hasRank ? `<th>${word}排名</th>` : ""}${hasStreak ? `<th>連續${word}</th>` : ""}<th>融資餘額</th></tr></thead>
      <tbody><tr>
        ${hasRank ? `<td>${todayRankCell(rank, total)}</td>` : ""}
        ${hasStreak ? `<td>${streakCell}</td>` : ""}
        <td><span class="today-rank">${fmt2(margin.balance)}</span> <span class="today-total">億元</span></td>
      </tr></tbody>
    </table>${detail}${sameLevelHtml}`;
  addCardExport(el, `融資${word}`, margin.date);
  wireStreakDetail(el);
}

// 上市大盤融資維持率（%，以 TWSE 各股融資餘額 × 收盤價自行估算）
function renderTodayMaintenance(maint: TodayMaintenance | null | undefined) {
  const el = byId("today-maintenance");
  if (!maint) {
    el.style.display = "none";
    return;
  }
  el.style.display = "";
  const change = maint.change;
  const dir = change == null ? "" : change > 0 ? "gain" : change < 0 ? "drop" : "";
  el.dataset.color = dir;
  el.innerHTML = `
    <div class="today-head"><span>上市融資維持率</span><b>${maint.date}</b></div>
    <div class="today-value">${fmt2(maint.ratio)}<small>%</small></div>
    <table>
      <thead><tr><th>較前一交易日</th></tr></thead>
      <tbody><tr>
        <td>${
          change == null
            ? `<span class="today-total">—</span>`
            : `<span class="today-rank ${dir}">${fmtSignedMinus(change)}</span> <span class="today-total">個百分點</span>`
        }</td>
      </tr></tbody>
    </table>
    <div class="today-note">扣除 ETF，依各股融資餘額 × 收盤價 ÷ 融資金額估算</div>`;
  addCardExport(el, "融資維持率", maint.date);
}

// 相對 base 日期的「N 天前」（日曆天）
function daysAgo(base: string, d: string): string {
  const days = Math.round((Date.parse(base) - Date.parse(d)) / 86400000);
  return `${days.toLocaleString()} 天前`;
}

// 目前指數點位在歷史上出現過的最近／最早日期
function renderSameLevel(s: SameLevel | null | undefined) {
  const el = byId("today-samelevel");
  if (!s) {
    el.style.display = "none";
    return;
  }
  el.style.display = "";
  // 一個時間點一列；四欄要放進約 220px 的卡片，指數取整數（上方大字有小數）
  const ago = (d: string) => daysAgo(s.date, d);
  // 只標在今日列：今日相對「最早一次」的漲跌幅；缺價格時不顯示
  const diff = (now: number | null | undefined, then: number | null | undefined) => {
    if (now == null || !then) return "";
    const p = (now / then - 1) * 100;
    return `<br><span class="today-rank ${p > 0 ? "gain" : p < 0 ? "drop" : ""}">${fmtSigned(p, 1)}%</span>`;
  };
  const row = (label: string, x: SameLevelDay | null, note: string) =>
    `<tr><td>${label}${x ? `<br><span class="today-total">${x.date}${note}</span>` : ""}</td>
      <td>${x ? Math.round(x.close).toLocaleString() + (x === s ? diff(s.close, s.earliest?.close) : "") : "—"}</td>
      ${["0050", "00631L"]
        .map((code) => {
          const v = x?.etfs?.[code];
          return `<td>${v?.toFixed(2) ?? "—"}${x === s ? diff(v, s.earliest?.etfs?.[code]) : ""}</td>`;
        })
        .join("")}</tr>`;
  el.innerHTML = `
    <div class="today-head"><span>同點位歷史</span><b>${s.date}</b></div>
    <div class="today-value">${s.close.toLocaleString()}<small>點</small></div>
    <table class="samelevel">
      <thead><tr><th></th><th>指數</th><th>0050</th><th>00631L</th></tr></thead>
      <tbody>
        ${row("今日", s, "")}
        ${row("最近一次", s.latest, s.latest ? `<br>${ago(s.latest.date)}` : "")}
        ${row("最早一次", s.earliest, s.earliest ? `<br>${ago(s.earliest.date)}` : "")}
      </tbody>
    </table>
    <div class="today-note">共 ${s.count.toLocaleString()} 個交易日收盤在 ±1% 內，不含今日；% 為今日相對最早一次${s.count ? "" : s.all_time_high ? "（史上新高，從未到過）" : "（歷史上從未在此點位收盤，指數曾跳空越過）"}</div>`;
  addCardExport(el, "同點位歷史", s.date);
}

// 正 2 ETF 融資餘額（張）與連續增減
function renderLeveraged(list: LeveragedMargin[] | undefined) {
  const el = byId("today-leveraged");
  if (!list || !list.length) {
    el.style.display = "none";
    return;
  }
  el.style.display = "";
  const rows = list
    .map((e) => {
      const dir = e.change > 0 ? "gain" : e.change < 0 ? "drop" : "";
      const word = e.change > 0 ? "增" : e.change < 0 ? "減" : "平";
      const sum = e.streak_days.reduce((a, x) => a + x.change, 0);
      const id = `lev-detail-${e.code}`;
      const sign = (v: number) => `${v > 0 ? "+" : ""}${v.toLocaleString()}`;
      const detail = e.streak_days
        .slice()
        .reverse()
        .map((x) => `<tr><td>${x.date}</td><td class="${dir}">${sign(x.change)}</td></tr>`)
        .join("");
      const streakCell = e.streak
        ? `<button type="button" class="today-rank today-streak-btn ${dir}" aria-expanded="false" aria-controls="${id}">連${word} ${e.streak} 天</button><br><span class="today-total">${sign(sum)}</span>`
        : "—";
      return `<tr><td class="left">${e.code}<br><span class="today-total">${e.name}</span></td>
        <td>${e.balance.toLocaleString()}</td>
        <td class="${dir}">${sign(e.change)}</td>
        <td class="${dir}">${streakCell}</td></tr>
        <tr class="lev-detail" id="${id}" hidden><td colspan="4"><table><tbody>${detail}</tbody></table></td></tr>`;
    })
    .join("");
  el.innerHTML = `
    <div class="today-head"><span>正 2 ETF 融資（張）</span><b>${list[0].date}</b></div>
    <table>
      <thead><tr><th>ETF</th><th>餘額</th><th>當日增減</th><th>連續</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <div class="today-note no-export">點「連增／連減 N 天」可展開逐日明細</div>`;
  addCardExport(el, "正2融資", list[0].date, 560);
  el.querySelectorAll<HTMLElement>(".today-streak-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const open = btn.getAttribute("aria-expanded") !== "true";
      btn.setAttribute("aria-expanded", String(open));
      byId(btn.getAttribute("aria-controls") || "").hidden = !open;
    });
  });
}

// 今年以來（YTD）：加權指數、0050、四檔正 2
function renderYtd(list: YtdRow[] | undefined) {
  const el = byId("today-ytd");
  if (!list || !list.length) {
    el.style.display = "none";
    return;
  }
  el.style.display = "";
  const rows = list
    .map((r) => {
      const dir = r.ytd_pct > 0 ? "gain" : r.ytd_pct < 0 ? "drop" : "";
      const sign = r.ytd_pct > 0 ? "+" : r.ytd_pct < 0 ? "−" : "";
      return `<tr><td class="left">${r.code}<br><span class="today-total">${r.name}</span></td>
        <td>${fmt2(r.close)}</td>
        <td class="${dir}"><b>${sign}${Math.abs(r.ytd_pct).toFixed(2)}%</b></td>
        <td class="${r.dd_pct ? "drop" : ""}" title="${r.peak_date ? `高點 ${r.peak_date}` : ""}">${
          r.dd_pct == null ? "—" : r.dd_pct ? `−${Math.abs(r.dd_pct).toFixed(2)}%` : "新高"
        }</td></tr>`;
    })
    .join("");
  const year = list[0].date.slice(0, 4);
  el.innerHTML = `
    <div class="today-head"><span>${year} YTD</span><b>${list[0].date}</b></div>
    <table>
      <thead><tr><th>標的</th><th>收盤</th><th>YTD</th><th>回撤</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <div class="today-note">相對去年最後一個交易日收盤；回撤＝距歷史最高收盤<span class="no-export">（滑鼠移上看高點日期）</span>；價格報酬，不含股息</div>`;
  addCardExport(el, "YTD", list[0].date);
}

// 今年成交金額：最新一天在當年的名次（摘要卡）
function renderTodayVolume(v: YearVolume | null | undefined) {
  const el = byId("today-volume");
  if (!v) {
    el.style.display = "none";
    return;
  }
  el.style.display = "";
  // 後 10 名改從最少的算起；年初交易日少、前後 10 名重疊時，看離哪一端近
  const fromLeast = v.total - v.rank + 1;
  const isLeast = fromLeast <= 10 && fromLeast < v.rank;
  const label = isLeast ? "後 10 名（量最少）" : "排名（大到小）";
  const rank = isLeast
    ? `<span class="today-rank top">${fromLeast === 1 ? "最少" : `第 ${fromLeast} 少`}</span>
      <span class="today-total">/ ${v.total.toLocaleString()}</span>`
    : todayRankCell(v.rank, v.total);
  el.innerHTML = `
    <div class="today-head"><span>上市成交金額</span><b>${v.date}</b></div>
    <div class="today-value">${fmt2(v.value)}<small>億元</small></div>
    <table>
      <thead><tr><th>${v.year} 年${label}</th></tr></thead>
      <tbody><tr><td>${rank}</td></tr></tbody>
    </table>`;
  addCardExport(el, "成交金額", v.date);
}

// 今年成交金額最大／最小的 10 天（「量最大／最小」分頁）
function renderVolumeTable(kind: "top" | "bottom", v: YearVolume | null | undefined) {
  const tbody = byId(`t-volume-${kind}`);
  if (!v) {
    tbody.innerHTML = `<tr><td colspan="4" class="loading">無資料</td></tr>`;
    return;
  }
  byId("volume-rank-title").textContent = `${v.year} 年成交金額最大／最小 10 天`;
  const diff = (v.value / v.avg - 1) * 100;
  byId("volume-rank-note").innerHTML =
    `${v.date} 成交 <b>${fmt2(v.value)}</b> 億元，由大到小 ${todayRankCell(v.rank, v.total)}；` +
    `今年日均 ${fmt2(v.avg)} 億元，當天${diff < 0 ? "少" : "多"} ${Math.abs(diff).toFixed(1)}%`;
  tbody.innerHTML = v[kind]
    .map((x) => {
      const pct = x.change_pct;
      const dir = pct == null ? "" : pct > 0 ? "gain" : pct < 0 ? "drop" : "";
      return `<tr${x.date === v.date ? ' class="is-today"' : ""}><td>${x.rank}</td>
        <td class="date">${x.date}</td>
        <td>${Math.round(x.value).toLocaleString()}</td>
        <td class="${dir}">${pct == null ? "—" : `${fmtSigned(pct)}%`}</td></tr>`;
    })
    .join("");
}

// 今年每日成交金額長條圖，虛線為當年日均
let _volumeDailyChart: echarts.ECharts | undefined;

function renderVolumeDailyChart() {
  const v = _data?.year_volume;
  const days = v?.daily;
  if (!v || !days?.length) {
    byId("volume-daily-note").textContent = "無資料";
    return;
  }
  byId("volume-daily-title").textContent = `${v.year} 年每日成交金額`;
  const above = days.filter((d) => d.value > v.avg).length;
  byId("volume-daily-note").textContent =
    `虛線為今年日均 ${fmt2(v.avg)} 億元；${days.length} 個交易日中有 ${above} 天高於日均。紅色為當天上漲、綠色為下跌`;
  const T = chartTheme();
  let chart = _volumeDailyChart;
  if (!chart) {
    const c = echarts.init(byId("volume-daily-chart"));
    chart = c;
    _volumeDailyChart = c;
    window.addEventListener("resize", () => c.resize());
  } else {
    chart.resize();
  }
  chart.setOption(
    {
      backgroundColor: "transparent",
      textStyle: { color: T.ink2 },
      grid: { left: 64, right: 16, top: 46, bottom: 56 },
      tooltip: {
        trigger: "axis",
        confine: true, // 手機寬度時提示框不超出圖表
        axisPointer: { type: "shadow" },
        backgroundColor: T.bg,
        borderColor: T.rule,
        textStyle: { color: T.ink },
        formatter: (ps: TooltipComponentFormatterCallbackParams) => {
          const d = days[(ps as CallbackDataParams[])[0].dataIndex];
          const pct = d.change_pct == null ? "—" : `${fmtSigned(d.change_pct)}%`;
          return `${d.date}<br>成交金額 <b>${fmt2(d.value)}</b> 億元<br>較日均 ${fmtSigned((d.value / v.avg - 1) * 100, 1)}%<br>大盤 ${pct}`;
        },
      },
      dataZoom: [
        { type: "inside", start: 0, end: 100 },
        { type: "slider", start: 0, end: 100, height: 18, bottom: 6 },
      ],
      xAxis: {
        type: "category",
        data: days.map((d) => d.date.slice(5)),
        axisLine: { lineStyle: { color: T.ruleStrong } },
        axisLabel: { color: T.ink3 },
      },
      yAxis: {
        type: "value",
        name: "億元",
        nameGap: 20,
        nameTextStyle: { color: T.ink3 },
        axisLabel: { color: T.ink3 },
        splitLine: { lineStyle: { color: T.grid } },
      },
      series: [
        {
          type: "bar",
          data: days.map((d) => ({
            value: d.value,
            itemStyle: { color: (d.change_pct ?? 0) < 0 ? T.down : T.up },
          })),
          markLine: {
            symbol: "none",
            silent: true,
            data: [{ yAxis: v.avg }],
            lineStyle: { color: T.accent, type: "dashed", width: 2 },
            label: {
              position: "insideStartTop",
              formatter: `日均 ${Math.round(v.avg).toLocaleString()} 億`,
              color: T.accent,
              fontWeight: 600,
              backgroundColor: T.bg,
              padding: [2, 6],
              borderRadius: 3,
            },
          },
        },
      ],
    },
    true,
  );
}

// 國安基金歷次進出場
function renderNsf(list: NsfEpisode[] | undefined) {
  const tbody = byId("t-nsf");
  if (!list || !list.length) {
    tbody.innerHTML = `<tr><td colspan="8" class="loading">無資料</td></tr>`;
    return;
  }
  const pct = (v: number | null) => (v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(2)}%`);
  const pt = (v: number | null) => (v == null ? "—" : Math.round(v).toLocaleString());
  tbody.innerHTML = list
    .slice()
    .reverse()
    .map((e) => {
      const cls = e.profit == null ? "" : e.profit < 0 ? "drop" : "gain";
      return `<tr>
        <td class="left date">${e.entry}</td>
        <td class="left date">${e.exit ?? "進行中"}</td>
        <td>${e.amount?.toLocaleString() ?? "—"}</td>
        <td class="${cls}">${e.profit == null ? "—" : `${e.profit > 0 ? "+" : ""}${e.profit.toLocaleString()}`}</td>
        <td class="${cls}">${pct(e.return_pct)}</td>
        <td>${pt(e.entry_close)}</td>
        <td>${pt(e.exit_close)}</td>
        <td>${pct(e.index_pct)}</td>
      </tr>`;
    })
    .join("");
}

// ── 外資／投信每年買賣超 ──
type YearlyKind = "foreign" | "trust";
const YEARLY_NAMES: Record<YearlyKind, string> = { foreign: "外資", trust: "投信" };
const _yearlyCharts: Partial<Record<YearlyKind, echarts.ECharts>> = {};

const yearlyRows = (kind: YearlyKind) => (_data ? _data[`${kind}_yearly`] : undefined);

function renderYearlyTable(kind: YearlyKind, rows: InstitutionYear[] | undefined) {
  const tbody = byId(`t-${kind}-yearly`);
  if (!rows || !rows.length) {
    tbody.innerHTML = `<tr><td colspan="4" class="loading">無${YEARLY_NAMES[kind]}資料</td></tr>`;
    return;
  }
  tbody.innerHTML = rows
    .slice()
    .reverse()
    .map((r) => {
      const cls = r.net < 0 ? "drop" : "gain";
      return `<tr>
        <td class="left date">${r.year}</td>
        <td class="${cls}">${r.net > 0 ? "+" : ""}${fmt(r.net)}</td>
        <td>${r.buy_days}</td>
        <td>${r.sell_days}</td>
      </tr>`;
    })
    .join("");
}

function renderYearlyChart(kind: YearlyKind) {
  const rows = yearlyRows(kind);
  if (!rows || !rows.length) return;
  const T = chartTheme();
  let chart = _yearlyCharts[kind];
  if (!chart) {
    const c = echarts.init(byId(`${kind}-yearly-chart`));
    chart = c;
    _yearlyCharts[kind] = c;
    window.addEventListener("resize", () => c.resize());
  } else {
    chart.resize();
  }
  const name = YEARLY_NAMES[kind];
  chart.setOption(
    {
      backgroundColor: "transparent",
      textStyle: { color: T.ink2 },
      grid: { left: 64, right: 16, top: 46, bottom: 32 },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        backgroundColor: T.bg,
        borderColor: T.rule,
        textStyle: { color: T.ink },
        formatter: (ps: TooltipComponentFormatterCallbackParams) => {
          const r = rows[(ps as CallbackDataParams[])[0].dataIndex];
          const word = r.net < 0 ? "賣超" : "買超";
          return `${r.year}<br>${name}${word} <b>${fmt(Math.abs(r.net))}</b> 億<br>
            買超 ${r.buy_days} 天 · 賣超 ${r.sell_days} 天`;
        },
      },
      xAxis: {
        type: "category",
        data: rows.map((r) => String(r.year)),
        axisLine: { lineStyle: { color: T.ruleStrong } },
        axisLabel: { color: T.ink3 },
      },
      yAxis: {
        type: "value",
        name: "億元",
        nameGap: 20,
        nameTextStyle: { color: T.ink3 },
        axisLabel: { color: T.ink3 },
        splitLine: { lineStyle: { color: T.grid } },
      },
      series: [
        {
          type: "bar",
          data: rows.map((r) => ({
            value: r.net,
            itemStyle: { color: r.net < 0 ? T.down : T.up },
          })),
        },
      ],
    },
    true,
  );
}

// ── 加權指數每月漲跌 ──
let _indexMonthlyChart: echarts.ECharts | undefined;

const signedPct = (v: number | null) =>
  v == null ? "—" : `<span class="${v < 0 ? "drop" : "gain"}">${v > 0 ? "+" : ""}${v.toFixed(2)}%</span>`;

function renderIndexMonthlyTable(rows: IndexMonth[] | undefined) {
  const tbody = byId("t-index-monthly");
  if (!rows || !rows.length) {
    tbody.innerHTML = `<tr><td colspan="3" class="loading">無資料</td></tr>`;
    return;
  }
  const line = (r: IndexMonth) =>
    `<tr><td class="left date">${r.month}</td><td>${signedPct(r.pct)}</td><td>${fmt(r.close)}</td></tr>`;
  tbody.innerHTML = rows.slice().reverse().map(line).join("");
  const valid = rows.filter((r) => r.pct != null).sort((a, b) => b.pct! - a.pct!);
  byId("t-index-monthly-gain").innerHTML = valid.slice(0, 10).map(line).join("");
  byId("t-index-monthly-drop").innerHTML = valid.slice(-10).reverse().map(line).join("");
}

function renderIndexMonthlyChart() {
  const rows = _data?.index_monthly;
  if (!rows || !rows.length) return;
  const T = chartTheme();
  let chart = _indexMonthlyChart;
  if (!chart) {
    const c = echarts.init(byId("index-monthly-chart"));
    chart = c;
    _indexMonthlyChart = c;
    window.addEventListener("resize", () => c.resize());
  } else {
    chart.resize();
  }
  const startI = Math.max(0, rows.length - 60);
  chart.setOption(
    {
      backgroundColor: "transparent",
      textStyle: { color: T.ink2 },
      grid: { left: 64, right: 16, top: 46, bottom: 56 },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        backgroundColor: T.bg,
        borderColor: T.rule,
        textStyle: { color: T.ink },
        formatter: (ps: TooltipComponentFormatterCallbackParams) => {
          const r = rows[(ps as CallbackDataParams[])[0].dataIndex];
          const p = r.pct == null ? "—" : `${r.pct > 0 ? "+" : ""}${r.pct.toFixed(2)}%`;
          return `${r.month}<br>月漲跌 <b>${p}</b><br>月底收盤 ${fmt(r.close)}`;
        },
      },
      dataZoom: [
        { type: "inside", startValue: startI, endValue: rows.length - 1 },
        { type: "slider", startValue: startI, endValue: rows.length - 1, height: 18, bottom: 6 },
      ],
      xAxis: {
        type: "category",
        data: rows.map((r) => r.month),
        axisLine: { lineStyle: { color: T.ruleStrong } },
        axisLabel: { color: T.ink3 },
      },
      yAxis: {
        type: "value",
        name: "%",
        nameGap: 20,
        nameTextStyle: { color: T.ink3 },
        axisLabel: { color: T.ink3 },
        splitLine: { lineStyle: { color: T.grid } },
      },
      series: [
        {
          type: "bar",
          data: rows.map((r) => ({
            value: r.pct,
            itemStyle: { color: (r.pct ?? 0) < 0 ? T.down : T.up },
          })),
        },
      ],
    },
    true,
  );
}

// ── 正2 每年預期（大盤 × 2）vs 實際 ──
const LEVERAGE_MULTIPLE = 2;
let _leverageBarChart: echarts.ECharts | undefined;
let _leverageDailyChart: echarts.ECharts | undefined;
let _leverageYear: number | null = null;

const round2 = (v: number) => Math.round(v * 100) / 100;
const pctText = (v: number) => `${v > 0 ? "+" : ""}${v.toFixed(2)}%`;
const isCurrentYear = (r: LeverageYear) => r === _data?.leverage_yearly?.at(-1);
/** 不完整的年度加註：上市那年、還沒過完的今年 */
const leverageYearLabel = (r: LeverageYear) =>
  r.partial ? `${r.year} 上市起` : isCurrentYear(r) ? `${r.year} YTD` : String(r.year);

function leverageSummary(r: LeverageYear) {
  const index = r.index.at(-1)!;
  const expected = round2(index * LEVERAGE_MULTIPLE);
  const actual = r.etf.at(-1)!;
  return { index, expected, actual, diff: round2(actual - expected) };
}

function selectLeverageYear(year: number) {
  _leverageYear = year;
  byId<HTMLSelectElement>("leverage-year-select").value = String(year);
  renderLeverageDailyChart();
}

function renderLeverageTable(rows: LeverageYear[] | undefined) {
  const tbody = byId("t-leverage-yearly");
  if (!rows || !rows.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="loading">無資料</td></tr>`;
    return;
  }
  const latestFirst = rows.slice().reverse();
  tbody.innerHTML = latestFirst
    .map((r) => {
      const s = leverageSummary(r);
      return `<tr data-year="${r.year}">
        <td class="left date">${leverageYearLabel(r)}</td>
        <td>${signedPct(s.index)}</td>
        <td>${signedPct(s.expected)}</td>
        <td><b>${signedPct(s.actual)}</b></td>
        <td>${s.diff > 0 ? "+" : ""}${s.diff.toFixed(2)}</td>
      </tr>`;
    })
    .join("");
  if (!rows.some((r) => r.year === _leverageYear)) _leverageYear = latestFirst[0].year;
  const select = byId<HTMLSelectElement>("leverage-year-select");
  select.innerHTML = latestFirst
    .map((r) => `<option value="${r.year}">${leverageYearLabel(r)}</option>`)
    .join("");
  select.value = String(_leverageYear);
}

function renderLeverageCharts() {
  renderLeverageBarChart();
  renderLeverageDailyChart();
}

function renderLeverageBarChart() {
  const rows = _data?.leverage_yearly;
  if (!rows || !rows.length) return;
  const T = chartTheme();
  let chart = _leverageBarChart;
  if (!chart) {
    const c = echarts.init(byId("leverage-yearly-chart"));
    chart = c;
    _leverageBarChart = c;
    window.addEventListener("resize", () => c.resize());
    // 整個年份區塊都可點，不必點中長條（漲跌幅小的年份長條很矮）
    c.getZr().on("click", (e) => {
      const point = [e.offsetX, e.offsetY];
      if (!c.containPixel("grid", point)) return;
      const i = c.convertFromPixel({ xAxisIndex: 0 }, e.offsetX);
      const r = _data?.leverage_yearly?.[Number(i)];
      if (r) selectLeverageYear(r.year);
    });
  } else {
    chart.resize();
  }
  const sums = rows.map(leverageSummary);
  const label = {
    show: chart.getWidth() >= 700,
    fontSize: 10,
    formatter: (p: CallbackDataParams) => String(Math.round(Number(p.value))),
  };
  const bars = (values: number[], color: string, labelColor: string) =>
    values.map((value) => ({
      value,
      itemStyle: { color },
      label: { color: labelColor, position: value < 0 ? "bottom" : "top" },
    }));
  chart.setOption(
    {
      backgroundColor: "transparent",
      textStyle: { color: T.ink2 },
      legend: { top: 10, right: 16, textStyle: { color: T.ink2 } },
      grid: { left: 52, right: 16, top: 46, bottom: 32 },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        backgroundColor: T.bg,
        borderColor: T.rule,
        textStyle: { color: T.ink },
        formatter: (ps: TooltipComponentFormatterCallbackParams) => {
          const i = (ps as CallbackDataParams[])[0].dataIndex;
          const s = sums[i];
          return `${leverageYearLabel(rows[i])}<br>加權指數 ${pctText(s.index)}<br>
            預期 ×2 <b>${pctText(s.expected)}</b><br>實際 00631L <b>${pctText(s.actual)}</b><br>
            差距 ${s.diff > 0 ? "+" : ""}${s.diff.toFixed(2)} 個百分點`;
        },
      },
      xAxis: {
        type: "category",
        data: rows.map((r) => String(r.year)),
        // 年份固定放最下方，否則會壓在負值的長條上
        axisLine: { onZero: false, lineStyle: { color: T.ruleStrong } },
        axisTick: { show: false },
        axisLabel: { color: T.ink3 },
      },
      yAxis: {
        type: "value",
        name: "%",
        nameGap: 20,
        nameTextStyle: { color: T.ink3 },
        axisLabel: { color: T.ink3 },
        splitLine: { lineStyle: { color: T.grid } },
      },
      series: [
        {
          name: "預期（大盤 ×2）",
          type: "bar",
          barGap: "10%",
          itemStyle: { color: T.ink3 },
          label,
          data: bars(sums.map((s) => s.expected), T.ink3, T.ink3),
        },
        {
          name: "實際 00631L",
          type: "bar",
          itemStyle: { color: T.accent },
          label,
          data: bars(sums.map((s) => s.actual), T.accent, T.accent),
        },
      ],
    },
    true,
  );
}

function renderLeverageDailyChart() {
  const r = _data?.leverage_yearly?.find((x) => x.year === _leverageYear);
  if (!r) return;
  byId("leverage-daily-title").textContent = `正2 ${r.year} 年每日累積漲跌`;
  const T = chartTheme();
  let chart = _leverageDailyChart;
  if (!chart) {
    const c = echarts.init(byId("leverage-daily-chart"));
    chart = c;
    _leverageDailyChart = c;
    window.addEventListener("resize", () => c.resize());
  } else {
    chart.resize();
  }
  const expected = r.index.map((v) => round2(v * LEVERAGE_MULTIPLE));
  const line = (name: string, data: number[], color: string, width: number, type = "solid") => ({
    name,
    type: "line",
    showSymbol: false,
    data,
    itemStyle: { color },
    lineStyle: { color, width, type },
  });
  chart.setOption(
    {
      backgroundColor: "transparent",
      textStyle: { color: T.ink2 },
      legend: { top: 10, right: 16, textStyle: { color: T.ink2 } },
      grid: { left: 52, right: 16, top: 46, bottom: 32 },
      tooltip: {
        trigger: "axis",
        backgroundColor: T.bg,
        borderColor: T.rule,
        textStyle: { color: T.ink },
        formatter: (ps: TooltipComponentFormatterCallbackParams) => {
          const i = (ps as CallbackDataParams[])[0].dataIndex;
          const diff = round2(r.etf[i] - expected[i]);
          return `${r.dates[i]}${i === 0 ? "（基準日）" : ""}<br>加權指數 ${pctText(r.index[i])}<br>
            預期 ×2 <b>${pctText(expected[i])}</b><br>實際 00631L <b>${pctText(r.etf[i])}</b><br>
            差距 ${diff > 0 ? "+" : ""}${diff.toFixed(2)} 個百分點`;
        },
      },
      xAxis: {
        type: "category",
        boundaryGap: false,
        data: r.dates.map((d) => d.slice(5)),
        axisLine: { onZero: false, lineStyle: { color: T.ruleStrong } },
        axisLabel: { color: T.ink3 },
      },
      yAxis: {
        type: "value",
        name: "%",
        nameGap: 20,
        nameTextStyle: { color: T.ink3 },
        axisLabel: { color: T.ink3 },
        splitLine: { lineStyle: { color: T.grid } },
      },
      series: [
        line("加權指數", r.index, T.warn, 1.2),
        line("預期（大盤 ×2）", expected, T.ink3, 1.6, "dashed"),
        line("實際 00631L", r.etf, T.accent, 2),
      ],
    },
    true,
  );
}

byId("leverage-year-select").addEventListener("change", (e) => {
  selectLeverageYear(Number((e.target as HTMLSelectElement).value));
});
byId("t-leverage-yearly").addEventListener("click", (e) => {
  const year = (e.target as HTMLElement).closest<HTMLElement>("tr[data-year]")?.dataset.year;
  if (!year) return;
  selectLeverageYear(Number(year));
  byId("leverage-daily-title").scrollIntoView({ behavior: "smooth", block: "center" });
});

// ── 融資每月增減 ──
let _marginMonthlyChart: echarts.ECharts | undefined;

function renderMarginMonthlyTable(rows: MarginMonth[] | undefined) {
  const tbody = byId("t-margin-monthly");
  if (!rows || !rows.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="loading">無融資資料</td></tr>`;
    return;
  }
  const pct = (v: number | null) =>
    v == null ? "—" : `<span class="${v < 0 ? "drop" : "gain"}">${v > 0 ? "+" : ""}${v.toFixed(2)}%</span>`;
  tbody.innerHTML = rows
    .slice()
    .reverse()
    .map((r) => {
      const cls = r.net < 0 ? "drop" : "gain";
      return `<tr>
        <td class="left date">${r.month}</td>
        <td class="${cls}">${r.net > 0 ? "+" : ""}${fmt(r.net)}</td>
        <td>${fmt(r.balance)}</td>
        <td>${pct(r.index_pct)}</td>
        <td>${r.up_days}</td>
        <td>${r.down_days}</td>
      </tr>`;
    })
    .join("");
}

function renderMarginMonthlyChart() {
  const rows = _data?.margin_monthly;
  if (!rows || !rows.length) return;
  const T = chartTheme();
  let chart = _marginMonthlyChart;
  if (!chart) {
    const c = echarts.init(byId("margin-monthly-chart"));
    chart = c;
    _marginMonthlyChart = c;
    window.addEventListener("resize", () => c.resize());
  } else {
    chart.resize();
  }
  // 300 多個月放不下，預設只顯示最近 5 年，可拖動／縮放
  const startI = Math.max(0, rows.length - 60);
  chart.setOption(
    {
      backgroundColor: "transparent",
      textStyle: { color: T.ink2 },
      grid: { left: 64, right: 16, top: 46, bottom: 56 },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        backgroundColor: T.bg,
        borderColor: T.rule,
        textStyle: { color: T.ink },
        formatter: (ps: TooltipComponentFormatterCallbackParams) => {
          const r = rows[(ps as CallbackDataParams[])[0].dataIndex];
          const idx = r.index_pct == null ? "—" : `${r.index_pct > 0 ? "+" : ""}${r.index_pct.toFixed(2)}%`;
          return `${r.month}<br>融資${r.net < 0 ? "減少" : "增加"} <b>${fmt(Math.abs(r.net))}</b> 億<br>
            月底餘額 ${fmt(r.balance)} 億<br>大盤 ${idx}`;
        },
      },
      dataZoom: [
        { type: "inside", startValue: startI, endValue: rows.length - 1 },
        { type: "slider", startValue: startI, endValue: rows.length - 1, height: 18, bottom: 6 },
      ],
      xAxis: {
        type: "category",
        data: rows.map((r) => r.month),
        axisLine: { lineStyle: { color: T.ruleStrong } },
        axisLabel: { color: T.ink3 },
      },
      yAxis: {
        type: "value",
        name: "億元",
        nameGap: 20,
        nameTextStyle: { color: T.ink3 },
        axisLabel: { color: T.ink3 },
        splitLine: { lineStyle: { color: T.grid } },
      },
      series: [
        {
          type: "bar",
          data: rows.map((r) => ({
            value: r.net,
            itemStyle: { color: r.net < 0 ? T.down : T.up },
          })),
        },
      ],
    },
    true,
  );
}

const YEARLY_KINDS: YearlyKind[] = ["foreign", "trust"];
const currentYearlyKind = () => YEARLY_KINDS.find((k) => currentType === `${k}-yearly`);

window.addEventListener("themechange", () => {
  const kind = currentYearlyKind();
  if (kind) renderYearlyChart(kind);
  if (currentType === "margin-monthly") renderMarginMonthlyChart();
  if (currentType === "index-monthly") renderIndexMonthlyChart();
  if (currentType === "leverage-yearly") renderLeverageCharts();
  if (currentType === "volume-daily") renderVolumeDailyChart();
});

function renderToday(data: TaiexData) {
  const ok = renderTodayIndex(data.today);
  renderTodayInstitution("today-foreign", "外資", "foreign_net", data.today_foreign);
  renderTodayInstitution("today-trust", "投信", "trust_net", data.today_trust);
  renderTodayMargin(data.today_margin && data.today_margin.margin);
  renderTodayMaintenance(data.today_margin && data.today_margin.maintenance);
  renderSameLevel(data.same_level);
  renderYtd(data.ytd);
  renderLeveraged(data.leveraged_margin);
  renderTodayVolume(data.year_volume);
  renderVolumeTable("top", data.year_volume);
  renderVolumeTable("bottom", data.year_volume);
  renderNsf(data.nsf);
  byId("today").classList.toggle("ready", ok);
}

async function fetchData() {
  try {
    const res = await fetch("data/data.json");
    const data: TaiexData = await res.json();
    const err = byId("error-banner");
    if (data.error) {
      err.style.display = "block";
      err.textContent = "資料更新失敗：" + data.error;
      return;
    }
    err.style.display = "none";
    byId("last-updated").textContent = data.last_updated || "—";

    _data = data;
    if (data.data_start) {
      const allBtn = document.querySelector('.period-btn[data-period="all"]');
      if (allBtn) allBtn.textContent = `全時（${data.data_start}～）`;
    }
    if (data.foreign_data_start) {
      query("#panel-foreign-sells-all h2").textContent =
        `歷史全時（${data.foreign_data_start}～）外資賣超前 10 名`;
      query("#panel-foreign-buys-all h2").textContent =
        `歷史全時（${data.foreign_data_start}～）外資買超前 10 名`;
    }
    if (data.trust_data_start) {
      query("#panel-trust-sells-all h2").textContent =
        `歷史全時（${data.trust_data_start}～）投信賣超前 10 名`;
      query("#panel-trust-buys-all h2").textContent =
        `歷史全時（${data.trust_data_start}～）投信買超前 10 名`;
    }
    if (data.margin_data_start) {
      [
        ["increases", "增加"],
        ["decreases", "減少"],
      ].forEach(([kind, word]) => {
        query(`#panel-margin-${kind}-all h2`).textContent =
          `歷史全時（${data.margin_data_start}～）融資${word}前 10 名`;
      });
    }
    Object.keys(STATS_PANELS).forEach((key) => {
      renderStatsPanel(key, STATS_PANELS[key].getStats(data));
    });
    renderToday(data);
    renderStreaks(data.streaks);
    YEARLY_KINDS.forEach((k) => renderYearlyTable(k, data[`${k}_yearly`]));
    renderMarginMonthlyTable(data.margin_monthly);
    renderIndexMonthlyTable(data.index_monthly);
    renderLeverageTable(data.leverage_yearly);
    if (currentType === "margin-monthly") renderMarginMonthlyChart();
    if (currentType === "index-monthly") renderIndexMonthlyChart();
    if (currentType === "leverage-yearly") renderLeverageCharts();
    if (currentType === "volume-daily") renderVolumeDailyChart();
    const yearlyKind = currentYearlyKind();
    if (yearlyKind) renderYearlyChart(yearlyKind);
    Object.entries(TABLE_CONFIG).forEach(([id, cfg]) => {
      renderTable(
        id,
        sortedRows(data[cfg.key], _sortState[id] || "original"),
        cfg.fn,
        cfg.cls,
        cfg.cols,
      );
    });
  } catch (e) {
    console.error(e);
  }
}

// 不分期間的分頁：隱藏期間與欄位切換列
const NO_PERIOD_TYPES = new Set(["stats", "index-monthly", "margin-monthly", "foreign-yearly", "trust-yearly", "leverage-yearly", "nsf", "volume-daily", "volume-rank"]);

function switchPanel() {
  const target = NO_PERIOD_TYPES.has(currentType)
    ? `panel-${currentType}`
    : `panel-${currentType}-${currentPeriod}`;
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
  byId(target).classList.add("active");
  // K 線面板是各分頁共用的，切換分頁時關掉，避免留著上一個分頁點開的圖
  closeDropChart();
  // 圖表要在面板顯示後才初始化，隱藏時 ECharts 量不到尺寸
  const kind = currentYearlyKind();
  if (kind) renderYearlyChart(kind);
  if (currentType === "margin-monthly") renderMarginMonthlyChart();
  if (currentType === "index-monthly") renderIndexMonthlyChart();
  if (currentType === "leverage-yearly") renderLeverageCharts();
  if (currentType === "volume-daily") renderVolumeDailyChart();
}

document.querySelectorAll<HTMLElement>(".type-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".type-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    currentType = btn.dataset.type!;
    const noPeriod = NO_PERIOD_TYPES.has(currentType);
    byId("period-row").style.display = noPeriod ? "none" : "";
    byId("col-toggle-bar").style.display = noPeriod ? "none" : "";
    switchPanel();
  });
});

document.querySelectorAll<HTMLElement>(".period-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".period-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    currentPeriod = btn.dataset.period!;
    switchPanel();
  });
});

async function hourlyRefresh() {
  await fetchData();
  setTimeout(hourlyRefresh, REFRESH_MS);
}

fetchData();
setTimeout(hourlyRefresh, REFRESH_MS);

// ── 欄位 toggle ──
const COL_TOGGLES = [
  { cls: "col-close", label: "收盤指數", on: false },
  { cls: "col-prev", label: "前日收盤", on: false },
  { cls: "col-pct", label: "漲跌幅%", on: true },
  { cls: "recovery", label: "回升／回落天數", on: true },
  { cls: "col-event", label: "事件", on: false },
];
(function initColToggles() {
  const bar = byId("col-toggle-bar");
  COL_TOGGLES.forEach((t) => {
    if (!t.on) document.body.classList.add("hide-" + t.cls);
    const btn = document.createElement("button");
    btn.className = "col-chip" + (t.on ? " on" : "");
    btn.textContent = t.label;
    btn.addEventListener("click", () => {
      const nowOn = btn.classList.toggle("on");
      document.body.classList.toggle("hide-" + t.cls, !nowOn);
    });
    bar.appendChild(btn);
  });
})();

// 匯出 PNG 用：把卡片撐到表格完整寬度（依目前勾選的欄位）
function fitExportWidth(el: HTMLElement) {
  // 並排的表格會各自撐滿寬度，量出來的總寬過大；這類卡片直接指定輸出寬度
  if (el.dataset.exportWidth) {
    el.style.width = `${el.dataset.exportWidth}px`;
    return;
  }
  const tables = el.querySelectorAll("table");
  // 長說明文字會把卡片撐得很寬、表格字變很小；量寬度時先拿掉，讓它依表格寬度換行
  const notes = el.querySelectorAll<HTMLElement>(".leverage-note");
  notes.forEach((n) => (n.style.display = "none"));
  let fullW;
  if (tables.length > 1) {
    // 並排多表格（如連續漲跌卡片）：讓每個表格依自身內容寬度顯示，
    // 否則 flex:1 會平分寬度，寬的表格會被裁掉右側欄位
    let sum = 0;
    tables.forEach((t) => {
      const w = t.scrollWidth;
      const flexItem = t.closest(".table-wrap")?.parentElement;
      if (flexItem) {
        flexItem.style.flex = "none";
        flexItem.style.width = w + "px";
      }
      sum += w;
    });
    fullW = sum + 60;
  } else {
    fullW = (tables[0] ? tables[0].scrollWidth : el.scrollWidth) + 40;
  }
  notes.forEach((n) => (n.style.display = ""));
  el.style.width = fullW + "px";
}

// ── 排序按鈕（僅套用在有對應 TABLE_CONFIG 的排行表格）與匯出 PNG 按鈕 ──
document.querySelectorAll<HTMLElement>(".card-header").forEach((header) => {
  const card = header.closest<HTMLElement>(".card")!;
  const tbodyId = card.querySelector("tbody")?.id ?? "";

  if (TABLE_CONFIG[tbodyId]) {
    _sortState[tbodyId] = "original";

    const sortBtn = document.createElement("button");
    sortBtn.className = "sort-btn";
    sortBtn.textContent = SORT_LABELS.original;
    sortBtn.addEventListener("click", () => {
      const cur = _sortState[tbodyId];
      const next = SORT_MODES[(SORT_MODES.indexOf(cur) + 1) % SORT_MODES.length];
      _sortState[tbodyId] = next;
      sortBtn.textContent = SORT_LABELS[next];
      if (_data) {
        const cfg = TABLE_CONFIG[tbodyId];
        renderTable(tbodyId, sortedRows(_data[cfg.key], next), cfg.fn, cfg.cls, cfg.cols);
      }
    });
    header.appendChild(sortBtn);
  }

  const btn = document.createElement("button");
  btn.className = "export-btn";
  btn.textContent = "⬇ PNG";
  btn.addEventListener("click", () => {
    const title = query("h2", card).textContent!.trim();
    // 年度／月度分頁：只輸出上方長條圖（ECharts 直接輸出圖片，不含下面的表格與縮放條）
    const chartEl = card.querySelector<HTMLElement>(".yearly-chart");
    const chart = chartEl && echarts.getInstanceByDom(chartEl);
    if (chart) {
      const a = document.createElement("a");
      a.download = `TAIEX_${title}.png`;
      a.href = chart.getDataURL({
        pixelRatio: 3,
        backgroundColor: chartTheme().bg,
        excludeComponents: ["dataZoom"],
      });
      a.click();
      return;
    }
    exportPng(card, `TAIEX_${title}.png`, fitExportWidth);
  });
  header.appendChild(btn);
});

// ── K 線圖（跌幅/跌點/漲幅/漲點/外資賣超點擊） ──
let _dropChart: echarts.ECharts | null = null;
let _activeDropRow: HTMLElement | null = null;

document.addEventListener("click", (e) => {
  const tr = (e.target as Element).closest<HTMLElement>("tr.clickable-drop");
  if (!tr) return;
  const r: DayRecord = JSON.parse(decodeURIComponent(tr.dataset.drop!));
  if (_activeDropRow) _activeDropRow.classList.remove("active");
  _activeDropRow = tr;
  tr.classList.add("active");
  openDropChart(r);
});

let _bears: Bear[] | null = null;
async function loadBears(): Promise<Bear[]> {
  if (_bears) return _bears;
  const resp = await fetch("data/bear.json");
  const data: BearData = await resp.json();
  if (data.error) throw new Error(data.error);
  _bears = data.bears || [];
  return _bears;
}

function closeDropChart() {
  byId("chart-outer").style.display = "none";
  if (_activeDropRow) {
    _activeDropRow.classList.remove("active");
    _activeDropRow = null;
  }
}

function openDropChart(r: DayRecord) {
  const outer = byId("chart-outer");
  outer.style.display = "block";
  const isGain = "fallback_days" in r;
  byId("legend-day-dot").className = "legend-dot " + (isGain ? "up" : "down");
  byId("legend-day").textContent = isGain ? "大漲當日" : "跌幅當日";
  byId("legend-after-dot").className = "legend-dot " + (isGain ? "down" : "up");
  byId("legend-after").textContent = isGain ? "回落期間" : "回升期間";
  byId("chart-info").textContent =
    `${r.date}  ${r.change_pct < 0 ? "跌幅" : "漲幅"} ${r.change_pct.toFixed(2)}%  ` +
    (r.foreign_net != null ? `外資 ${fmt(r.foreign_net)} 億  ` : "") +
    (r.trust_net != null ? `投信 ${fmt(r.trust_net)} 億  ` : "") +
    (r.margin_change != null
      ? `融資 ${r.margin_change > 0 ? "+" : ""}${fmt(r.margin_change)} 億  `
      : "") +
    `前收 ${fmt(r.prev_close)} → 收 ${fmt(r.close)}` +
    (r.event ? `  ｜${r.event}` : "");
  const loading = byId("chart-loading");
  loading.style.display = "block";
  byId("chart-container").style.display = "none";
  Promise.all([loadOhlc(), loadBears()])
    .then(([ohlc, bears]) => {
      // 載入期間已切換分頁（面板被關掉）就不畫
      if (outer.style.display === "none") return;
      loading.style.display = "none";
      byId("chart-container").style.display = "block";
      renderDropChart(r, ohlc, bears);
      outer.scrollIntoView({ behavior: "smooth", block: "nearest" });
    })
    .catch((err: Error) => {
      loading.textContent = "K 線載入失敗：" + err.message;
    });
}

let _lastDropChartArgs: [DayRecord, Ohlc, Bear[]] | null = null;
window.addEventListener("themechange", () => {
  if (_dropChart && _lastDropChartArgs) renderDropChart(..._lastDropChartArgs);
});

function renderDropChart(r: DayRecord, ohlc: Ohlc, bears: Bear[]) {
  _lastDropChartArgs = [r, ohlc, bears];
  const T = chartTheme();
  const dates = ohlc.dates;
  const O = ohlc.open,
    H = ohlc.high,
    L = ohlc.low,
    C = ohlc.close;
  const vixRaw = ohlc.vix || [];
  const candleData = dates.map((_, i) => [O[i], C[i], L[i], H[i]]);
  const vixData = dates.map((_, i) => vixRaw[i] ?? null);

  const dropIdx = dates.indexOf(r.date);
  if (dropIdx < 0) return;

  // 大跌日找回升日（第一個 close >= prev_close）；大漲日找回落日（第一個 close <= prev_close）
  const isGain = "fallback_days" in r;
  let recoveryDate: string | null = null;
  for (let i = dropIdx + 1; i < dates.length; i++) {
    if (isGain ? C[i] <= r.prev_close : C[i] >= r.prev_close) {
      recoveryDate = dates[i];
      break;
    }
  }
  const nextDate = dates[dropIdx + 1] || null;

  // markArea：空頭區間底色（先畫，讓當日跌幅／回升標記疊在上層）
  const markData: MarkAreaPair[] = (bears || []).map((b) => [
    { xAxis: b.peak_date, itemStyle: { color: T.accentSoft } },
    { xAxis: b.recovery_date || b.trough_date },
  ]);
  markData.push([
    { xAxis: r.date, itemStyle: { color: isGain ? T.upLine : T.downLine } },
    { xAxis: nextDate || r.date },
  ]);
  if (recoveryDate && nextDate) {
    markData.push([
      { xAxis: nextDate, itemStyle: { color: isGain ? T.downSoft : T.upSoft } },
      { xAxis: recoveryDate },
    ]);
  }

  // 縮放範圍
  const bufPre = 60,
    bufPost = 60;
  const startI = Math.max(0, dropIdx - bufPre);
  const recIdx = recoveryDate ? dates.indexOf(recoveryDate) : -1;
  const endI =
    recIdx >= 0
      ? Math.min(dates.length - 1, recIdx + bufPost)
      : Math.min(dates.length - 1, dropIdx + 250);
  const zoomS = (startI / dates.length) * 100;
  const zoomE = (endI / dates.length) * 100;

  const option: KlineOption = {
    animation: false,
    backgroundColor: T.bg,
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: [
      { left: "7%", right: "3%", top: "6%", bottom: "42%" },
      { left: "7%", right: "3%", top: "66%", bottom: "12%" },
    ],
    xAxis: [
      {
        type: "category",
        data: dates,
        boundaryGap: true,
        gridIndex: 0,
        axisLabel: { show: false },
        axisLine: { lineStyle: { color: T.rule } },
        axisTick: { show: false },
      },
      {
        type: "category",
        data: dates,
        boundaryGap: true,
        gridIndex: 1,
        axisLabel: {
          formatter: (v: string) => v.slice(0, 7),
          fontSize: 10,
          rotate: 30,
          color: T.ink3,
        },
        axisLine: { lineStyle: { color: T.rule } },
        axisTick: { lineStyle: { color: T.rule } },
      },
    ],
    yAxis: [
      {
        type: "value",
        scale: true,
        gridIndex: 0,
        splitLine: { lineStyle: { color: T.rule } },
        axisLabel: {
          formatter: (v: number) => v.toLocaleString(),
          fontSize: 11,
          color: T.ink3,
        },
      },
      {
        type: "value",
        scale: true,
        gridIndex: 1,
        splitLine: { lineStyle: { color: T.grid } },
        axisLabel: { fontSize: 10, color: T.ink3 },
        name: "VIX",
        nameTextStyle: { color: T.warn, fontSize: 10 },
      },
    ],
    series: [
      {
        type: "candlestick",
        data: candleData,
        xAxisIndex: 0,
        yAxisIndex: 0,
        itemStyle: {
          color: T.candleUp,
          color0: T.candleDown,
          borderColor: T.candleUp,
          borderColor0: T.candleDown,
          borderWidth: 1,
        },
        markArea: { silent: true, data: markData },
      },
      {
        type: "line",
        name: "VIX",
        data: vixData,
        xAxisIndex: 1,
        yAxisIndex: 1,
        symbol: "none",
        lineStyle: { color: T.warn, width: 1.5 },
        areaStyle: { color: T.warnSoft },
        connectNulls: false,
        markLine: {
          silent: true,
          symbol: "none",
          lineStyle: {
            color: T.warn,
            type: "dashed",
            width: 1,
            opacity: 0.4,
          },
          label: { fontSize: 11, color: T.warn, position: "end" },
          data: [
            { yAxis: 30, name: "30" },
            { yAxis: 40, name: "40" },
          ],
        },
      },
    ],
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "cross", crossStyle: { color: T.ink3 } },
      backgroundColor: T.bg,
      borderColor: T.rule,
      textStyle: { color: T.ink, fontSize: 13 },
      position(point, _params, dom, _rect, size) {
        const [px] = point;
        const [cw, ch] = size.viewSize;
        const dw = (dom as HTMLElement).offsetWidth || 100;
        const x = px + dw + 16 > cw ? px - dw - 8 : px + 12;
        return [x, ch * 0.08];
      },
      formatter(params) {
        const list = params as CallbackDataParams[];
        const p = list.find((x) => x.seriesType === "candlestick");
        const v = list.find((x) => x.seriesName === "VIX");
        if (!p) return "";
        const [o, c] = p.value as number[];
        const cc = c >= o ? T.candleUp : T.candleDown;
        const vix = v?.value as number | null | undefined;
        const vStr =
          vix != null ? `<br/><span style="color:${T.warn}">VIX ${vix.toFixed(1)}</span>` : "";
        const ev = (ohlc.events || {})[p.name];
        const evStr = ev ? `<br/><span style="color:${T.event};font-weight:600">${ev}</span>` : "";
        return `<span style="color:${T.ink3};font-size:12px">${p.name}</span><br/><span style="color:${cc}">${c.toFixed(2)}</span>${vStr}${evStr}`;
      },
    },
    dataZoom: [
      { type: "inside", xAxisIndex: [0, 1], start: zoomS, end: zoomE },
      {
        type: "slider",
        xAxisIndex: [0, 1],
        bottom: "3%",
        height: 20,
        start: zoomS,
        end: zoomE,
        borderColor: T.rule,
        fillerColor: isGain ? T.upSoft : T.downSoft,
        handleStyle: { color: isGain ? T.up : T.down },
        textStyle: { fontSize: 10, color: T.ink3 },
      },
    ],
  };

  // 事件帶（K 線與 VIX 之間，見 kline-events.ts）；會調整 grid 版面
  const container = byId("chart-container");
  const eventItems = addEventBand(option, T, ohlc, dates, C, r.date, container.clientHeight);

  if (!_dropChart) {
    const chart = echarts.init(container);
    _dropChart = chart;
    window.addEventListener("resize", () => chart.resize());
  }
  _dropChart.setOption(option, true);
  _dropChart.resize();
  layoutEventLabels(_dropChart, eventItems);
}

// HTML 裡的 onclick 會呼叫這些函式，模組內的函式預設不是全域的
Object.assign(window, { closeStatsDetail, closeDropChart });
