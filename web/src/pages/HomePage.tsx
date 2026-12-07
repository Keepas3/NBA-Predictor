import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import type { FormGame, GameSummary, NextGame, StandingRow } from "../api";
import { NotFound, useDay, useDaysIndex, useMeta, usePastStandings, useStandings } from "../api";
import { Calendar, dayHref, ViewSwitch, type CalendarView } from "../components/Calendar";
import { pastGameLink, SeasonSelect, useSeasonParam } from "../components/seasons";
import { NewsSection } from "../components/News";
import { ColTip, Failed, GradeMark, HighlightsLink, LockBadge, Loading, useFold, TeamLogo, TeamMark, TeamName, WinLoss } from "../components/bits";
import { dayLabel, etDate, longDate, minus, num, parseStreak, pct, ptsClass, shortDate, SPREAD_TIP, spreadLabel, TOTAL_TIP, tipTime, weekdayOrDate, winPct } from "../format";
import { mergeLive, useLiveScoreboard } from "../live";

/** Today plus the next few game days get a tab each (and the last day with games, for its results). */
const UPCOMING_DAYS = 4;

/** The home page: the last day's results and the next few days of games at the top, then the standings.
 * There is no Games tab in the menu: this section is the way in to every day's page. */
export function HomePage() {
  const meta = useMeta();
  return (
    <section className="home">
      <h1>NBA {meta.data?.season_label ?? ""}</h1>
      <NewsSection />
      <UpcomingGames />
      <Standings />
    </section>
  );
}

function UpcomingGames() {
  const index = useDaysIndex();
  const today = etDate();
  const all = index.data?.days ?? [];
  // games that day: a count, null when it's on the schedule but further out than the coming week
  const count = new Map(all.map((d) => [d.date, d.games]));
  const upcoming = all.filter((d) => d.date >= today && (d.games ?? 0) > 0).slice(0, UPCOMING_DAYS);
  const recent = [...all].reverse().find((d) => d.date < today && (d.games ?? 0) > 0);
  const days = recent ? [recent, ...upcoming] : upcoming;
  const [view, setView] = useState<CalendarView>("days");
  const [picked, setPicked] = useState<string | null>(null);
  // open on today (or the next game day); the last day's results are a click away
  const fallback = upcoming[0]?.date ?? recent?.date ?? null;
  const pickable = view === "days" ? days.some((d) => d.date === picked) : !!picked && count.has(picked);
  const selected = pickable ? picked : fallback;
  const loaded = selected !== null && typeof count.get(selected) === "number";
  const day = useDay(loaded ? selected : null);
  // shown or folded away (remembered on this device); folded, nothing polls for live scores
  const [open, toggle] = useFold("games-open");
  const live = useLiveScoreboard(open && loaded ? selected : null, day.data?.games);
  const order = { in: 0, pre: 1, post: 2 } as const;
  const games = (day.data?.games ?? [])
    .map((g) => mergeLive(g, live.data?.get(g.id)))
    .sort((a, b) => order[a.state] - order[b.state] || (a.tip ?? "").localeCompare(b.tip ?? ""));
  const anyStarted = games.some((g) => g.state !== "pre" && !g.postponed);

  return (
    <div className="section">
      <div className="section-head">
        <h2>
          <button type="button" className="fold" aria-expanded={open} aria-controls="games-body" onClick={toggle} title={open ? "Hide games" : "Show games"}>
            <span className="fold-chevron" aria-hidden>▾</span>Games
          </button>
        </h2>
        <div className="games-tools">
          {open ? (
            <>
              <ViewSwitch view={view} onChange={setView} />
              <Link to={loaded ? dayHref(selected, view) : "/games"} className="small wide-only">Any date or past season →</Link>
            </>
          ) : (
            upcoming[0] && (
              <span className="muted small">
                <TabName date={upcoming[0].date} today={today} />: {upcoming[0].games} {upcoming[0].games === 1 ? "game" : "games"}
              </span>
            )
          )}
        </div>
      </div>
      {open && (
      <div id="games-body">
      {index.isLoading && <Loading what="Loading games" />}
      {index.error && <Failed error={index.error} />}
      {index.data && view === "days" && days.length === 0 && (
        <p className="muted">No games scheduled in the coming days. <Link to="/games">Browse by date</Link></p>
      )}
      {view === "days" && days.length > 0 && (
        <div className="day-tabs" role="group" aria-label="Game day">
          {days.map((d) => (
            <button
              key={d.date}
              type="button"
              className={`day-tab ${d.date === selected ? "active" : ""}`}
              aria-pressed={d.date === selected}
              onClick={() => setPicked(d.date)}
            >
              <span className="day-tab-name"><TabName date={d.date} today={today} /></span>
              <span className="day-tab-count">{d.games} {d.games === 1 ? "game" : "games"}</span>
            </button>
          ))}
        </div>
      )}
      {view !== "days" && all.length > 0 && (
        <Calendar
          key={view}
          view={view}
          count={count}
          first={all[0].date}
          last={all[all.length - 1].date}
          today={today}
          selected={selected}
          onPick={setPicked}
        />
      )}
      {view !== "days" && selected && (
        <h3 className="cal-picked">
          {longDate(selected)}
          {loaded && <Link to={dayHref(selected, view)} className="small">Open the day →</Link>}
        </h3>
      )}
      {selected && !loaded && count.get(selected) === null && (
        <p className="muted">Games are on the schedule for this day. Matchups and forecasts appear here about a week ahead.</p>
      )}
      {selected && day.isLoading && <Loading what="Loading games" />}
      {day.error && !(day.error instanceof NotFound) && <Failed error={day.error} />}
      {games.length > 0 && (
        <div className="scroll-x">
          <table className="table compact games-table">
            <thead>
              <tr>
                <th><ColTip label="Time" tip="Tip-off time, in your time zone. Once a game starts: the game clock, then Final." /></th>
                <th><ColTip label="Game" tip="Away team first, home team second (on phones, the away team is on top). Click a team for its page; click the time or the forecast for the game." /></th>
                {anyStarted && <th className="num"><ColTip label="Score" tip="The live or final score, away team first." /></th>}
                <th className="num"><ColTip label="Forecast" tip="Our predicted final score, away team first." /></th>
                <th><ColTip label={<><span className="wide-only">Win chance</span><span className="narrow-only">Win</span></>} tip="The team we favour, and its chance to win." /></th>
                <th className="num wide-only"><ColTip label="Spread" tip={SPREAD_TIP} /></th>
                <th className="num wide-only"><ColTip label="Total" tip={TOTAL_TIP} /></th>
                <th className="wide-only" aria-label="Lock or result" />
              </tr>
            </thead>
            <tbody>
              {games.map((g) => <GameRow key={g.id} g={g} showScore={anyStarted} />)}
            </tbody>
          </table>
        </div>
      )}
      {games.length > 0 && (
        <p className="muted small">
          Forecasts update with each injury report until they lock 40 to 5 minutes before tip-off. Click a game's time for
          the reasons behind its number, or a team for its page.
        </p>
      )}
      </div>
      )}
    </div>
  );
}

