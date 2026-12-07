// Shapes of the JSON files written by src/nba_predictor/export/site.py, and their loaders.
import { useQuery } from "@tanstack/react-query";

export interface TeamInfo {
  id: string;
  abbr: string;
  name: string;
  short: string;
  color: string | null;
  alt_color: string | null;
  conference: string;
  division: string;
}

export interface ForecastNumbers {
  p_home: number;
  home_pts: number;
  away_pts: number;
  margin: number;
  total: number;
  source?: string;
}

export interface GameSummary {
  id: string;
  date: string;
  tip: string | null;
  state: "pre" | "in" | "post";
  detail: string | null;
  home: string;
  away: string;
  home_pts: number | null;
  away_pts: number | null;
  /** Called off (ESPN: final but not completed); no score, never graded. */
  postponed?: boolean;
  neutral: boolean;
  note: string | null;
  lock: "early" | "final" | null;
  /** games/{id}.json exists (the game has a lock or a current forecast) */
  has_page?: boolean;
  forecast?: ForecastNumbers;
  grade?: { correct: boolean; basis: string; margin_error: number; total_error: number };
}

export interface Step {
  label: string;
  margin: number;
}

export interface PlayerImpact {
  athlete_id: string;
  name: string | null;
  points: number;
  minutes_now: number;
  minutes_usual: number;
  play_prob: number;
  status: string | null;
  injury: string | null;
}

export interface TeamForecast {
  team_id: string;
  off: number;
  def: number;
  net: number;
  pace: number;
  record: string;
  schedule: Record<string, number>;
  players: PlayerImpact[];
}

export interface Forecast extends ForecastNumbers {
  game_id: string;
  tip_utc: string;
  poss: number;
  steps: Step[];
  teams: { home: TeamForecast; away: TeamForecast };
  model_version: string;
}

export interface Benchmarks {
  bpi_home: number | null;
  market_spread_home: number | null;
  market_total: number | null;
  market_provider: string | null;
  ml_home: number | null;
  ml_away: number | null;
}

export interface Lock extends ForecastNumbers {
  game_id: string;
  basis: "early" | "final";
  locked_at: string;
  tip_utc: string;
  steps: Step[];
  players: { home: PlayerImpact[]; away: PlayerImpact[] };
  benchmarks: Benchmarks;
  model_version: string;
}

export interface Injury {
  /** ESPN athlete id */
  id?: string | null;
  name: string | null;
  status: string | null;
  injury: string | null;
  return_date: string | null;
  comment: string | null;
  updated: string | null;
}

export interface GameDetail extends GameSummary {
  venue: string | null;
  /** season W-L as of the latest export */
  records?: { home: string; away: string };
  current: Forecast | null;
  locks: { early?: Lock; final?: Lock };
  teams: { home: TeamInfo; away: TeamInfo };
  injuries: { home: Injury[]; away: Injury[] };
}

export interface DaysIndex {
  season: number;
  today: string;
  /** `games` is null for dates past the coming week: on the schedule, matchups not loaded yet */
  days: { date: string; games: number | null }[];
}

export interface RatingRow {
  rank: number;
  abbr: string;
  name: string;
  net: number;
  off: number;
  def: number;
  pace: number;
  record: string;
  conference: string;
}

export interface RosterRow {
  /** ESPN athlete id; players/{id}.json exists for everyone on a roster */
  id?: string;
  name: string;
  pos: string | null;
  jersey: string | null;
  minutes: number | null;
  games: number;
  impact: number | null;
  status: string | null;
  injury: string | null;
}

/** Per-game averages over the games a player got on the floor; `gp` 0 means none yet. */
export interface Averages {
  gp: number;
  gs?: number;
  min?: number;
  pts?: number;
  reb?: number;
  ast?: number;
  stl?: number;
  blk?: number;
  tov?: number;
  pf?: number;
  fg_pct?: number | null;
  tp_pct?: number | null;
  ft_pct?: number | null;
  fgm?: number;
  fga?: number;
  tpm?: number;
  tpa?: number;
  ftm?: number;
  fta?: number;
  pm?: number | null;
}

export interface PlayerRow extends Averages {
  id: string;
  name: string;
  /** current team (roster), else the team of his latest game; a past season: his last team that season */
  team: string | null;
  /** a past season: every team he played for, in order */
  teams?: string[];
  pos: string | null;
  /** this season only */
  status?: string | null;
  /** this season only. Model value: points of margin per game vs an average player in his minutes */
  impact?: number | null;
}

