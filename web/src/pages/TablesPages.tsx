import { useState } from "react";
import { Link } from "react-router";
import { useRatings } from "../api";
import { Failed, Loading, TeamLogo } from "../components/bits";
import { num, shortDate, signed } from "../format";

type SortKey = "rank" | "off" | "def" | "pace";

export function RatingsPage() {
  const ratings = useRatings();
  const [sort, setSort] = useState<SortKey>("rank");
  if (ratings.isLoading) return <Loading />;
  if (ratings.error || !ratings.data) return <Failed error={ratings.error} />;
  const r = ratings.data;
  const rows = [...r.teams].sort((a, b) => (sort === "rank" ? a.rank - b.rank : b[sort] - a[sort]));
  const header = (key: SortKey, label: string, title: string, extra = "") => (
    <th className={`num ${extra}`} aria-sort={sort === key ? (key === "rank" ? "ascending" : "descending") : undefined}>
      <button className={`sort ${sort === key ? "active" : ""}`} onClick={() => setSort(key)} title={title}>{label}</button>
    </th>
  );
  return (
    <section>
      <h1>Power ratings</h1>
      <p className="muted">
        How many points per 100 possessions each team is better than average, from past games, recent ones counting most. As of {r.as_of ? shortDate(r.as_of) : "–"}; home court is worth {num(r.home_court_per100)} per 100.
      </p>
      <div className="card scroll-x">
        <table className="table">
          <thead>
            <tr>
              {header("rank", "#", "Rank by net rating", "sticky-1")}
              <th className="sticky-2">Team</th>
              <th className="num wide-only">Record</th>
              <th className="num">Net</th>
              {header("off", "Offense", "Points scored per 100 vs average")}
              {header("def", "Defense", "Points allowed per 100, better than average")}
              {header("pace", "Pace", "Possessions per 48")}
            </tr>
          </thead>
          <tbody>
            {rows.map((t) => (
              <tr key={t.abbr}>
                <td className="num sticky-1">{t.rank}</td>
                <td className="nowrap sticky-2">
                  <Link to={`/team/${t.abbr}`} className="team-cell">
                    <TeamLogo abbr={t.abbr} />
                    <span className="wide-only">{t.name}</span>
                    <span className="narrow-only">{t.abbr}</span>
                  </Link>
                </td>
                <td className="num wide-only">{t.record}</td>
                <td className="num"><NetBar value={t.net} /></td>
                <td className="num">{signed(t.off)}</td>
                <td className="num">{signed(t.def)}</td>
                <td className="num">{num(t.pace)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function NetBar({ value }: { value: number }) {
  const w = Math.min(Math.abs(value) / 15, 1) * 50;
  return (
    <span className="netbar" title={signed(value)}>
      <span className="netbar-track">
        <span className="breakdown-mid" />
        <span className={`breakdown-fill ${value >= 0 ? "pos" : "neg"}`} style={value >= 0 ? { left: "50%", width: `${w}%` } : { right: "50%", width: `${w}%` }} />
      </span>
      <span className="netbar-value">{signed(value)}</span>
    </span>
  );
}
