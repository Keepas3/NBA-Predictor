import { useMemo, useState } from "react";
import { Link } from "react-router";
import type { LogGame, PastLogFile } from "../api";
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
