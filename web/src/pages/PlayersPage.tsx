import { useMemo } from "react";
import { Link, useSearchParams } from "react-router";
import type { PlayerRow } from "../api";
import { usePastPlayers, usePlayers, usePlayoffPlayers } from "../api";
import { SeasonSelect, useSeasonParam } from "../components/seasons";
import { asConference, ColTip, ConferenceSwitch, Failed, Loading, StatusPill, TeamMark, useTeams } from "../components/bits";
import { COLS, foldName, PLAYOFF_GAMES, QUALIFY, type StatKey as Key } from "../components/players";

const MIN_GAMES = [0, 5, 10, 15];

const PAGE = 50;

export function PlayersPage() {
  const { past, current, seasons, setSeason } = useSeasonParam();
  const [params, setParams] = useSearchParams();
  const selected = past ?? seasons.find((s) => s.season === current);
  // regular season or playoffs (once the chosen season has any playoff games)
  const playoffs = params.get("phase") === "playoffs" && !!selected?.playoffs;
  const now = usePlayers();
  const old = usePastPlayers(past && !playoffs ? past.season : null);
  const post = usePlayoffPlayers(playoffs && selected ? selected.season : null);
  const players = playoffs ? post : past ? old : now;
  // the model's value is about the players of today, over a regular season
  const cols = past || playoffs ? COLS.filter((c) => c.key !== "impact") : COLS;
  const teams = useTeams();
  const q = params.get("q") ?? "";
  const team = params.get("team") ?? "";
  const conf = asConference(params.get("conf"));
  const minGames = Number(params.get("min") ?? 0) || 0;
  const sort = (params.get("sort") ?? "pts") as Key;
  const asc = params.get("dir") === "asc";
  const all = params.get("all") === "1";

  const set = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v === null || v === "") next.delete(k);
      else next.set(k, v);
    }
    setParams(next, { replace: true });
  };
  const sortBy = (key: Key) => {
    if (key === sort) set({ dir: asc ? null : "asc" });
    else set({ sort: key === "pts" ? null : key, dir: key === "name" ? "asc" : null });
  };

  const qualify = QUALIFY[sort];
  const { rows, ranked } = useMemo(() => {
    const needle = foldName(q);
    const everyone = players.data?.players ?? [];
    // a player traded during the season counts for every team (and so conference) he played for
    const inConf = (p: PlayerRow) => !conf || [p.team, ...(p.teams ?? [])].some((a) => !!a && teams[a]?.conference === conf);
    const list = everyone.filter(
      (p) =>
        (!team || p.team === team || !!p.teams?.includes(team)) &&
        inConf(p) &&
        p.gp >= minGames &&
        (!needle || foldName(p.name ?? "").includes(needle)),
    );
    const maxGp = Math.max(0, ...everyone.map((p) => p.gp));
    const minGp = playoffs ? Math.min(PLAYOFF_GAMES, maxGp) : maxGp / 2;
    const ranked = (p: PlayerRow) => !qualify || (p.gp >= minGp && Number(p[qualify.per] ?? 0) >= qualify.min);
    const value = (p: PlayerRow) =>
      sort === "name" || !ranked(p) ? null : sort === "gp" ? p.gp : p.gp || sort === "impact" ? (p[sort] ?? null) : null;
    const sorted = list.sort((a, b) => {
      if (sort === "name") return (a.name ?? "").localeCompare(b.name ?? "") * (asc ? 1 : -1);
      const va = value(a), vb = value(b);
      // players with no number for this column go last either way
      if (va === null || va === undefined) return vb === null || vb === undefined ? (b.pts ?? 0) - (a.pts ?? 0) : 1;
      if (vb === null || vb === undefined) return -1;
      return (asc ? va - vb : vb - va) || (b.pts ?? 0) - (a.pts ?? 0);
    });
    return { rows: sorted, ranked };
  }, [players.data, q, team, conf, teams, minGames, sort, asc, qualify, playoffs]);

  if (players.isLoading || (!players.data && !players.error)) return <Loading what="Loading players" />;
  if (players.error || !players.data) return <Failed error={players.error} />;
  const shown = all || q || team ? rows : rows.slice(0, PAGE);
  const teamList = Object.values(teams).filter((t) => !conf || t.conference === conf).sort((a, b) => a.name.localeCompare(b.name));
  const arrow = (key: Key) => (key === sort ? <span className="sort-arrow" aria-hidden>{asc ? "▲" : "▼"}</span> : null);
  const ariaSort = (key: Key) => (key === sort ? (asc ? "ascending" : "descending") : undefined);

  return (
    <section>
      <h1>Players</h1>
      <p className="muted">
        {players.data.season_label} {playoffs ? "playoffs" : "regular season"}, per game. Tap a column to sort by it; tap a player for his game log and past seasons.
      </p>
      <div className="filters">
        <SeasonSelect value={past?.season ?? null} seasons={seasons} current={current} onChange={(s) => { setSeason(s); }} label="Season" />
        {selected?.playoffs && (
          <select
            aria-label="Regular season or playoffs"
            value={playoffs ? "playoffs" : "regular"}
            onChange={(e) => set({ phase: e.target.value === "playoffs" ? "playoffs" : null })}
          >
            <option value="regular">Regular season</option>
            <option value="playoffs">Playoffs</option>
          </select>
        )}
        <input
          type="search"
          placeholder="Search players"
          aria-label="Search players"
          value={q}
          onChange={(e) => set({ q: e.target.value })}
        />
        <ConferenceSwitch
          value={conf}
          // a team from the other conference no longer fits: drop it
          onChange={(c) => set({ conf: c || null, team: team && c && teams[team]?.conference !== c ? null : team || null })}
        />
        <select aria-label="Team" value={team} onChange={(e) => set({ team: e.target.value })}>
          <option value="">{conf ? `All ${conf} teams` : "All teams"}</option>
          {teamList.map((t) => <option key={t.abbr} value={t.abbr}>{t.name}</option>)}
        </select>
        <select aria-label="Minimum games played" value={minGames} onChange={(e) => set({ min: e.target.value === "0" ? null : e.target.value })}>
          {MIN_GAMES.map((n) => <option key={n} value={n}>{n ? `${n}+ games` : "Any games"}</option>)}
        </select>
      </div>
      {qualify && (
        <p className="muted small qualify-note">
          Ranked on {COLS.find((c) => c.key === sort)?.label}: players with {qualify.what} a game, in at least{" "}
          {playoffs ? `${PLAYOFF_GAMES} playoff games` : "half as many games as the leaders have played"}. Everyone else follows, unranked.
        </p>
      )}
      <div className="section">
        <div className="scroll-x">
          <table className="table compact players-table">
            <thead>
              <tr>
                <th className="num sticky-1"><ColTip label="#" tip="Place in the current sort." /></th>
                <th className="sticky-2" aria-sort={ariaSort("name")}>
                  <ColTip label={<>Player{arrow("name")}</>} tip="Sort by name. The logo is his current team." onClick={() => sortBy("name")} />
                </th>
                {cols.map((c) => (
                  <th key={c.key} className={`num${c.wide ? " wide-only" : ""}`} aria-sort={ariaSort(c.key)}>
                    <ColTip label={<>{arrow(c.key)}{c.label}</>} tip={c.tip} onClick={() => sortBy(c.key)} />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((p, i) => (
                <tr key={p.id}>
                  <td className="num muted sticky-1">{ranked(p) ? i + 1 : ""}</td>
                  <td className="sticky-2">
                    <span className="player-cell">
                      {p.team ? <TeamMark abbr={p.team} label="none" size={20} /> : <span className="logo-gap" />}
                      {(p.teams?.length ?? 0) > 1 && <span className="muted small traded" title={`Played for ${p.teams!.join(", ")}`}>{p.teams!.length} teams</span>}
                      <Link to={`/player/${p.id}`}>{p.name}</Link>
                      {p.status && <span className="wide-only"><StatusPill status={p.status} /></span>}
                    </span>
                  </td>
                  {cols.map((c) => (
                    <td key={c.key} className={`num${c.key === sort ? " sorted" : ""}${c.wide ? " wide-only" : ""}`}>{c.show(p)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {rows.length === 0 && <p className="muted pad-sm">No players match.</p>}
      </div>
      {shown.length < rows.length && (
        <button type="button" className="btn" onClick={() => set({ all: "1" })}>
          Show all {rows.length} players
        </button>
      )}
      <p className="muted small footnote">
        Averages count the games he played (not ones he sat out).{" "}
        {playoffs ? (
          <>Playoff games only: the play-in tournament counts in neither the playoffs nor the regular season. Seasons go back to 2021-22.</>
        ) : past ? (
          <>A player traded during the season shows his last team, and counts for every team he played for when you filter by team. Seasons go back to 2021-22.</>
        ) : (
          <>Impact is the number the forecasts use when he's in or out of a lineup; see <Link to="/methodology">How it works</Link>.</>
        )}
      </p>
    </section>
  );
}
