import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import type { PlayerRow, RosterRow } from "../api";
import { usePlayers } from "../api";
import { sameWord } from "../format";
import { ColTip, StatusPill } from "./bits";
import { COLS, positionName, QUALIFY, type StatKey } from "./players";

type SortKey = StatKey | "pos" | "status";
type Row = PlayerRow & { jersey: string | null; injury: string | null };

/** Order of the injury report's words, most serious first; not on the report comes last. */
const STATUS_ORDER = ["Out", "Doubtful", "Questionable", "Day-To-Day", "Probable"];

/** A team's roster with each player's season averages, sortable by any column. Averages come from
 * players.json (every team he played for this season, if he was traded); the impact, status and
 * jersey from the team's own file. */
export function RosterTable({ roster }: { roster: RosterRow[] }) {
  const players = usePlayers();
  const [sort, setSort] = useState<SortKey>("impact");
  const [asc, setAsc] = useState(false);
  const stats = new Map((players.data?.players ?? []).map((p) => [p.id, p]));
  const rows: Row[] = roster.map((r) => ({
    ...(r.id ? stats.get(r.id) : undefined),
    gp: (r.id && stats.get(r.id)?.gp) || 0,
    id: r.id ?? r.name,
    name: r.name,
    team: null,
    pos: r.pos,
    impact: r.impact,
    status: r.status,
    jersey: r.jersey,
    injury: r.injury,
  }));

  // a shooting percentage ranks only players who shoot enough, in at least half the team's games
  const maxGp = Math.max(0, ...rows.map((p) => p.gp));
  const qualify = sort === "pos" || sort === "status" ? undefined : QUALIFY[sort];
  const value = (p: Row): number | string | null => {
    if (sort === "name") return p.name;
    if (sort === "pos") return p.pos;
    if (sort === "status") return p.status ? STATUS_ORDER.indexOf(p.status) + 1 || STATUS_ORDER.length : null;
    if (sort === "impact") return p.impact ?? null;
    if (!p.gp) return null;
    if (qualify && (p.gp < maxGp / 2 || Number(p[qualify.per] ?? 0) < qualify.min)) return null;
    return sort === "gp" ? p.gp : ((p[sort] as number | null | undefined) ?? null);
  };
  const sorted = [...rows].sort((a, b) => {
    const va = value(a), vb = value(b);
    // no number for this column: last, either way
    if (va === null) return vb === null ? (b.min ?? 0) - (a.min ?? 0) : 1;
    if (vb === null) return -1;
    const c = typeof va === "string" ? va.localeCompare(String(vb)) : va - (vb as number);
    return (asc ? c : -c) || (b.min ?? 0) - (a.min ?? 0);
  });

  // text columns and the injury report read best A to Z / worst first; numbers, highest first
  const firstAsc = (k: SortKey) => k === "name" || k === "pos" || k === "status";
  const sortBy = (k: SortKey) => {
    if (k === sort) setAsc(!asc);
    else {
      setSort(k);
      setAsc(firstAsc(k));
    }
  };
  const arrow = (k: SortKey) => (k === sort ? <span className="sort-arrow" aria-hidden>{asc ? "▲" : "▼"}</span> : null);
  const ariaSort = (k: SortKey) => (k === sort ? (asc ? "ascending" : "descending") : undefined);
  const head = (k: SortKey, label: string, tip: ReactNode, className = "") => (
    <th className={className} aria-sort={ariaSort(k)}>
      <ColTip label={<>{className.includes("num") ? arrow(k) : null}{label}{className.includes("num") ? null : arrow(k)}</>} tip={tip} onClick={() => sortBy(k)} />
    </th>
  );

  return (
    <>
      <div className="scroll-x">
        <table className="table compact players-table roster-table">
          <thead>
            <tr>
              <th className="num sticky-1"><ColTip label="#" tip="Jersey number." /></th>
              {head("name", "Player", "Sort by name. Tap a player for his game log and past seasons.", "sticky-2")}
              {head("pos", "Pos", "Position: PG point guard, SG shooting guard, SF small forward, PF power forward, C center; G, F and pairs like G-F for players listed at more than one.")}
              {COLS.map((c) => head(c.key, c.label, c.tip, `num${c.wide ? " wide-only" : ""}`))}
              {head("status", "Status", "Today's injury report, most serious first when sorted: Out, Doubtful, Questionable, Day-to-day, Probable, with the injury. Blank: not on the report.")}
            </tr>
          </thead>
          <tbody>
            {sorted.map((p) => (
              <tr key={p.id}>
                <td className="num muted sticky-1">{p.jersey ?? ""}</td>
                <td className="sticky-2">
                  <span className="player-cell">
                    {p.id !== p.name ? <Link to={`/player/${p.id}`}>{p.name}</Link> : p.name}
                  </span>
                </td>
                <td title={positionName(p.pos) ?? undefined}>{p.pos ?? ""}</td>
                {COLS.map((c) => (
                  <td key={c.key} className={`num${c.key === sort ? " sorted" : ""}${c.wide ? " wide-only" : ""}`}>{c.show(p)}</td>
                ))}
                <td className="nowrap">
                  <StatusPill status={p.status ?? null} />{" "}
                  <span className="muted small">{sameWord(p.injury, p.status ?? null) ? "" : p.injury ?? ""}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small footnote">
        Season averages per game, counting the games he played; a player traded this season shows his averages across
        all his teams. Tap a column to sort by it, and hover or tap its name for what it means.
        {qualify && <> Ranked on {COLS.find((c) => c.key === sort)?.label}: players with {qualify.what} a game, in at least half the team's games; the rest follow, unranked.</>}
        {players.isLoading && " Loading season averages…"}
      </p>
    </>
  );
}