export interface LogGame {
  id: string;
  date: string;
  opp: string;
  home: boolean;
  result: "W" | "L" | null;
  /** his team's points first */
  score: string;
  starter: boolean;
  /** 2 regular season, 3 playoffs, 5 play-in */
  type?: number;
  playoffs: boolean;
  has_page: boolean;
  /** did not play, with ESPN's reason ("Coach's decision", an injury, ...) */
  dnp?: string;
  min?: number;
  pts?: number;
  reb?: number;
  ast?: number;
  stl?: number;
  blk?: number;
  tov?: number;
  pf?: number;
  fg?: string;
  tp?: string;
  ft?: string;
  pm?: number | null;
}

export interface SeasonLine extends Averages {
  season: number;
  label: string;
  teams: string[];
}

export interface PlayerFile {
  id: string;
  name: string;
  pos: string | null;
  team: string | null;
  on_roster: boolean;
  jersey: string | null;
  age: number | null;
  height: string | null;
  weight: string | null;
  experience: number | null;
  college: string | null;
  headshot: boolean;
  injury: { status: string | null; injury: string | null; return_date: string | null; comment: string | null } | null;
  value: { impact: number; minutes: number } | null;
  averages: Averages;
  /** regular season, oldest first */
  seasons: SeasonLine[];
  /** averages over every regular-season game on file, when there is more than one season */
  all_seasons: Averages | null;
  /** playoff averages, oldest first (the play-in counts in neither) */
  playoffs?: SeasonLine[];
  all_playoffs?: Averages | null;
  /** the last season he played in ("2023-24") */
  last_season: string | null;
  /** this season, newest first */
  log: LogGame[];
  /** earlier seasons with a game log file (players/{id}/{season}.json) */
  log_seasons?: number[];
}

export interface TeamFile {
  team: TeamInfo;
  rank: number;
  rating: RatingRow;
  history: { date: string; net: number }[];
  roster: RosterRow[];
  injuries: Injury[];
  schedule: GameSummary[];
}

export interface StandingRow {
  abbr: string;
  name: string;
  wins: string;
  losses: string;
  pct: string;
  gb: string;
  seed: string;
  streak: string;
  last10: string;
  home: string;
  road: string;
  diff: string;
  /** last five results, oldest first (a past season: its last five regular-season games) */
  form?: FormGame[];
  next?: NextGame | null;
  /** past seasons: how far the team went ("Champion", "Lost 2nd round", "Lost play-in"); absent = missed out */
  playoffs?: string;
}

export interface FormGame {
  id: string;
  date: string;
  opp: string;
  home: boolean;
  result: "W" | "L";
  /** this team's points first: "112-104" */
  score: string;
  has_page: boolean;
}

export interface NextGame {
  id: string;
  date: string;
  tip: string | null;
  state: "pre" | "in" | "post";
  opp: string;
  home: boolean;
  /** this team's chance to win, from the latest forecast or lock */
  p_win: number | null;
  has_page: boolean;
}

export interface Metrics {
  n: number;
  accuracy: number | null;
  brier?: number | null;
  log_loss?: number | null;
  margin_mae?: number;
  total_mae?: number;
}

export interface CalibrationBin {
  lo: number;
  hi: number;
  n: number;
  predicted: number;
  actual: number;
}

export interface TrackSummary {
  n: number;
  final_locks?: number;
  missed_final_locks?: number;
  model?: Metrics;
  always_home?: Metrics;
  head_to_head?: Record<string, { benchmark: Metrics; model: Metrics }>;
  calibration?: CalibrationBin[];
  weekly?: { week: string; n: number; accuracy: number; brier: number }[];
}

export interface GradedGame {
  game_id: string;
  date: string;
  basis: string;
  locked_at: string;
  home: string;
  away: string;
  p_home: number;
  pred_home_pts: number;
  pred_away_pts: number;
  home_pts: number;
  away_pts: number;
  correct: boolean;
  bpi_home: number | null;
  market_p_home: number | null;
}

export interface BacktestSummary {
  holdout_season: string;
  tune_seasons: string[];
  games: number;
  variants: Record<string, Partial<Metrics>>;
  better_record_accuracy: number;
  comparisons: Record<string, { mean_diff: number; lo: number; hi: number }>;
  coefficients: {
    k_box: number;
    k_onoff: number;
    sched_margin: Record<string, number>;
    sched_total: Record<string, number>;
    sigma: number;
  };
  caveat: string;
}

