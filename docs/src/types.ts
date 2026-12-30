/* docs/data/*.json 的資料格式，對應 scripts/generate_static.py 的輸出。
   Python 端改了欄位，這裡要跟著改，前端才會在編譯時發現不一致。 */

export type Period = "5y" | "10y" | "20y" | "all";

/* ── data.json ── */

/* 單日排行（漲跌幅、漲跌點、外資、融資）共用欄位 */
export interface DayRecord {
  rank: number;
  date: string;
  close: number;
  prev_close: number;
  change_pct: number;
  change_pt: number;
  event: string;
  /* 跌幅類：回升天數（null = 尚未回升） */
  recovery_days?: number | null;
  /* 漲幅類：回落天數（null = 尚未回落）；有這個欄位就是漲幅類 */
  fallback_days?: number | null;
  /* 外資排行才有（億元） */
  foreign_net?: number;
  /* 投信排行才有（億元） */
  trust_net?: number;
  /* 融資排行才有（億元） */
  margin_change?: number;
  margin_balance?: number;
}

export interface ForeignRecord extends DayRecord {
  foreign_net: number;
}

export interface TrustRecord extends DayRecord {
  trust_net: number;
}

export interface MarginRecord extends DayRecord {
  margin_change: number;
  margin_balance: number;
}

type DayRankingKey = `${"drops" | "gains" | "drops_pt" | "gains_pt"}_${Period}`;
type ForeignRankingKey = `foreign_${"sells" | "buys"}_${Period}`;
type TrustRankingKey = `trust_${"sells" | "buys"}_${Period}`;
type MarginRankingKey = `margin_${"increases" | "decreases"}_${Period}`;

export type Rankings = { [K in DayRankingKey]?: DayRecord[] } & {
  [K in ForeignRankingKey]?: ForeignRecord[];
} & { [K in TrustRankingKey]?: TrustRecord[] } & { [K in MarginRankingKey]?: MarginRecord[] };

export type RankingKey = keyof Rankings;

/* 大跌／大漲／跌破均線後的個別事件 */
export interface PostEvent {
  date: string;
  return_pct: number;
  drop_pct?: number;
  gain_pct?: number;
  touch_pct?: number;
  vix?: number;
  change_bp?: number;
}

/* 節日連假（中秋、過年、端午）的個別事件 */
export interface HolidayEvent {
  festival_date: string;
  holiday_start: string;
  holiday_end: string;
  holiday_days: number;
  buy_date: string;
  sell_date: string;
  buy_close: number;
  sell_close: number;
  return_pct: number;
}

/* 聖誕節前／跨年前一個交易日買進的個別事件（date 為買進日） */
export interface ChristmasEvent {
  date: string;
  sell_date: string;
  buy_close: number;
  sell_close: number;
  return_pct: number;
}

export interface Horizon<E = PostEvent | HolidayEvent> {
  days: number;
  avg_return_pct: number | null;
  median_return_pct: number;
  win_rate_pct: number;
  sample_size: number;
  events?: E[];
}

export interface Stats<E = PostEvent | HolidayEvent> {
  threshold?: number;
  ma_window?: number;
  sample_size: number;
  horizons: Horizon<E>[];
}

export interface Streak {
  direction: "up" | "down";
  start_date: string;
  end_date: string;
  days: number;
  cumulative_pct: number;
}

/* 外資／投信每年買賣超合計（億元） */
export interface IndexMonth {
  month: string;
  close: number;
  pct: number | null;
}

export interface MarginMonth {
  month: string;
  net: number;
  balance: number;
  up_days: number;
  down_days: number;
  index_pct: number | null;
}

export interface InstitutionYear {
  year: number;
  net: number;
  buy_days: number;
  sell_days: number;
}

export interface TodayIndex {
  date: string;
  close: number;
  change_pct: number;
  change_pt: number;
  direction: "drop" | "gain" | "flat";
  ranks: { all: { pct: number; pt: number; total: number } };
  streak?: number;
  streak_pt?: number;
  streak_pct?: number;
  streak_days?: { date: string; change_pt: number; change_pct: number }[];
  drawdown?: { peak_date: string; peak_close: number; pct: number; pt: number };
}

