import { Link } from "react-router";
import type { Injury, PlayerImpact, Step } from "../api";
import { pct, sameWord, signed } from "../format";
import { ColTip, StatusPill, TeamMark } from "./bits";
import { foldName, PlayerLink } from "./players";

/** "Why": each layer's contribution to the predicted margin, on one diverging scale.
 * Bars right of center favour the home team, left favour the away team. */
export function Breakdown({ steps, home, away, margin }: { steps: Step[]; home: string; away: string; margin: number }) {
  const rows = [...steps, { label: "Predicted margin", margin }];
  const scale = Math.max(4, ...rows.map((r) => Math.abs(r.margin)));
  return (
    <div className="breakdown" role="table" aria-label="How the predicted margin is built">
      <div className="breakdown-axis muted small" aria-hidden>
        <span>← <span className="wide-only">favours </span><TeamMark abbr={away} size={16} /></span>
        <span><span className="wide-only">favours </span><TeamMark abbr={home} size={16} /> →</span>
      </div>
      {rows.map((r, i) => {
        const total = i === rows.length - 1;
        const w = (Math.abs(r.margin) / scale) * 50;
        const fav = r.margin > 0.05 ? home : r.margin < -0.05 ? away : null;
        return (
          <div className={`breakdown-row ${total ? "total" : ""}`} role="row" key={r.label}>
            <span className="breakdown-label" role="cell">{r.label}</span>
            <span className="breakdown-bar" role="cell" aria-hidden>
              <span className="breakdown-mid" />
              <span
                className={`breakdown-fill ${r.margin >= 0 ? "pos" : "neg"}`}
                style={r.margin >= 0 ? { left: "50%", width: `${w}%` } : { right: "50%", width: `${w}%` }}
              />
            </span>
            <span className="breakdown-value" role="cell">
              {Math.abs(r.margin) < 0.05 ? "0.0" : `${fav} +${Math.abs(r.margin).toFixed(1)}`}
            </span>
          </div>
        );
      })}
    </div>
  );
}

/** "Back Dec 8"; the year too when it isn't the game's ("Oct 1, 2027"). */
function returnLabel(date: string, gameDate: string): string {
  const d = new Date(`${date}T12:00:00Z`);
  if (Number.isNaN(d.getTime())) return "";
  const sameYear = date.slice(0, 4) === gameDate.slice(0, 4);
  return `back ${d.toLocaleDateString(undefined, { month: "short", day: "numeric", ...(sameYear ? {} : { year: "numeric" }), timeZone: "UTC" })}`;
}

function InjuryNote({ status, injury, returns, gameDate }: { status: string | null; injury: string | null; returns?: string | null; gameDate: string }) {
  const bits = [injury && !sameWord(injury, status) ? injury : null, returns ? returnLabel(returns, gameDate) : null].filter(Boolean);
  return bits.length ? <span className="muted small"> {bits.join(", ")}</span> : null;
}

/** One team's half of "Injuries and who moves the number": the players whose expected minutes move the
 * forecast (from the forecast itself), then the rest of the injury report, who don't move it.
 * `injuries` is null once the game has started: the report has moved on by then. */
export function TeamAvailability({ team, players, injuries, gameDate }: {
  team: string;
  players: PlayerImpact[];
  injuries: Injury[] | null;
  gameDate: string;
}) {
  // the injury report's line for a player: by ESPN id, else by name
  const byKey = new Map<string, Injury>();
  for (const r of injuries ?? []) {
    if (r.id) byKey.set(`id:${r.id}`, r);
    if (r.name) byKey.set(`name:${foldName(r.name)}`, r);
  }
  const used = new Set<Injury>();
  const moving = players.map((p) => {
    const r = byKey.get(`id:${p.athlete_id}`) ?? (p.name ? byKey.get(`name:${foldName(p.name)}`) : undefined);
    if (r) used.add(r);
    return { p, r };
  });
  const rest = (injuries ?? []).filter((r) => !used.has(r));
  return (
    <div className="scroll-x">
      <table className="table compact availability">
        <thead>
          <tr>
            <th><TeamMark abbr={team} size={18} label="short" link /></th>
            <th>Status</th>
            <th className="num"><ColTip label="Plays" tip="His chance to play, from his injury status." /></th>
            <th className="num"><ColTip label="Min" tip="Minutes we expect him to play tonight / his usual share in the games the team ratings are built on." /></th>
            <th className="num"><ColTip label="Effect" tip="Points of predicted margin this moves for his team. A dash: on the injury report, but not moving the number (out long enough that the ratings already reflect it, or rarely plays)." /></th>
          </tr>
        </thead>
        <tbody>
          {moving.map(({ p, r }) => (
            <tr key={p.athlete_id}>
              <td><PlayerLink id={p.athlete_id} name={p.name} /></td>
              <td>
                <StatusPill status={p.status} />
                <InjuryNote status={p.status} injury={p.injury ?? r?.injury ?? null} returns={r?.return_date} gameDate={gameDate} />
                {!p.status && p.minutes_usual === 0 && <span className="muted small">new to the team</span>}
                {!p.status && p.minutes_usual > 0 && p.minutes_now > p.minutes_usual && <span className="muted small">back / bigger role</span>}
              </td>
              <td className="num">{pct(p.play_prob)}</td>
              <td className="num">{p.minutes_now.toFixed(0)} / {p.minutes_usual.toFixed(0)}</td>
              <td className={`num ${p.points < 0 ? "neg-text" : "pos-text"}`}>{signed(p.points)}</td>
            </tr>
          ))}
          {rest.map((r, i) => (
            <tr key={`injury-${r.id ?? i}`} className="no-effect">
              <td><PlayerLink id={r.id} name={r.name} /></td>
              <td>
                <StatusPill status={r.status} />
                <InjuryNote status={r.status} injury={r.injury} returns={r.return_date} gameDate={gameDate} />
              </td>
              <td className="num muted">–</td>
              <td className="num muted">–</td>
              <td className="num muted">–</td>
            </tr>
          ))}
          {moving.length === 0 && rest.length === 0 && (
            <tr>
              <td colSpan={5} className="muted small">
                {injuries ? "Nobody on the injury report, and no" : "No"} player changes big enough to move <Link to={`/team/${team}`}>{team}</Link>'s number.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