export interface Meta {
  season: number;
  season_label: string;
  today: string;
  model_version: string;
  sigma: number;
  half_life_days: number | null;
  season_carry: number;
  status_probs: Record<string, number>;
  not_listed_prob: number;
  lock_windows: { early_hours: number; final_start_min: number; final_end_min: number };
  ratings_as_of: string | null;
  backtest: BacktestSummary | null;
  teams: TeamInfo[];
  generated_at: string;
  content_hash: string;
}

const DATA = `${import.meta.env.BASE_URL}data/`;

export class NotFound extends Error {}

export async function fetchData<T>(path: string): Promise<T> {
  const res = await fetch(DATA + path, { cache: "no-cache" });
  if (res.status === 404) throw new NotFound(path);
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  // GitHub Pages answers a missing file with 404; dev servers answer with the app page instead
  if ((res.headers.get("content-type") ?? "").includes("text/html")) throw new NotFound(path);
  return (await res.json()) as T;
}

const FIVE_MIN = 5 * 60 * 1000;

function useData<T>(path: string | null) {
  return useQuery({
    queryKey: ["data", path],
    queryFn: () => fetchData<T>(path as string),
    enabled: path !== null,
    staleTime: FIVE_MIN,
    retry: (count, err) => !(err instanceof NotFound) && count < 2,
  });
}

export const useMeta = () => useData<Meta>("meta.json");
export const useDaysIndex = () => useData<DaysIndex>("days/index.json");
export const useDay = (date: string | null) => useData<{ date: string; games: GameSummary[] }>(date ? `days/${date}.json` : null);
export const useGame = (id: string) => useData<GameDetail>(`games/${id}.json`);
export const useTeam = (abbr: string) => useData<TeamFile>(`teams/${abbr}.json`);
export const useRatings = () => useData<{ as_of: string; home_court_per100: number; league_eff: number; teams: RatingRow[] }>("ratings.json");
export const useStandings = () => useData<{ conferences: { name: string; teams: StandingRow[] }[] }>("standings.json");
export const useTrackRecord = () => useData<{ summary: TrackSummary; games: GradedGame[] }>("track-record.json");
export const usePlayers = () =>
  useData<{ season: number; season_label: string; players: PlayerRow[]; /** everyone with a page */ page_ids?: string[] }>("players.json");
export const usePlayer = (id: string) => useData<PlayerFile>(`players/${id}.json`);
/** An earlier season's game log: rows as lists in `columns` order; a game he sat out has the first
 * eight columns and then the reason. */
export interface PastLogFile {
  season: number;
  label: string;
  columns: string[];
  games: (string | number | null)[][];
}
export const usePlayerLog = (id: string, season: number | null) => useData<PastLogFile>(season ? `players/${id}/${season}.json` : null);

export interface SeasonInfo {
  /** the year it ends: 2025 is 2024-25 */
  season: number;
  label: string;
  /** first and last game dates on file */
  first: string;
  last: string;
  /** seasons/{season}/playoffs.json exists (playoff games played so far) */
  playoffs?: boolean;
}

/** A finished season's game: regular season (type 2), playoffs (3) or play-in (5). */
export interface PastGame {
  id: string;
  date: string;
  /** tip-off, UTC ISO (absent in exports made before it was added) */
  tip?: string | null;
  type: number;
  away: string;
  home: string;
  away_pts: number | null;
  home_pts: number | null;
  /** overtime periods */
  ot: number;
  note: string | null;
}

export const useSeasons = () => useData<{ current: number; seasons: SeasonInfo[] }>("seasons/index.json");
export const usePastGames = (season: number | null) => useData<{ season: number; games: PastGame[] }>(season ? `seasons/${season}/games.json` : null);
export const usePastStandings = (season: number | null) =>
  useData<{ conferences: { name: string; teams: StandingRow[] }[] }>(season ? `seasons/${season}/standings.json` : null);
export const usePlayoffPlayers = (season: number | null) =>
  useData<{ season: number; season_label: string; players: PlayerRow[] }>(season ? `seasons/${season}/playoffs.json` : null);
export const usePastPlayers = (season: number | null) =>
  useData<{ season: number; season_label: string; players: PlayerRow[] }>(season ? `seasons/${season}/players.json` : null);