/** "Yesterday", "Today", "Tomorrow", else "Sat, Dec 5" (just "Sat 5" on phones). */
function TabName({ date, today }: { date: string; today: string }) {
  if (Math.abs(Date.parse(date) - Date.parse(today)) <= 864e5) return <>{dayLabel(date, today)}</>;
  const d = new Date(`${date}T12:00:00Z`);
  const weekday = d.toLocaleDateString(undefined, { weekday: "short", timeZone: "UTC" });
  return (
    <>
      {weekday}
      <span className="wide-only">, {shortDate(date)}</span>
      <span className="narrow-only"> {d.getUTCDate()}</span>
    </>
  );
}

/** Logo and nickname ("Celtics"); logo and abbreviation on phones. */
/** A team in the games table: opens the team's page. */
function MatchupSide({ abbr }: { abbr: string }) {
  return (
    <Link to={`/team/${abbr}`} className="team-mark team-link">
      <TeamLogo abbr={abbr} size={20} />
      <span className="wide-only team-mark-text"><TeamName abbr={abbr} /></span>
      <span className="narrow-only team-mark-text">{abbr}</span>
    </Link>
  );
}

/** "121–125" on one line; on phones the two numbers stack beside the stacked teams. */
function Pair({ away, home }: { away: number; home: number }) {
  return (
    <span className="pair">
      <span className={ptsClass(away, home)}>{num(away, 0)}</span>
      <span className="pair-sep rec-sep">-</span>
      <span className={ptsClass(home, away)}>{num(home, 0)}</span>
    </span>
  );
}

