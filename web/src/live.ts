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

export interface LiveBox {
  state: LiveGame["state"];
  detail: string;
  linescores: { home: number[]; away: number[] };
  teams: { home: { abbr: string; stats: Record<string, string>; players: BoxPlayer[] }; away: { abbr: string; stats: Record<string, string>; players: BoxPlayer[] } };
}

interface SummaryJson {
  header?: { competitions?: { status?: EspnEvent["status"]; competitors?: { id: string; homeAway: string; linescores?: { displayValue?: string }[]; team?: { abbreviation?: string } }[] }[] };
  boxscore?: {
    teams?: { team?: { id?: string; abbreviation?: string }; statistics?: { name: string; label?: string; displayValue: string }[] }[];
    players?: { team?: { id?: string }; statistics?: { labels?: string[]; athletes?: { athlete?: { id?: string; displayName?: string }; starter?: boolean; didNotPlay?: boolean; stats?: string[] }[] }[] }[];
  };
}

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
  return {
    state: (comp.status?.type?.state ?? "pre") as LiveGame["state"],
    detail: comp.status?.type?.shortDetail ?? comp.status?.type?.detail ?? "",
    linescores: {
      home: (home?.linescores ?? []).map((l) => Number(l.displayValue ?? 0)),
      away: (away?.linescores ?? []).map((l) => Number(l.displayValue ?? 0)),
    },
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
