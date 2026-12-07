import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Averages, LogGame, PlayerFile } from "../api";
import { NotFound, usePlayer, usePlayerLog, useSeasons } from "../api";
import { ColTip, Failed, Loading, StatusPill, TeamLogo, TeamMark } from "../components/bits";
import { expandLog, Headshot, pct1, positionName } from "../components/players";
import { gameTypeLabel, pastGameLink } from "../components/seasons";
import { niceTicks, num, sameWord, seasonLabel, shortDate, signed } from "../format";

const LOG_PAGE = 10;

const withPct = (x: number | null | undefined) => (x === null || x === undefined ? "–" : `${pct1(x)}%`);
/** ESPN writes some reasons in capitals ("COACH'S DECISION"). */
const sentence = (s: string) => (s === s.toUpperCase() ? s.charAt(0) + s.slice(1).toLowerCase() : s);

export function PlayerPage() {
  const { id = "" } = useParams();
  const player = usePlayer(id);
  if (player.isLoading) return <Loading what="Loading player" />;
  if (player.error instanceof NotFound) return <div className="empty">No page for this player. <Link to="/players">All players</Link></div>;
  if (player.error || !player.data) return <Failed error={player.error} />;
  const p = player.data;
  const a = p.averages;

  return (
    <section>
      <Link to="/players" className="small back-link">← All players</Link>
      <Hero p={p} />
      {p.injury && <InjuryNote injury={p.injury} />}

      {a.gp > 0 ? (
        <div className="stat-tiles">
          <Tile label="Points" value={num(a.pts)} hint={`${num(a.min)} min a game · ${a.gp} game${a.gp === 1 ? "" : "s"}`} />
          <Tile label="Rebounds" value={num(a.reb)} hint={`${num(a.ast)} assists · ${num(a.stl)} steals · ${num(a.blk)} blocks`} />
          <Tile label="Shooting" value={withPct(a.fg_pct)} hint={`FG · 3P ${withPct(a.tp_pct)} · FT ${withPct(a.ft_pct)}`} />
          <Tile
            label="Impact"
            value={p.value ? signed(p.value.impact) : "–"}
            hint="points of margin a game vs an average player in his minutes"
          />
        </div>
      ) : p.on_roster || p.log.length ? (
        <p className="empty">
          {p.log.length ? "He hasn't got on the floor this season yet." : "No games this season yet."}
          {p.value && <> The model values him at {signed(p.value.impact)} points of margin a game.</>}
        </p>
      ) : null}

      <Games p={p} />
      {(p.seasons.length > 0 || (p.playoffs ?? []).length > 0) && <Seasons p={p} />}
    </section>
  );
}

