/* K 線資料載入（index.html / bear.html 共用） */
import type { Ohlc, OhlcFile } from "./types";

/* ohlc.json 的 dates 為相對 epochStr（YYYY-MM-DD）的整數天數偏移，還原成 YYYY-MM-DD 字串 */
export function offsetsToISODates(epochStr: string, offsets: number[]): string[] {
  const [y, m, d] = epochStr.split("-").map(Number);
  const epoch = Date.UTC(y, m - 1, d);
  const DAY_MS = 86400000;
  return offsets.map((o) => new Date(epoch + o * DAY_MS).toISOString().slice(0, 10));
}

let _ohlc: Ohlc | null = null;

export async function loadOhlc(): Promise<Ohlc> {
  if (_ohlc) return _ohlc;
  const resp = await fetch("data/ohlc.json");
  const data: OhlcFile = await resp.json();
  if (data.error) throw new Error(data.error);
  const dates =
    data.date_epoch && typeof data.dates[0] === "number"
      ? offsetsToISODates(data.date_epoch, data.dates as number[])
      : (data.dates as string[]);
  _ohlc = { ...data, dates };
  return _ohlc;
}

/** 10 年線＝2400 日均線（與首頁「跌破 2400 日均線」統計同一定義） */
export const TEN_YEAR_DAYS = 2400;

/* 與 closes 對齊的簡單移動平均；資料不足 days 天的位置為 null */
export function movingAverage(closes: number[], days: number): (number | null)[] {
  let sum = 0;
  return closes.map((c, i) => {
    sum += c;
    if (i >= days) sum -= closes[i - days];
    return i >= days - 1 ? sum / days : null;
  });
}