function GameRow({ g, showScore }: { g: GameSummary; showScore: boolean }) {
  const f = g.forecast;
  const started = g.state !== "pre" && !g.postponed;
  const fav = f ? (f.p_home >= 0.5 ? g.home : g.away) : null;
  const status = g.postponed ? "Postponed" : g.state === "pre" ? tipTime(g.tip) : g.detail ?? (g.state === "post" ? "Final" : "Live");
  // the time and the numbers open the game; the teams open their own pages
  const toGame = (children: ReactNode, label?: string) =>
    g.has_page ? <Link to={`/game/${g.id}`} className="game-link" aria-label={label}>{children}</Link> : children;
  return (
    <tr>
      <td className={`nowrap status-cell ${g.state === "in" ? "live-dot" : "muted"}`}>
        {toGame(<>{status}{g.has_page && <span className="game-link-arrow" aria-hidden> ›</span>}</>, `${status}: ${g.away} at ${g.home}, game details`)}
      </td>
      <td className="nowrap">
        <span className="matchup-teams">
          <MatchupSide abbr={g.away} />
          <span className="muted at"> @ </span>
          <MatchupSide abbr={g.home} />
        </span>
      </td>
      {showScore && (
        <td className="num score-cell">{started && g.away_pts !== null && g.home_pts !== null ? toGame(<Pair away={g.away_pts} home={g.home_pts} />) : ""}</td>
      )}
      <td className="num">{f ? toGame(<Pair away={f.away_pts} home={f.home_pts} />) : "–"}</td>
      <td className="nowrap">
        {f && fav ? <><TeamMark abbr={fav} size={18} className="fav-mark" link /> {pct(Math.max(f.p_home, 1 - f.p_home))}</> : <span className="muted">–</span>}
      </td>
      <td className="num wide-only">{f ? spreadLabel(g.home, g.away, f.margin) : "–"}</td>
      <td className="num wide-only">{f ? num(f.total, 1) : "–"}</td>
      <td className="wide-only nowrap">
        {g.grade ? <GradeMark correct={g.grade.correct} /> : <LockBadge lock={g.lock} />}
        {g.state === "post" && !g.postponed && <> <HighlightsLink away={g.away} home={g.home} date={g.date} compact /></>}
      </td>
    </tr>
  );
}

function Standings() {
  const { past, current, seasons, setSeason } = useSeasonParam();
  const now = useStandings();
  const old = usePastStandings(past?.season ?? null);
  const standings = past ? old : now;
  const today = etDate();
  const season = past?.season ?? null;
  return (
    <>
      <div className="section-head standings-head">
        <h2 className="page-section">{past ? `${past.label} final standings` : "Standings"}</h2>
        <SeasonSelect value={season} seasons={seasons} current={current} onChange={setSeason} label="Standings season" />
      </div>
      {standings.isLoading && <Loading what="Loading standings" />}
      {standings.error && <Failed error={standings.error} />}
      {standings.data && (
        <p className="muted small swipe-hint narrow-only">
          Swipe a table sideways for each team's {past ? "playoff finish" : "next game"}.
        </p>
      )}
      {standings.data?.conferences.map((c) => (
        <div className="section" key={c.name}>
          <h3>{c.name}</h3>
          <div className="scroll-x">
            <table className="table compact standings-table">
              <thead>
                <tr>
                  <th className="num sticky-1"><ColTip label="#" tip="Seed: the team's place in its conference. The top 6 make the playoffs; 7th to 10th go to the play-in tournament for the last spots." /></th>
                  <th className="sticky-2">Team</th>
                  <th className="num"><ColTip label="W" tip={past ? "Regular-season wins." : "Wins this season."} /></th>
                  <th className="num"><ColTip label="L" tip={past ? "Regular-season losses." : "Losses this season."} /></th>
                  <th className="num wide-only"><ColTip label="Win %" tip="Winning percentage: the share of its games the team has won. 75% means 3 wins in every 4 games." /></th>
                  <th className="num"><ColTip label="GB" tip="Games behind: how far the team trails the conference leader. It is the gap in wins plus the gap in losses, divided by 2. A dash means this team is the leader." /></th>
                  <th className="num wide-lg"><ColTip label="Home" tip="Record in home games, wins-losses." /></th>
                  <th className="num wide-lg"><ColTip label="Road" tip="Record in away games, wins-losses." /></th>
                  <th className="num wide-lg"><ColTip label="Strk" tip={<>Streak: the {past ? "closing" : "current"} run of straight wins (<b>▲</b>) or losses (<b>▼</b>){past ? " at the end of the regular season" : ""}. ▲ 3 means the team won its last 3 games.</>} /></th>
                  <th className="num wide-only"><ColTip label="Diff" tip="Point differential: average points scored minus points allowed per game. Often a better guide to a team's strength than its record." /></th>
                  <th><ColTip label="Form" tip={`The last five ${past ? "regular-season " : ""}games, oldest on the left: W for a win, L for a loss. Point at a box for the score; click it to open that game.`} /></th>
                  {past ? (
                    <th><ColTip label="Playoffs" tip="How far the team went: champion, the round it went out in, out in the play-in tournament, or a dash for missing both." /></th>
                  ) : (
                    <th><ColTip label="Next" tip="The next game (vs = at home, @ = away), when it is, and this team's chance to win it according to our forecast." /></th>
                  )}
                </tr>
              </thead>
              <tbody>
                {c.teams.map((t, i) => <StandingsRow key={t.abbr} t={t} i={i} today={today} season={season} />)}
              </tbody>
            </table>
          </div>
        </div>
      ))}
      {standings.data && (
        <p className="muted small legend">
          <span className="legend-line solid" /> top 6 go to the playoffs
          <span className="legend-line dashed" /> 7th to 10th play in for the last spots.
          {past
            ? " Form: last five regular-season games, oldest on the left. Playoffs: how far the team went. Final standings from ESPN."
            : " Form: last five games, oldest on the left. Next: this team's chance to win its next game. Standings from ESPN."}
        </p>
      )}
    </>
  );
}

