import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { pct } from "../format";
import type { LiveBox } from "../live";
import { periodName, periodSeconds } from "../live";
import { TeamMark } from "./bits";
import { PlayerLink } from "./players";

type Box = NonNullable<LiveBox>;

// --- top performers ----------------------------------------------------------------

/** Each team's leader in points, rebounds and assists. */
export function TopPerformers({ box }: { box: Box }) {
  if (!box.leaders.home.length && !box.leaders.away.length) return null;
  return (
    <div className="section">
      <h2>Top performers</h2>
      <div className="two-col">
        {(["away", "home"] as const).map((side) => (
          <div key={side}>
            <h3><TeamMark abbr={box.teams[side].abbr} size={22} label="full" link /></h3>
            <div className="leader-tiles">
              {box.leaders[side].map((l) => (
                <div className="leader-tile" key={l.stat}>
                  <div className="leader-stat">{l.stat}</div>
                  <div className="leader-val">{l.value}</div>
                  <div className="leader-name"><PlayerLink id={l.id} name={l.name} /></div>
                  {l.line && <div className="leader-line">{l.line}</div>}
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

// --- win chance through the game -----------------------------------------------------

/** ESPN's win chance for the home team after every play, with our pre-game forecast as a dashed line.
 * `forecast`: the home team's pre-game chance (not for games from before the site's forecasts). */
export function WinChanceChart({ box, forecast }: { box: Box; forecast?: number }) {
  if (box.winProb.length < 2) return null;
  const { home, away } = { home: box.teams.home.abbr, away: box.teams.away.abbr };
  // period starts, so the quarters can be marked
  const starts: number[] = [];
  let total = 0;
  for (let p = 1; p <= box.periods; p++) {
    starts.push(total);
    total += periodSeconds(p);
  }
  const mids = starts.map((s, i) => s + periodSeconds(i + 1) / 2);
  const last = box.winProb[box.winProb.length - 1].home;
  const leading = (p: number) => (p >= 0.5 ? `${home} ${pct(p)}` : `${away} ${pct(1 - p)}`);
  return (
    <div className="section">
      <div className="section-head">
        <h2>Win chance during the game</h2>
        {box.state === "in" && <span className="small"><span className="live-dot">Now</span> {leading(last)}</span>}
      </div>
      <div className="chart-legend small">
        <span><i className="swatch" style={{ background: "var(--series-1)" }} />{home} win chance, after each play</span>
        {forecast !== undefined && (
          <span><i className="swatch dashed" />Our forecast before tip-off: {leading(forecast)}</span>
        )}
      </div>
      <div className="chart" style={{ height: 200 }}>
        <ResponsiveContainer>
          <LineChart data={box.winProb} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis
              type="number"
              dataKey="t"
              domain={[0, total]}
              ticks={mids}
              tickFormatter={(t: number) => periodName(mids.indexOf(t) + 1)}
              tickLine={false}
              stroke="var(--axis)"
              tick={{ fill: "var(--text-secondary)", fontSize: 12 }}
            />
            <YAxis
              domain={[0, 1]}
              ticks={[0, 0.5, 1]}
              width={42}
              stroke="var(--axis)"
              tick={{ fill: "var(--text-secondary)", fontSize: 12 }}
              tickFormatter={(v: number) => (v === 1 ? home : v === 0 ? away : "50%")}
            />
            {starts.slice(1).map((s) => <ReferenceLine key={s} x={s} stroke="var(--axis)" strokeOpacity={0.5} />)}
            <ReferenceLine y={0.5} stroke="var(--axis)" />
            {forecast !== undefined && <ReferenceLine y={forecast} stroke="var(--series-2)" strokeDasharray="4 3" />}
            <Tooltip
              contentStyle={{ background: "var(--surface-2)", border: "1px solid var(--border)", borderRadius: 8 }}
              labelFormatter={(_, items) => items?.[0]?.payload?.label ?? ""}
              formatter={(v) => [leading(Number(v)), "Win chance"]}
            />
            <Line type="linear" dataKey="home" stroke="var(--series-1)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="muted small">The higher the line, the better {home}'s chance; the lower, the better {away}'s.</p>
    </div>
  );
}

// --- team stats ----------------------------------------------------------------------

type Stats = Record<string, string>;
interface Row {
  label: string;
  /** the number the two sides are compared on */
  value: (s: Stats) => number;
  /** what is printed under it (shots made-attempted) */
  sub?: (s: Stats) => string | undefined;
  suffix?: string;
  /** fewer is better (turnovers, fouls) */
  lower?: boolean;
}

const n = (s: Stats, key: string) => (s[key] === undefined || s[key] === "" ? NaN : Number(s[key]));

const ROWS: Row[] = [
  { label: "Field goals", value: (s) => n(s, "Field Goal %"), suffix: "%", sub: (s) => s["FG"] },
  { label: "3-pointers", value: (s) => n(s, "Three Point %"), suffix: "%", sub: (s) => s["3PT"] },
  { label: "Free throws", value: (s) => n(s, "Free Throw %"), suffix: "%", sub: (s) => s["FT"] },
  { label: "Rebounds", value: (s) => n(s, "Rebounds") },
  { label: "Offensive rebounds", value: (s) => n(s, "Offensive Rebounds") },
  { label: "Assists", value: (s) => n(s, "Assists") },
  { label: "Steals", value: (s) => n(s, "Steals") },
  { label: "Blocks", value: (s) => n(s, "Blocks") },
  { label: "Turnovers", value: (s) => n(s, "Turnovers"), lower: true },
  { label: "Fouls", value: (s) => n(s, "Fouls"), lower: true },
  { label: "Fast break points", value: (s) => n(s, "Fast Break Points") },
  { label: "Points in the paint", value: (s) => n(s, "Points in Paint") },
  { label: "Largest lead", value: (s) => n(s, "Largest Lead") },
];

/** Both teams' numbers side by side, the better one of each pair in bold. */
export function TeamStats({ box }: { box: Box }) {
  const a = box.teams.away.stats, h = box.teams.home.stats;
  const rows = ROWS.filter((r) => Number.isFinite(r.value(a)) && Number.isFinite(r.value(h)));
  if (rows.length === 0) return null;
  return (
    <div className="section">
      <h2>Team stats</h2>
      <div className="stat-head">
        <TeamMark abbr={box.teams.away.abbr} size={24} label="short" link />
        <TeamMark abbr={box.teams.home.abbr} size={24} label="short" link />
      </div>
      {rows.map((r) => {
        const va = r.value(a), vh = r.value(h);
        const max = Math.max(va, vh, 1);
        const better = va === vh ? null : (va > vh) !== !!r.lower ? "away" : "home";
        const cell = (side: "away" | "home", v: number, s: Stats) => (
          <div className={`stat-val stat-${side} ${better && better !== side ? "worse" : ""}`}>
            <b>{v}{r.suffix ?? ""}</b>
            {r.sub?.(s) && <span className="muted small">{r.sub(s)}</span>}
          </div>
        );
        return (
          <div className="stat-row" key={r.label}>
            {cell("away", va, a)}
            <div className="stat-mid">
              <div className="small muted">{r.label}</div>
              <div className="stat-bars" aria-hidden>
                <span className="stat-half away"><span className={`stat-bar ${better === "home" ? "worse" : ""}`} style={{ width: `${(va / max) * 100}%` }} /></span>
                <span className="stat-half home"><span className={`stat-bar ${better === "away" ? "worse" : ""}`} style={{ width: `${(vh / max) * 100}%` }} /></span>
              </div>
            </div>
            {cell("home", vh, h)}
          </div>
        );
      })}
    </div>
  );
}
