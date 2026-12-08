import { Link, NavLink, Outlet, ScrollRestoration, useLocation } from "react-router";
import { useDay, useMeta } from "./api";
import { TeamMark } from "./components/bits";
import { etDate } from "./format";
import { useLiveScoreboard } from "./live";
import { HUB_URL, SPORTS, THIS_SPORT } from "./sports";

/** The brand mark: the same ball as the browser-tab icon (index.html), basketball orange in either theme. */
function Basketball() {
  return (
    <svg className="brand-ball" viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" focusable="false">
      <circle cx="12" cy="12" r="11.25" fill="#f47230" stroke="#191919" strokeWidth="1.1" />
      <path
        d="M0.75 12h22.5M12 0.75v22.5M4.1 4.1c4.4 4.4 4.4 11.4 0 15.8M19.9 4.1c-4.4 4.4-4.4 11.4 0 15.8"
        fill="none"
        stroke="#191919"
        strokeWidth="1.1"
      />
    </svg>
  );
}

export function Layout() {
  const meta = useMeta();
  const { pathname } = useLocation();
  const inPlayers = /^\/players?(\/|$)/.test(pathname);
  return (
    <div className="app">
      <header className="topbar">
        <div className="topbar-inner">
          <Link to="/" className="brand">
            <Basketball /> NBA Forecaster
          </Link>
          <nav className="nav">
            <NavLink to="/ratings">Ratings</NavLink>
            <NavLink to="/players" className={() => (inPlayers ? "active" : "")}>Players</NavLink>
            <NavLink to="/track-record">Track record</NavLink>
            <NavLink to="/methodology"><span className="wide-only">How it works</span><span className="narrow-only">About</span></NavLink>
          </nav>
          <SportSwitch />
        </div>
        <LiveBanner />
      </header>
      <main className="main">
        <Outlet />
      </main>
      <footer className="footer muted small">
        <p>
          A statistics project, not betting advice. Not affiliated with the NBA, its teams or ESPN; team names and logos belong to their teams. Data: ESPN.
          {meta.data && <> Updated {new Date(meta.data.generated_at).toLocaleString()} · {meta.data.season_label} season.</>}
        </p>
        <p className="footer-links">
          <Link to="/privacy">Privacy</Link>
          <span aria-hidden> · </span>
          <Link to="/terms">Terms of use</Link>
        </p>
      </footer>
      {/* a new page starts at the top; back and forward return to where you were */}
      <ScrollRestoration />
    </div>
  );
}

/** Links to the other sports' forecasters and the hub page above them; this sport is highlighted. */
function SportSwitch() {
  return (
    <nav className="sport-switch" aria-label="Sports">
      <a href={HUB_URL} title="All sports: today's games and every forecaster">All</a>
      {SPORTS.map((s) =>
        s.key === THIS_SPORT ? (
          <span key={s.key} className="active" aria-current="page">{s.label}</span>
        ) : (
          <a key={s.key} href={s.url} title={s.name}>{s.label}</a>
        ),
      )}
    </nav>
  );
}

/** Today's games that are live right now, on every page. Polls only while something is live or about to tip. */
function LiveBanner() {
  const today = etDate();
  const day = useDay(today);
  const live = useLiveScoreboard(today, day.data?.games);
  const games = [...(live.data?.values() ?? [])].filter((g) => g.state === "in");
  if (!games.length) return null;
  const ids = new Set(day.data?.games.map((g) => g.id));
  return (
    <div className="live-banner" aria-live="polite">
      <span className="live-dot small">LIVE</span>
      {games.map((g) => (
        <Link key={g.id} to={ids.has(g.id) ? `/game/${g.id}` : "/games"} className="live-item">
          <TeamMark abbr={g.away} size={18} /> {g.awayScore}
          <span className="muted"> – </span>
          {g.homeScore} <TeamMark abbr={g.home} size={18} />
          <span className="muted small"> {g.detail}</span>
        </Link>
      ))}
    </div>
  );
}