/** ▲ 3 for three straight wins, ▼ 2 for two straight losses (spelled out for screen readers). */
function Streak({ s }: { s: string }) {
  const st = parseStreak(s);
  if (!st) return <span className="muted">–</span>;
  const words = `${st.won ? "Won" : "Lost"} ${st.n} in a row`;
  return (
    <span className={`streak ${st.won ? "streak-won" : "streak-lost"}`} title={words}>
      <span className="streak-arrow" aria-hidden>{st.won ? "▲" : "▼"}</span>
      <span aria-hidden>{st.n}</span>
      <span className="visually-hidden">{words}</span>
    </span>
  );
}

function StandingsRow({ t, i, today, season }: { t: StandingRow; i: number; today: string; season: number | null }) {
  return (
    <tr className={i === 6 ? "cut-playoff" : i === 10 ? "cut-playin" : ""}>
      <td className="num sticky-1">{t.seed}</td>
      <td className="nowrap sticky-2">
        <Link to={`/team/${t.abbr}`} className="team-cell">
          <TeamLogo abbr={t.abbr} />
          <span className="wide-only">{t.name}</span>
          <span className="narrow-only">{t.abbr}</span>
        </Link>
      </td>
      <td className="num rec-w">{t.wins}</td>
      <td className="num rec-l">{t.losses}</td>
      <td className="num wide-only">{winPct(t.wins, t.losses)}</td>
      <td className="num">{minus(t.gb)}</td>
      <td className="num wide-lg"><WinLoss record={t.home} /></td>
      <td className="num wide-lg"><WinLoss record={t.road} /></td>
      <td className="num wide-lg"><Streak s={t.streak} /></td>
      <td className="num wide-only">{minus(t.diff)}</td>
      <td className="nowrap"><Form games={t.form ?? []} season={season} /></td>
      {season ? (
        <td className="nowrap"><Finish result={t.playoffs} /></td>
      ) : (
        <td className="nowrap">{t.next ? <Next g={t.next} today={today} /> : <span className="muted">–</span>}</td>
      )}
    </tr>
  );
}

/** A past season's playoff finish; the champion gets a trophy. */
function Finish({ result }: { result?: string }) {
  if (!result) return <span className="muted">–</span>;
  return result === "Champion" ? <span className="finish-champion"><span aria-hidden>🏆 </span>Champion</span> : <span>{result}</span>;
}

function Form({ games, season }: { games: FormGame[]; season: number | null }) {
  if (!games.length) return <span className="muted">–</span>;
  return (
    <span className="form">
      {games.map((g) => {
        const label = `${shortDate(g.date)}: ${g.result === "W" ? "won" : "lost"} ${g.score.replace("-", "–")} ${g.home ? "vs" : "at"} ${g.opp}`;
        return (
          <Link
            key={g.id}
            to={season ? pastGameLink(g.id, season) : g.has_page ? `/game/${g.id}` : `/day/${g.date}`}
            className={`form-box form-${g.result}`}
            title={label}
            aria-label={label}
          >
            {g.result}
          </Link>
        );
      })}
    </span>
  );
}

function Next({ g, today }: { g: NextGame; today: string }) {
  const when = g.state === "in" ? "Live" : g.date === today ? tipTime(g.tip) : weekdayOrDate(g.date, today);
  return (
    <Link to={g.has_page ? `/game/${g.id}` : `/day/${g.date}`} className="next-game">
      <span className="next-opp">{g.home ? "vs" : "@"} <TeamMark abbr={g.opp} size={16} /></span>
      <span className={`next-when small ${g.state === "in" ? "live-dot" : "muted"}`}>{when}</span>
      {g.p_win !== null && <span className="next-p" title={`Chance to win: ${pct(g.p_win)}`}>{pct(g.p_win)}</span>}
    </Link>
  );
}