/* 外資用 foreign_net、投信用 trust_net 欄位（億元） */
export type InstitutionKey = "foreign_net" | "trust_net";

export type TodayInstitution = {
  date: string;
  direction: "sell" | "buy" | "flat";
  ranks: { all: { rank: number; total: number } };
  streak: number;
  streak_days?: ({ date: string } & Partial<Record<InstitutionKey, number>>)[];
} & Partial<Record<InstitutionKey, number>>;

export interface TodayMargin {
  date: string;
  balance: number;
  change: number;
  /* 持平時不排名 */
  rank: number | null;
  total: number | null;
  streak?: number;
  streak_days?: { date: string; change: number }[];
  same_level?: {
    count: number;
    today?: { date: string; balance: number; close?: number };
    latest: { date: string; balance: number; close?: number } | null;
    earliest: { date: string; balance: number; close?: number } | null;
  };
}

export interface NsfEpisode {
  no: number;
  entry: string;
  exit: string | null; // null = 尚未退場（amount／profit／return_pct 也是 null）
  amount: number | null;
  profit: number | null;
  return_pct: number | null;
  entry_close: number | null;
  exit_close: number | null;
  index_pct: number | null;
}

export interface SameLevel {
  date: string;
  close: number;
  etfs?: Record<string, number | null>;
  count: number;
  all_time_high?: boolean;
  latest: SameLevelDay | null;
  earliest: SameLevelDay | null;
}

export interface SameLevelDay {
  date: string;
  close: number;
  etfs?: Record<string, number | null>;
}

export interface YtdRow {
  code: string;
  name: string;
  date: string;
  close: number;
  base_date: string;
  base_close: number;
  ytd_pct: number;
  peak_date?: string;
  dd_pct?: number;
}

/** 每年加權指數與 00631L 相對基準日的累積漲跌幅（%）；陣列第一筆是基準日（0%） */
export interface LeverageYear {
  year: number;
  /** ETF 上市那年：從上市後第一筆收盤起算，不是完整年度 */
  partial: boolean;
  dates: string[];
  index: number[];
  etf: number[];
}

export interface LeveragedMargin {
  code: string;
  name: string;
  date: string;
  balance: number;
  change: number;
  streak: number;
  streak_days: { date: string; change: number }[];
}

export interface TodayMaintenance {
  date: string;
  ratio: number;
  change: number | null;
}

export interface VolumeDay {
  rank: number;
  date: string;
  value: number;
  change_pct: number | null;
}

/* 最新交易日成交金額在當年的名次，與當年最大／最小的 10 天（億元） */
export interface YearVolume {
  date: string;
  year: number;
  value: number;
  avg: number;
  rank: number;
  total: number;
  top: VolumeDay[];
  bottom: VolumeDay[];
  /* 當年每個交易日，由舊到新 */
  daily: Omit<VolumeDay, "rank">[];
}

export type MaWindow = "ma20" | "ma60" | "ma120" | "ma240" | "ma1200" | "ma2400";

export interface TaiexData extends Rankings {
  ytd?: YtdRow[];
  last_updated?: string;
  error?: string | null;
  data_start?: string;
  foreign_data_start?: string;
  trust_data_start?: string;
  margin_data_start?: string;
  post_drop_stats?: Stats<PostEvent>;
  post_vix30_stats?: Stats<PostEvent>;
  post_vix40_stats?: Stats<PostEvent>;
  post_gain_stats?: Stats<PostEvent>;
  ma_touch_stats?: Partial<Record<MaWindow, Stats<PostEvent>>>;
  mid_autumn_stats?: Stats<HolidayEvent>;
  lunar_new_year_stats?: Stats<HolidayEvent>;
  dragon_boat_stats?: Stats<HolidayEvent>;
  fed_hike_stats?: Stats<PostEvent>;
  fed_cut_stats?: Stats<PostEvent>;
  christmas_stats?: Stats<ChristmasEvent>;
  year_end_stats?: Stats<ChristmasEvent>;
  year_volume?: YearVolume | null;
  streaks?: { up?: Streak[]; down?: Streak[] };
  index_monthly?: IndexMonth[];
  margin_monthly?: MarginMonth[];
  foreign_yearly?: InstitutionYear[];
  trust_yearly?: InstitutionYear[];
  nsf?: NsfEpisode[];
  same_level?: SameLevel | null;
  leveraged_margin?: LeveragedMargin[];
  leverage_yearly?: LeverageYear[];
  today?: TodayIndex | null;
  today_foreign?: TodayInstitution | null;
  today_trust?: TodayInstitution | null;
  today_margin?: {
    margin: TodayMargin | null;
    maintenance: TodayMaintenance | null;
  } | null;
}

