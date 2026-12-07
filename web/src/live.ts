// Live scores straight from ESPN's public scoreboard (it allows cross-origin reads).
// The exported JSON is refreshed only by the pipeline; this layer keeps scores current.
import { useQuery } from "@tanstack/react-query";
import type { GameSummary } from "./api";

const ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba";

export interface LiveGame {
  id: string;
  state: "pre" | "in" | "post";
  detail: string;
  homeScore: number | null;
  awayScore: number | null;
  postponed: boolean;
  period: number;
  home: string;
  away: string;
}

interface EspnCompetitor {
  homeAway: string;
  score?: string;
  team?: { abbreviation?: string };
}

interface EspnEvent {
  id: string;
  status?: { period?: number; type?: { state?: string; completed?: boolean; shortDetail?: string; detail?: string } };
  competitions?: { competitors?: EspnCompetitor[]; status?: EspnEvent["status"] }[];
}

export function parseScoreboard(data: { events?: EspnEvent[] }): Map<string, LiveGame> {
  const out = new Map<string, LiveGame>();
  for (const e of data.events ?? []) {
    const comp = e.competitions?.[0];
    const status = comp?.status ?? e.status ?? {};
    const state = (status.type?.state ?? "pre") as LiveGame["state"];
    const home = comp?.competitors?.find((c) => c.homeAway === "home");
    const away = comp?.competitors?.find((c) => c.homeAway === "away");
    const postponed = state === "post" && status.type?.completed === false; // ESPN shows 0-0 for these
    const score = (c?: EspnCompetitor) => (state === "pre" || postponed || c?.score === undefined ? null : Number(c.score));
    out.set(e.id, {
      id: e.id,
      state,
      detail: status.type?.shortDetail ?? status.type?.detail ?? "",
      homeScore: score(home),
      awayScore: score(away),
      postponed,
      period: status.period ?? 0,
      home: home?.team?.abbreviation ?? "",
      away: away?.team?.abbreviation ?? "",
    });
  }
  return out;
}

/** How often to poll: fast while anything is live, slower when a tip is near, otherwise not at all. */
export function pollInterval(games: Pick<GameSummary, "id" | "tip" | "state">[], live: Map<string, LiveGame> | undefined, now: number): number | false {
  let soon = false;
  for (const g of games) {
    const state = live?.get(g.id)?.state ?? g.state;
    if (state === "in") return 15_000;
    if (state === "pre" && g.tip) {
      const minutes = (Date.parse(g.tip) - now) / 60_000;
      // includes tips already passed but not yet shown as started, up to a few hours late
      if (minutes < 30 && minutes > -240) soon = true;
    }
  }
  return soon ? 60_000 : false;
}

/** Merge a live entry over an exported game summary. */
export function mergeLive(g: GameSummary, live?: LiveGame): GameSummary {
  if (!live) return g;
  return {
    ...g,
    state: live.state,
    detail: live.detail || g.detail,
    postponed: live.postponed || g.postponed,
    home_pts: live.postponed ? null : (live.homeScore ?? g.home_pts),
    away_pts: live.postponed ? null : (live.awayScore ?? g.away_pts),
  };
}

export function useLiveScoreboard(date: string | null, games: Pick<GameSummary, "id" | "tip" | "state">[] | undefined) {
  return useQuery({
    queryKey: ["espn-scoreboard", date],
    enabled: !!date && !!games && games.length > 0 && games.some((g) => g.state !== "post"),
    queryFn: async () => {
      const res = await fetch(`${ESPN}/scoreboard?dates=${(date as string).replaceAll("-", "")}`);
      if (!res.ok) throw new Error(`ESPN ${res.status}`);
      return parseScoreboard(await res.json());
    },
    refetchInterval: (q) => pollInterval(games ?? [], q.state.data, Date.now()),
    refetchIntervalInBackground: false, // hidden tabs stop polling
    retry: 1,
    staleTime: 10_000,
  });
}

// --- game page: live box score from ESPN's summary ---------------------------------

export interface BoxPlayer {
  id?: string;
  name: string;
  starter: boolean;
  dnp: boolean;
  stats: Record<string, string>;
}

/** The home team's chance to win after one play. `t`: seconds of game time played. */
export interface WinPoint {
  t: number;
  home: number;
  /** "Q2 5:12" */
  label: string;
}

/** A team's best in one stat line. */
export interface Leader {
  stat: string;
  id?: string;
  name: string;
  value: string;
  /** "13/20 FG, 2/6 FT" */
  line: string;
}

export interface LiveBox {
  state: LiveGame["state"];
  detail: string;
  linescores: { home: number[]; away: number[] };
  winProb: WinPoint[];
  /** periods played so far, at least 4 (they set the chart's quarter marks) */
  periods: number;
  leaders: { home: Leader[]; away: Leader[] };
  teams: { home: { abbr: string; stats: Record<string, string>; players: BoxPlayer[] }; away: { abbr: string; stats: Record<string, string>; players: BoxPlayer[] } };
}