function Hero({ p }: { p: PlayerFile }) {
  const bio = [
    p.age ? `Age ${p.age}` : null,
    p.height,
    p.weight,
    p.college,
    p.experience === 0 ? "Rookie" : p.experience ? `${p.experience} yr${p.experience === 1 ? "" : "s"} experience` : null,
  ].filter(Boolean);
  return (
    <header className="player-hero">
      {/* ESPN says whether a roster player has a headshot; for anyone else, try */}
      <Headshot id={p.id} name={p.name} tryLoad={p.headshot || !p.on_roster} />
      <div>
        <h1>{p.name}</h1>
        <div className="player-meta">
          {p.team && <TeamMark abbr={p.team} label="full" size={22} link />}
          {p.jersey && <span>#{p.jersey}</span>}
          {p.pos && <span>{positionName(p.pos)}</span>}
        </div>
        {bio.length > 0 && <div className="muted small">{bio.join(" · ")}</div>}
        {!p.on_roster && (
          <div className="muted small">
            Not on a current roster{p.last_season ? `; last played in ${p.last_season}${p.team ? ", for the team shown" : ""}` : ""}.
          </div>
        )}
      </div>
    </header>
  );
}

function InjuryNote({ injury }: { injury: NonNullable<PlayerFile["injury"]> }) {
  const what = [sameWord(injury.injury, injury.status) ? null : injury.injury, injury.return_date ? `est. return ${shortDate(injury.return_date)}` : null];
  return (
    <div className="card injury-note">
      <StatusPill status={injury.status} /> {what.filter(Boolean).join(", ")}
      {injury.comment && <p className="muted small">{injury.comment}</p>}
    </div>
  );
}

function Tile({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="tile">
      <div className="tile-label">{label}</div>
      <div className="tile-value">{value}</div>
      <div className="tile-hint muted small">{hint}</div>
    </div>
  );
}

/** The points chart and game log for one season: this one by default, or an earlier one (?log=2025). */
function Games({ p }: { p: PlayerFile }) {
  const seasons = useSeasons();
  const current = seasons.data?.current ?? null;
  const [params, setParams] = useSearchParams();
  const past = [...(p.log_seasons ?? [])].reverse(); // newest first
  const asked = Number(params.get("log")) || null;
  // null = this season (in the page itself); a retired player starts on his last season
  const choice = asked && past.includes(asked) ? asked : p.log.length ? null : (past[0] ?? null);
  const file = usePlayerLog(p.id, choice);
  if (!p.log.length && !past.length) return null;
  const log = choice === null ? p.log : file.data ? expandLog(file.data) : [];
  const played = log.filter((g) => !g.dnp);
  const avg = played.length ? played.reduce((t, g) => t + (g.pts ?? 0), 0) / played.length : 0;
  const pick = (value: string) => {
    const next = new URLSearchParams(params);
    if (value === "now") next.delete("log");
    else next.set("log", value);
    setParams(next, { replace: true });
  };
  return (
    <>
      <div className="section-head games-head">
        <h2 className="page-section">Games{choice !== null || current ? `, ${seasonLabel(choice ?? current!)}` : ""}</h2>
        {past.length + (p.log.length ? 1 : 0) > 1 && (
          <select className="season-select" aria-label="Game log season" value={choice ?? "now"} onChange={(e) => pick(e.target.value)}>
            {p.log.length > 0 && <option value="now">{current ? `${seasonLabel(current)} (now)` : "This season"}</option>}
            {past.map((s) => <option key={s} value={s}>{seasonLabel(s)}</option>)}
          </select>
        )}
      </div>
      {choice !== null && file.isLoading && <Loading what="Loading games" />}
      {choice !== null && file.error && <Failed error={file.error} />}
      {played.length >= 3 && <PointsChart log={played} avg={avg} />}
      {log.length > 0 && <GameLog key={choice ?? "now"} log={log} season={choice ?? undefined} />}
    </>
  );
}

function PointsChart({ log, avg }: { log: LogGame[]; avg: number }) {
  const data = [...log].reverse().map((g) => ({ ...g, label: shortDate(g.date) }));
  const ticks = niceTicks(0, Math.max(...data.map((g) => g.pts ?? 0), avg, 10));
  return (
    <div className="section">
      <h2>Points by game</h2>
      <div className="chart" style={{ height: 210 }}>
        <ResponsiveContainer>
          <BarChart data={data} margin={{ top: 8, right: 52, bottom: 0, left: 0 }} barCategoryGap={2}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis dataKey="label" stroke="var(--axis)" tick={{ fill: "var(--text-secondary)", fontSize: 12 }} minTickGap={24} tickLine={false} />
            <YAxis
              stroke="var(--axis)"
              tick={{ fill: "var(--text-secondary)", fontSize: 12 }}
              width={32}
              domain={[0, ticks[ticks.length - 1]]}
              ticks={ticks}
              allowDecimals={false}
            />
            <Tooltip
              cursor={{ fill: "var(--grid)" }}
              contentStyle={{ background: "var(--surface-2)", border: "1px solid var(--border)", borderRadius: 8 }}
              labelFormatter={(_, items) => {
                const g = items?.[0]?.payload as LogGame | undefined;
                return g ? `${shortDate(g.date)} ${g.home ? "vs" : "@"} ${g.opp}${g.result ? ` · ${g.result} ${minusScore(g.score)}` : ""}` : "";
              }}
              formatter={(v, _, item) => [`${v} (${(item.payload as LogGame).min} min)`, "Points"]}
            />
            <ReferenceLine
              y={avg}
              stroke="var(--text-secondary)"
              strokeDasharray="4 3"
              label={{ value: `avg ${num(avg)}`, position: "right", fill: "var(--text-secondary)", fontSize: 12 }}
            />
            <Bar dataKey="pts" fill="var(--series-1)" radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

const minusScore = (score: string) => score.replace("-", "–");

/** `season`: an earlier season's log, whose games link to their box scores. */
function GameLog({ log, season }: { log: LogGame[]; season?: number }) {
  const [all, setAll] = useState(false);
  const shown = all ? log : log.slice(0, LOG_PAGE);
  const stat = ["pts", "reb", "ast", "stl", "blk", "tov"] as const;
  return (
    <div className="section">
      <h2>Game log</h2>
      <div className="scroll-x">
        <table className="table compact log-table">
          <thead>
            <tr>
              <th className="sticky-0">Date</th>
              <th>Opp</th>
              <th>Result</th>
              <th className="num"><ColTip label="MIN" tip="Minutes played. A dot after it means he started." /></th>
              {stat.map((k) => <th key={k} className="num">{k.toUpperCase()}</th>)}
              <th className="num"><ColTip label="FG" tip="Field goals made-attempted, threes included." /></th>
              <th className="num"><ColTip label="3P" tip="Three-pointers made-attempted." /></th>
              <th className="num"><ColTip label="FT" tip="Free throws made-attempted." /></th>
              <th className="num"><ColTip label="+/-" tip="His team's points minus the opponent's while he was on the floor." /></th>
            </tr>
          </thead>
          <tbody>
            {shown.map((g) => (
              <tr key={g.id} className={g.dnp ? "dnp-row" : undefined}>
                <td className="sticky-0 nowrap">{shortDate(g.date)}</td>
                <td className="nowrap">
                  <span className="muted at-vs">{g.home ? "vs" : "@"}</span> <TeamMark abbr={g.opp} size={18} link />
                </td>
                <td className="nowrap">
                  {g.result ? (
                    <>
                      <span className={`form-box form-${g.result}`}>{g.result}</span>{" "}
                      {season ? (
                        <Link to={pastGameLink(g.id, season)}>{minusScore(g.score)}</Link>
                      ) : g.has_page ? (
                        <Link to={`/game/${g.id}`}>{minusScore(g.score)}</Link>
                      ) : (
                        minusScore(g.score)
                      )}
                    </>
                  ) : "–"}
                  {(g.type ? gameTypeLabel(g.type) : g.playoffs ? "Playoffs" : null) && (
                    <span className="note">{g.type ? gameTypeLabel(g.type) : "Playoffs"}</span>
                  )}
                </td>
                {g.dnp ? (
                  <td colSpan={11} className="muted">Did not play · {sentence(g.dnp)}</td>
                ) : (
                  <>
                    <td className="num">{g.min}{g.starter ? <span className="starter-dot" title="Started">•</span> : null}</td>
                    {stat.map((k) => <td key={k} className={`num${k === "pts" ? " strong" : ""}`}>{g[k]}</td>)}
                    <td className="num">{g.fg}</td>
                    <td className="num">{g.tp}</td>
                    <td className="num">{g.ft}</td>
                    <td className="num">{signed(g.pm, 0)}</td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {log.length > LOG_PAGE && (
        <button type="button" className="btn" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${log.length} games`}
        </button>
      )}
    </div>
  );
}

function Seasons({ p }: { p: PlayerFile }) {
  const hasPlayoffs = (p.playoffs ?? []).length > 0;
  const [phase, setPhase] = useState<"regular" | "playoffs">(p.seasons.length ? "regular" : "playoffs");
  const playoffs = phase === "playoffs" && hasPlayoffs;
  const lines = playoffs ? (p.playoffs ?? []) : p.seasons;
  const total = playoffs ? p.all_playoffs : p.all_seasons;
  const rows: { key: string; label: string; teams: string[]; a: Averages; total?: boolean }[] = lines.map((s) => ({
    key: String(s.season),
    label: s.label,
    teams: s.teams,
    a: s,
  }));
  if (total) rows.push({ key: "all", label: "All", teams: [], a: total, total: true });
  const avg = ["min", "pts", "reb", "ast", "stl", "blk", "tov"] as const;
  return (
    <div className="section">
      <div className="section-head">
        <h2>Season by season</h2>
        {hasPlayoffs && (
          <div className="seg" role="group" aria-label="Regular season or playoffs">
            <button type="button" aria-pressed={!playoffs} onClick={() => setPhase("regular")} disabled={!p.seasons.length}>Regular season</button>
            <button type="button" aria-pressed={playoffs} onClick={() => setPhase("playoffs")}>Playoffs</button>
          </div>
        )}
      </div>
      <div className="scroll-x">
        <table className="table compact seasons-table">
          <thead>
            <tr>
              <th className="sticky-0">Season</th>
              <th>Team</th>
              <th className="num"><ColTip label="GP" tip="Games played." /></th>
              <th className="num"><ColTip label="GS" tip="Games started." /></th>
              {avg.map((k) => <th key={k} className="num">{k.toUpperCase()}</th>)}
              <th className="num">FG%</th>
              <th className="num">3P%</th>
              <th className="num">FT%</th>
              <th className="num"><ColTip label="+/-" tip="Plus-minus per game." /></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} className={r.total ? "total-row" : undefined}>
                <td className="sticky-0 nowrap">
                  {r.total ? (
                    <ColTip label="All" tip={`Every ${playoffs ? "playoff" : "regular-season"} game on this site, which has box scores back to 2021-22.`} />
                  ) : (
                    <Link
                      to={`/players?season=${r.key}${playoffs ? "&phase=playoffs" : ""}`}
                      title={`Every player's ${r.label}${playoffs ? " playoff" : ""} averages`}
                    >
                      {r.label}
                    </Link>
                  )}
                </td>
                <td className="nowrap">
                  {r.teams.length === 1 ? (
                    <TeamMark abbr={r.teams[0]} size={18} link />
                  ) : (
                    <span className="team-stack" title={r.teams.join(", ")}>
                      {r.teams.map((t) => <TeamLogo key={t} abbr={t} size={18} alt={t} />)}
                    </span>
                  )}
                </td>
                <td className="num">{r.a.gp}</td>
                <td className="num">{r.a.gs}</td>
                {avg.map((k) => <td key={k} className={`num${k === "pts" ? " strong" : ""}`}>{num(r.a[k])}</td>)}
                <td className="num">{pct1(r.a.fg_pct)}</td>
                <td className="num">{pct1(r.a.tp_pct)}</td>
                <td className="num">{pct1(r.a.ft_pct)}</td>
                <td className="num">{signed(r.a.pm)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small footnote">
        {playoffs ? "Playoff games only (the play-in counts in neither)." : `Regular season only${hasPlayoffs ? "; switch to Playoffs above for his postseason numbers" : ""}.`}{" "}
        Box scores on this site go back to 2021-22.
      </p>
    </div>
  );
}