/* ── bear.json ── */

export interface Bear {
  peak_date: string;
  peak_value: number;
  trough_date: string;
  trough_value: number;
  drop_pct: number;
  bear_days?: number;
  recovery_date: string | null;
  recovery_days: number | null;
  event?: string;
}

export interface DistanceToBear {
  as_of_date: string;
  current_close: number;
  current_low?: number | null;
  peak_date: string;
  peak_value: number;
  current_drawdown_pct: number;
  bear_threshold_pct: number;
  bear_threshold_value: number;
  points_to_bear: number;
  pct_to_bear: number;
  is_bear_market: boolean;
  bear_since?: string | null;
}

export interface VixSpike {
  date: string;
  vix: number;
  close: number;
  peak_date: string;
  peak_value: number;
  drawdown_pct: number;
  trough_date: string;
  trough_value: number;
  max_drawdown_pct: number;
  further_pct: number;
  days_to_trough: number;
  ongoing: boolean;
}

export interface BearData {
  bears?: Bear[];
  vix_spikes?: VixSpike[];
  vix_spikes_40?: VixSpike[];
  distance_to_bear?: DistanceToBear | null;
  last_updated?: string;
  error?: string | null;
}

/* ── ohlc.json ── */

/* 檔案裡 dates 存成相對 date_epoch 的天數偏移，loadOhlc() 會還原成 YYYY-MM-DD */
export interface OhlcFile {
  date_epoch?: string;
  dates: (number | string)[];
  open: number[];
  high: number[];
  low: number[];
  close: number[];
  vix?: (number | null)[];
  events?: Record<string, string>;
  event_short?: Record<string, string>;
  last_updated?: string;
  error?: string | null;
}

export interface Ohlc extends Omit<OhlcFile, "dates"> {
  dates: string[];
}

/* ── dca.json ── */

export interface DcaPerformance {
  invested?: number;
  shares: number | null;
  market_value: number | null;
  return_rate: number | null;
  irr: number | null;
  max_drawdown: number | null;
  calmar: number | null;
}

export interface DcaResult {
  ticker: string;
  name: string;
  monthly_amount: number;
  invested: number | null;
  months: number;
  start_date: string;
  end_date: string;
  last_price: number | null;
  market_cap: number | null;
  tags?: string[];
  reinvest: DcaPerformance;
}

export interface DipCompare {
  ticker: string;
  name: string;
  tags?: string[];
  dip_trigger_count: number;
  baseline: DcaPerformance;
  dip_buy: DcaPerformance;
}

export interface YearlyResult {
  ticker: string;
  name: string;
  tags?: string[];
  by_year: Record<string, { irr: number | null; return_rate: number | null; months: number } | undefined>;
}

export interface Yearly {
  years: number[];
  ytd_year: number | null;
  results: YearlyResult[];
}

export type DcaPeriod = "10y" | "5y" | "crash_10y" | "crash_5y" | "covid" | "dotcom" | "gfc" | "ytd";

export type DcaData = { [K in DcaPeriod as `results_${K}`]?: DcaResult[] } & {
  dip_compare?: { [K in DcaPeriod]?: DipCompare[] };
  yearly?: Yearly;
  last_updated?: string;
  error?: string | null;
};