interface SummaryJson {
  header?: { competitions?: { status?: EspnEvent["status"]; competitors?: { id: string; homeAway: string; linescores?: { displayValue?: string }[]; team?: { abbreviation?: string } }[] }[] };
  winprobability?: { homeWinPercentage?: number; playId?: string }[];
  plays?: { id?: string; period?: { number?: number }; clock?: { displayValue?: string } }[];
  leaders?: {
    team?: { id?: string };
    leaders?: { name?: string; leaders?: { athlete?: { id?: string; displayName?: string }; mainStat?: { value?: string; label?: string }; summary?: string }[] }[];
  }[];
  boxscore?: {
    teams?: { team?: { id?: string; abbreviation?: string }; statistics?: { name: string; label?: string; displayValue: string }[] }[];
    players?: { team?: { id?: string }; statistics?: { labels?: string[]; athletes?: { athlete?: { id?: string; displayName?: string }; starter?: boolean; didNotPlay?: boolean; stats?: string[] }[] }[] }[];
  };
}

/** Length of a period in seconds: 12 minutes, or 5 in overtime. */
export function periodSeconds(period: number): number {
  return period <= 4 ? 720 : 300;
}

/** Seconds of game time played at a point: `period` and the clock ("5:12", or "45.3" in the last minute)
 * counting down in it. */
export function elapsedSeconds(period: number, clock: string): number {
  const [a, b] = clock.split(":");
  const left = b === undefined ? Number(a) : Number(a) * 60 + Number(b);
  let before = 0;
  for (let i = 1; i < period; i++) before += periodSeconds(i);
  return before + periodSeconds(period) - (Number.isFinite(left) ? left : 0);
}

export function periodName(period: number): string {
  return period <= 4 ? `Q${period}` : `OT${period - 4}`;
}

const LEADER_STATS: Record<string, string> = { points: "PTS", rebounds: "REB", assists: "AST" };

export function parseSummary(data: SummaryJson): LiveBox | null {
  const comp = data.header?.competitions?.[0];
  if (!comp) return null;
  const side = (ha: string) => comp.competitors?.find((c) => c.homeAway === ha);
  const home = side("home"), away = side("away");
  const teamBlock = (id?: string) => {
    const t = data.boxscore?.teams?.find((x) => x.team?.id === id);
    const stats: Record<string, string> = {};
    for (const s of t?.statistics ?? []) stats[s.label ?? s.name] = s.displayValue;
    const p = data.boxscore?.players?.find((x) => x.team?.id === id)?.statistics?.[0];
    const labels = p?.labels ?? [];
    const players: BoxPlayer[] = (p?.athletes ?? []).map((a) => ({
      id: a.athlete?.id,
      name: a.athlete?.displayName ?? "",
      starter: !!a.starter,
      dnp: !!a.didNotPlay || !a.stats?.length,
      stats: Object.fromEntries(labels.map((l, i) => [l, a.stats?.[i] ?? ""])),
    }));
    return { abbr: t?.team?.abbreviation ?? "", stats, players };
  };
  // ESPN's win chance comes with a play id; the play says when it was
  const plays = new Map((data.plays ?? []).map((p) => [p.id, p]));
  let periods = 4;
  const winProb: WinPoint[] = [];
  for (const w of data.winprobability ?? []) {
    const play = plays.get(w.playId);
    const period = play?.period?.number;
    if (typeof w.homeWinPercentage !== "number" || !play || !period) continue;
    const clock = play.clock?.displayValue ?? "0:00";
    periods = Math.max(periods, period);
    winProb.push({ t: elapsedSeconds(period, clock), home: w.homeWinPercentage, label: `${periodName(period)} ${clock}` });
  }
  const leadersOf = (id?: string): Leader[] => {
    const block = data.leaders?.find((x) => x.team?.id === id);
    const out: Leader[] = [];
    for (const cat of block?.leaders ?? []) {
      const stat = LEADER_STATS[cat.name ?? ""];
      const top = cat.leaders?.[0];
      if (stat && top?.athlete?.displayName) {
        out.push({ stat, id: top.athlete.id, name: top.athlete.displayName, value: top.mainStat?.value ?? "", line: top.summary ?? "" });
      }
    }
    return out.sort((a, b) => ["PTS", "REB", "AST"].indexOf(a.stat) - ["PTS", "REB", "AST"].indexOf(b.stat));
  };
  return {
    state: (comp.status?.type?.state ?? "pre") as LiveGame["state"],
    detail: comp.status?.type?.shortDetail ?? comp.status?.type?.detail ?? "",
    linescores: {
      home: (home?.linescores ?? []).map((l) => Number(l.displayValue ?? 0)),
      away: (away?.linescores ?? []).map((l) => Number(l.displayValue ?? 0)),
    },
    winProb,
    periods,
    leaders: { home: leadersOf(home?.id), away: leadersOf(away?.id) },
    teams: { home: teamBlock(home?.id), away: teamBlock(away?.id) },
  };
}

export function useLiveBox(gameId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["espn-summary", gameId],
    enabled,
    queryFn: async () => {
      const res = await fetch(`${ESPN}/summary?event=${gameId}`);
      if (!res.ok) throw new Error(`ESPN ${res.status}`);
      return parseSummary(await res.json());
    },
    refetchInterval: (q) => (q.state.data?.state === "in" ? 30_000 : false),
    refetchIntervalInBackground: false,
    retry: 1,
  });
}
