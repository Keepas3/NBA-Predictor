// Formatting and date helpers. NBA dates are US Eastern dates (as ESPN files them).

export function etDate(now: Date = new Date()): string {
  // en-CA formats as YYYY-MM-DD
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
}

export function shiftDate(date: string, days: number): string {
  const d = new Date(`${date}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

export function longDate(date: string): string {
  return new Date(`${date}T12:00:00Z`).toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric", timeZone: "UTC" });
}

export function shortDate(date: string): string {
  return new Date(`${date}T12:00:00Z`).toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
}

export function tipTime(iso: string | null): string {
  if (!iso) return "TBD";
  return new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

export function dateTime(iso: string | null): string {
  if (!iso) return "";
  return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

export function pct(p: number | null | undefined, digits = 0): string {
  if (p === null || p === undefined || Number.isNaN(p)) return "–";
  return `${(p * 100).toFixed(digits)}%`;
}

export function signed(x: number | null | undefined, digits = 1): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "–";
  const v = x.toFixed(digits);
  if (Number(v) === 0) return (0).toFixed(digits); // rounds to zero: no sign, never "−0.0"
  return x > 0 ? `+${v}` : `−${v.slice(1)}`;
}

/** Spread in betting notation from the home team's predicted margin: "MIA −10.5" or "pick'em". */
export function spreadLabel(home: string, away: string, margin: number): string {
  const rounded = Math.round(margin * 2) / 2;
  if (rounded === 0) return "Pick'em";
  return rounded > 0 ? `${home} −${rounded.toFixed(1)}` : `${away} −${(-rounded).toFixed(1)}`;
}

/** Text color (near-black or white) readable on a team color. */
export function inkOn(hex: string | null): string {
  if (!hex) return "#fff";
  const n = parseInt(hex.replace("#", ""), 16);
  const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
  const lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  return lum > 0.6 ? "#191919" : "#ffffff";
}

/** Evenly spaced whole-number axis ticks (step 1, 2, 5, 10, ...) covering lo..hi, about `target` of them. */
export function niceTicks(lo: number, hi: number, target = 5): number[] {
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return [];
  if (hi - lo < 1) { lo = Math.floor(lo); hi = lo + 1; }
  const raw = (hi - lo) / Math.max(target - 1, 1);
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = Math.max(1, ([1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag));
  const ticks: number[] = [];
  for (let v = Math.floor(lo / step) * step; v <= Math.ceil(hi / step) * step + 1e-9; v += step) ticks.push(Math.round(v));
  return ticks;
}

/** "Suspension" next to a "Suspension" status says nothing new. */
export function sameWord(a: string | null | undefined, b: string | null | undefined): boolean {
  return !!a && !!b && a.trim().toLowerCase() === b.trim().toLowerCase();
}

export function num(x: number | null | undefined, digits = 1): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "–";
  return x.toFixed(digits);
}

/** ESPN's text values use a hyphen for minus (and "-" for "no games back"). */
export function minus(s: string | number | null | undefined): string {
  const v = s === null || s === undefined ? "" : String(s);
  return v === "-" ? "–" : v.replace(/^-/, "−");
}

/** "Today", "Tomorrow", "Yesterday", or a short weekday and date ("Sat, Dec 6"). */
export function dayLabel(date: string, today: string): string {
  if (date === today) return "Today";
  if (date === shiftDate(today, 1)) return "Tomorrow";
  if (date === shiftDate(today, -1)) return "Yesterday";
  return new Date(`${date}T12:00:00Z`).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
}

/** Short weekday ("Thu") for dates within the coming week, else a short date. */
export function weekdayOrDate(date: string, today: string): string {
  if (date === today) return "Today";
  if (date === shiftDate(today, 1)) return "Tmrw";
  if (date > today && date < shiftDate(today, 7)) {
    return new Date(`${date}T12:00:00Z`).toLocaleDateString(undefined, { weekday: "short", timeZone: "UTC" });
  }
  return shortDate(date);
}

/** Share of games won as a whole percentage: 15 wins and 5 losses -> "75%". */
export function winPct(wins: string | number, losses: string | number): string {
  const w = Number(wins), l = Number(losses);
  if (!Number.isFinite(w) || !Number.isFinite(l) || w + l === 0) return "–";
  return `${Math.round((100 * w) / (w + l))}%`;
}

/** ESPN's streak ("W3", "L1") as a direction and a count, or null when there isn't one. */
export function parseStreak(s: string | null | undefined): { won: boolean; n: number } | null {
  const m = /^([WL])(\d+)$/.exec((s ?? "").trim().toUpperCase());
  return m && Number(m[2]) > 0 ? { won: m[1] === "W", n: Number(m[2]) } : null;
}

/** 2025 -> "2024-25" (a season is named by the year it ends) */
export function seasonLabel(season: number): string {
  return `${season - 1}-${String(season).slice(2)}`;
}
