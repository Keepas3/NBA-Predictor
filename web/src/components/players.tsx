import { useMemo, useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import type { LogGame, PastLogFile, PlayerRow } from "../api";
import { num, signed } from "../format";
import { usePlayers } from "../api";

/** Lower case, no accents or punctuation: "Luka Dončić" and "Luka Doncic" match. */
export function foldName(name: string): string {
  return name.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z]/g, "");
}

/** Which player page a name or ESPN id goes to, if any. A name is used only when no id is known
 * (injury reports) and only when exactly one player has it. */
export function usePlayerLookup(): (id?: string | null, name?: string | null) => string | null {
  const players = usePlayers();
  return useMemo(() => {
    const ids = new Set<string>();
    const byName = new Map<string, string | null>();
    for (const id of players.data?.page_ids ?? []) ids.add(id);
    for (const p of players.data?.players ?? []) {
      ids.add(p.id);
      const k = foldName(p.name ?? "");
      byName.set(k, byName.has(k) ? null : p.id);
    }
    return (id, name) => {
      if (id) return ids.has(id) ? id : null;
      return name ? (byName.get(foldName(name)) ?? null) : null;
    };
  }, [players.data]);
}

/** A player's name, linked to his page when the site has one. */
export function PlayerLink({ id, name }: { id?: string | null; name: string | null }) {
  const find = usePlayerLookup();
  const pid = find(id, name);
  if (!name) return null;
  return pid ? <Link to={`/player/${pid}`} className="player-link">{name}</Link> : <>{name}</>;
}

const HEADSHOTS = "https://a.espncdn.com/combiner/i?img=/i/headshots/nba/players/full";

/** ESPN's headshot (cropped to a circle), or his initials when there isn't one. */
export function Headshot({ id, name, size = 96, tryLoad = true }: { id: string; name: string; size?: number; tryLoad?: boolean }) {
  const [failed, setFailed] = useState(false);
  const style = { width: size, height: size };
  if (!tryLoad || failed) {
    const initials = name.split(/\s+/).filter(Boolean).map((w) => w[0]).slice(0, 2).join("");
    return <span className="headshot headshot-blank" style={{ ...style, fontSize: size * 0.36 }} aria-hidden>{initials}</span>;
  }
  return (
    <span className="headshot" style={style}>
      <img src={`${HEADSHOTS}/${id}.png&w=350&h=254`} alt="" onError={() => setFailed(true)} />
    </span>
  );
}

const POSITIONS: Record<string, string> = {
  PG: "Point guard", SG: "Shooting guard", SF: "Small forward", PF: "Power forward",
  G: "Guard", F: "Forward", C: "Center", "G-F": "Guard-forward", "F-C": "Forward-center", "F-G": "Forward-guard", "C-F": "Center-forward",
};
export const positionName = (pos: string | null) => (pos ? (POSITIONS[pos] ?? pos) : null);

/** 0.458 -> "45.8" (the heading says it's a percentage) */
export function pct1(x: number | null | undefined): string {
  return x === null || x === undefined ? "–" : (x * 100).toFixed(1);
}

/** An earlier season's log file as game log rows (newest first, as stored). */
export function expandLog(file: PastLogFile): LogGame[] {
  const head = file.columns.slice(0, 8);
  const stats = file.columns.slice(8);
  return file.games.map((row) => {
    const g: Record<string, unknown> = {};
    head.forEach((c, i) => (g[c] = row[i]));
    if (row.length === file.columns.length) stats.forEach((c, i) => (g[c] = row[8 + i]));
    else g.dnp = row[8] ?? "Did not play";
    g.home = !!g.home;
    g.starter = !!g.starter;
    g.playoffs = g.type === 3;
    g.has_page = false;
    return g as unknown as LogGame;
  });
}

// --- per-game stats tables -----------------------------------------------------------

/** The columns of a per-game stats table (Players, team rosters), each with its explanation. */
export type StatKey = "name" | "gp" | "min" | "pts" | "reb" | "ast" | "stl" | "blk" | "tov" | "fg_pct" | "tp_pct" | "ft_pct" | "pm" | "impact";

export interface StatCol {
  key: Exclude<StatKey, "name">;
  label: string;
  tip: ReactNode;
  show: (p: PlayerRow) => string;
  /** hidden on phones */
  wide?: boolean;
}

const per = (k: keyof PlayerRow) => (p: PlayerRow) => (p.gp ? num(p[k] as number | undefined) : "–");

export const COLS: StatCol[] = [
  { key: "gp", label: "GP", tip: "Games played: games he got on the floor (not ones he sat out).", show: (p) => String(p.gp) },
  { key: "min", label: "MIN", tip: "Minutes per game.", show: per("min") },
  { key: "pts", label: "PTS", tip: "Points per game.", show: per("pts") },
  { key: "reb", label: "REB", tip: "Rebounds per game, offensive plus defensive.", show: per("reb") },
  { key: "ast", label: "AST", tip: "Assists per game.", show: per("ast") },
  { key: "stl", label: "STL", tip: "Steals per game.", show: per("stl") },
  { key: "blk", label: "BLK", tip: "Blocks per game.", show: per("blk") },
  { key: "tov", label: "TOV", tip: "Turnovers per game.", show: per("tov") },
  { key: "fg_pct", label: "FG%", tip: "Field-goal percentage: shots made out of shots taken, threes included.", show: (p) => pct1(p.fg_pct) },
  { key: "tp_pct", label: "3P%", tip: "Three-point percentage.", show: (p) => pct1(p.tp_pct) },
  { key: "ft_pct", label: "FT%", tip: "Free-throw percentage.", show: (p) => pct1(p.ft_pct) },
  {
    key: "pm",
    label: "+/-",
    tip: "Plus-minus per game: his team's points minus the opponent's while he was on the floor.",
    show: (p) => (p.gp ? signed(p.pm) : "–"),
  },
  {
    key: "impact",
    label: "Impact",
    tip: (
      <>
        The model's value of him: <b>points of margin per game</b> he adds over an average player in his minutes.
        Roughly what his absence takes off his team's forecast.
      </>
    ),
    show: (p) => (p.impact === null ? "–" : signed(p.impact)),
  },
];

/** To rank on a shooting percentage a player needs this many attempts a game, in at least half as many
 * games as anyone has played (one 1-for-1 night isn't 100% shooting); in the playoffs, at least
 * PLAYOFF_GAMES games (a first-round exit plays only four or five). */
export const PLAYOFF_GAMES = 4;
export const QUALIFY: Partial<Record<StatKey, { per: keyof PlayerRow; min: number; what: string }>> = {
  fg_pct: { per: "fga", min: 5, what: "5 shots" },
  tp_pct: { per: "tpa", min: 2, what: "2 three-point attempts" },
  ft_pct: { per: "fta", min: 2, what: "2 free throws" },
};
