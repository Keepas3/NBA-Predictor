import { Link, useParams } from "react-router";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { NotFound, useTeam } from "../api";
import { GameCard } from "../components/GameCard";
import { Failed, Loading, StatusPill, TeamLogo } from "../components/bits";
import { etDate, niceTicks, num, sameWord, shortDate, signed } from "../format";

export function TeamPage() {
  const { abbr = "" } = useParams();
  const team = useTeam(abbr);
  if (team.isLoading) return <Loading />;
  if (team.error instanceof NotFound) return <div className="empty">Unknown team. <Link to="/ratings">All teams</Link></div>;
  if (team.error || !team.data) return <Failed error={team.error} />;
  const t = team.data;
  const today = etDate();
  const upcoming = t.schedule.filter((g) => g.state !== "post" && g.date >= today).slice(0, 6);
  const nets = t.history.map((h) => h.net);
  const ticks = niceTicks(Math.min(...nets), Math.max(...nets));
  const recent = t.schedule.filter((g) => g.state === "post").slice(-8).reverse();

  return (
    <section>
      <header className="team-hero">
        <TeamLogo abbr={t.team.abbr} size={64} />
        <div>
          <h1>{t.team.name}</h1>
          <div className="muted">
            {t.rating.record} · {t.team.conference}ern Conference, {t.team.division} · power rank #{t.rank}
          </div>
        </div>
      </header>

      <div className="stat-tiles">
        <Tile label="Net rating" value={signed(t.rating.net)} hint="points per 100 possessions vs average" />
        <Tile label="Offense" value={signed(t.rating.off)} hint="per 100 possessions" />
        <Tile label="Defense" value={signed(t.rating.def)} hint="per 100, higher is better" />
        <Tile label="Pace" value={num(t.rating.pace)} hint="possessions per 48" />
      </div>

      {t.history.length > 1 && (
        <div className="card">
          <h2>Net rating this season</h2>
          <div className="chart" style={{ height: 220 }}>
            <ResponsiveContainer>
              <LineChart data={t.history} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
                <CartesianGrid stroke="var(--grid)" vertical={false} />
                <XAxis dataKey="date" tickFormatter={shortDate} stroke="var(--axis)" tick={{ fill: "var(--text-secondary)", fontSize: 12 }} minTickGap={40} />
                <YAxis
                  stroke="var(--axis)"
                  tick={{ fill: "var(--text-secondary)", fontSize: 12 }}
                  width={36}
                  domain={[ticks[0], ticks[ticks.length - 1]]}
                  ticks={ticks}
                  tickFormatter={(v: number) => signed(v, 0)}
                />
                <ReferenceLine y={0} stroke="var(--axis)" />
                <Tooltip
                  contentStyle={{ background: "var(--surface-2)", border: "1px solid var(--border)", borderRadius: 8 }}
                  labelFormatter={(d) => shortDate(String(d))}
                  formatter={(v) => [signed(Number(v)), "Net rating"]}
                />
                <Line type="monotone" dataKey="net" stroke="var(--series-1)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {upcoming.length > 0 && (
        <>
          <h2>Next games</h2>
          <div className="grid">{upcoming.map((g) => <GameCard key={g.id} g={g} dated />)}</div>
        </>
      )}

      <div className="card">
        <h2>Roster</h2>
        <div className="scroll-x">
          <table className="table compact">
            <thead>
              <tr>
                <th>Player</th><th>Pos</th>
                <th className="num" title="Recent minutes per game">Min</th>
                <th className="num" title="Games played this season">GP</th>
                <th className="num" title="Points of margin per game he is worth to the team vs an average player in his minutes">Impact</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {t.roster.map((p) => (
                <tr key={p.id ?? p.name}>
                  <td>
                    {p.jersey ? <span className="muted">#{p.jersey} </span> : null}
                    {p.id ? <Link to={`/player/${p.id}`} className="player-link">{p.name}</Link> : p.name}
                  </td>
                  <td>{p.pos}</td>
                  <td className="num">{num(p.minutes, 0)}</td>
                  <td className="num">{p.games}</td>
                  <td className="num">{p.impact === null ? "–" : signed(p.impact)}</td>
                  <td><StatusPill status={p.status} /> <span className="muted small">{sameWord(p.injury, p.status) ? "" : p.injury ?? ""}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {recent.length > 0 && (
        <>
          <h2>Recent results</h2>
          <div className="grid">{recent.map((g) => <GameCard key={g.id} g={g} dated />)}</div>
        </>
      )}
    </section>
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
