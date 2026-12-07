import { useMeta } from "../api";
import { num, pct, signed } from "../format";

const FEATURE_NAMES: Record<string, string> = {
  b2b: "Second night of a back-to-back",
  three_in_four: "Third game in four nights",
  four_in_six: "Fourth game in six nights",
  rest_days: "Each extra day of rest (up to 3)",
  travel_1000km: "Per 1,000 km travelled since the last game",
  tz_shift: "Per time zone crossed",
  altitude_visitor: "Visitor playing at altitude (Denver, Utah)",
};

export function MethodologyPage() {
  const meta = useMeta();
  const bt = meta.data?.backtest;
  return (
    <section className="prose">
      <h1>How the forecasts work</h1>
      <p>
        Every game gets a win probability for each team, a predicted final score, the spread (predicted margin) and the total.
        The forecast is built in layers, and the game page shows how much each one moved the number.
      </p>

      <h2>1. Team ratings: history and current form</h2>
      <p>
        Each team gets an offense and a defense rating (points per 100 possessions better than average) and a pace (possessions per game),
        fitted to past games. Recent games count most: a game's weight halves every
        {" "}{meta.data?.half_life_days ?? "–"} days, and older seasons are discounted again when a new season starts. Fitting per possession keeps a fast team from looking like a great offense with a bad
        defense. Strength of schedule is built in, because every result is judged against the opponent's ratings. Home court is one league-wide
        number, and it is switched off at neutral sites such as the NBA Cup in Las Vegas or games abroad.
      </p>
      <p>
        The ratings give both scores, so they give the margin and the total. The win chance treats the real margin as the predicted margin plus
        noise of about {num(meta.data?.sigma ?? null)} points, a spread measured from past games.
      </p>

      <h2>2. Injuries, lineups and roster moves</h2>
      <p>
        Team ratings describe the players a team actually used. So the model asks: who is expected to play tonight, for how many minutes,
        compared with the players the ratings were built on? Each player has a value per 48 minutes (from his box scores, and from the team's margin
        with him on and off the court, shrunk toward a replacement-level player when he has played little). His expected minutes come from his recent
        games and his chance of playing, which is taken from the ESPN injury status:
      </p>
      <ul>
        {Object.entries(meta.data?.status_probs ?? {}).map(([status, p]) => (
          <li key={status}>{status[0].toUpperCase() + status.slice(1)}: {pct(p)}</li>
        ))}
        {meta.data && <li>Not listed: {pct(meta.data.not_listed_prob)}</li>}
      </ul>
      <p>
        These chances are starting guesses: the statuses are saved at every lock so they can be checked against who really played.
      </p>
      <p>
        The same comparison handles every case without counting anything twice:
      </p>
      <ul>
        <li>A player out for weeks has already left the ratings.</li>
        <li>A player coming back adds his value again.</li>
        <li>A traded player moves value from his old team to his new one.</li>
      </ul>
      <p>
        ESPN does not publish starting lineups before tip-off, so the last lock happens{" "}
        {meta.data ? `${meta.data.lock_windows.final_start_min} to ${meta.data.lock_windows.final_end_min}` : "40 to 5"} minutes before the game, using the latest injury report.
      </p>

      <h2>3. Rest and schedule</h2>
      <p>
        Back-to-backs, dense stretches, days of rest, travel distance, time zones crossed and playing at altitude.
        {bt && Object.keys(bt.coefficients.sched_margin).length > 0 ? " These effects survived the test on past seasons (points of margin):" : " Each one is kept only if the backtest shows a clear effect."}
      </p>
      {bt && Object.keys(bt.coefficients.sched_margin).length > 0 && (
        <ul>
          {Object.entries(bt.coefficients.sched_margin).map(([k, v]) => (
            <li key={k}>{FEATURE_NAMES[k] ?? k}: {signed(v, 2)} for the home side minus the away side</li>
          ))}
        </ul>
      )}

      <h2>How good is it?</h2>
      {bt ? (
        <>
          <p>
            The layer settings were fitted on {bt.tune_seasons.join(", ")} and then tested once on {bt.holdout_season} ({bt.games} games). The model
            never saw that season while it was being built, and each game was predicted only from games played before it.
          </p>
          <div className="section scroll-x">
            <table className="table compact">
              <thead><tr><th /><th className="num">Winners</th><th className="num">Brier</th><th className="num">Log loss</th><th className="num wide-only">Margin err.</th><th className="num wide-only">Total err.</th></tr></thead>
              <tbody>
                {Object.entries(bt.variants).map(([k, v]) => (
                  <tr key={k}>
                    <td className="label-col">{VARIANT_NAMES[k] ?? k}</td>
                    <td className="num">{pct(v.accuracy ?? null, 1)}</td>
                    <td className="num">{num(v.brier ?? null, 4)}</td>
                    <td className="num">{num(v.log_loss ?? null, 4)}</td>
                    <td className="num wide-only">{num(v.margin_mae ?? null, 2)}</td>
                    <td className="num wide-only">{num(v.total_mae ?? null, 2)}</td>
                  </tr>
                ))}
                <tr><td>Team with the better record</td><td className="num">{pct(bt.better_record_accuracy, 1)}</td><td /><td /><td className="wide-only" /><td className="wide-only" /></tr>
              </tbody>
            </table>
          </div>
          <p className="muted small">{bt.caveat} The betting market will usually be sharper than this model; the Track Record page compares the two on the same games.</p>
        </>
      ) : (
        <p className="muted">Backtest results appear here once published.</p>
      )}

      <h2>Data and honesty</h2>
      <ul>
        <li>Scores, box scores, injuries, standings and benchmarks come from ESPN's public site data. Live scores load straight from ESPN in your browser.</li>
        <li>Forecasts are locked before tip-off and committed to a public repository, so lock times can be checked. The Track Record page grades only locked forecasts, never ones recomputed after the fact.</li>
        <li>This is a statistics project, not betting advice. It is not affiliated with the NBA, its teams or ESPN; team names are used only to identify the games.</li>
      </ul>
      {meta.data && <p className="muted small">Model version {meta.data.model_version}. Data updated {new Date(meta.data.generated_at).toLocaleString()}.</p>}
    </section>
  );
}

const VARIANT_NAMES: Record<string, string> = {
  base: "Ratings + home court",
  "base+availability": "+ injuries & roster",
  "base+schedule": "+ rest & travel",
  full: "Full model",
  always_home: "Always pick home",
};
