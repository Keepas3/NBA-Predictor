import { describe, expect, it } from "vitest";
import { elapsedSeconds, mergeLive, parseScoreboard, parseSummary, pollInterval } from "./live";
import { dayLabel, etDate, minus, niceTicks, parseStreak, sameWord, shiftDate, signed, spreadLabel, weekdayOrDate, winPct } from "./format";
import type { GameSummary } from "./api";

const scoreboard = {
  events: [
    {
      id: "1",
      competitions: [
        {
          status: { period: 3, type: { state: "in", shortDetail: "7:12 - 3rd" } },
          competitors: [
            { homeAway: "home", score: "70", team: { abbreviation: "MIA" } },
            { homeAway: "away", score: "64", team: { abbreviation: "WSH" } },
          ],
        },
      ],
    },
    {
      id: "2",
      competitions: [
        {
          status: { type: { state: "pre", shortDetail: "7:30 PM" } },
          competitors: [
            { homeAway: "home", score: "0", team: { abbreviation: "CHI" } },
            { homeAway: "away", score: "0", team: { abbreviation: "CLE" } },
          ],
        },
      ],
    },
  ],
};

const game = (over: Partial<GameSummary>): GameSummary => ({
  id: "1", date: "2026-12-03", tip: "2026-12-04T00:30:00+00:00", state: "pre", detail: null, home: "MIA", away: "WSH",
  home_pts: null, away_pts: null, neutral: false, note: null, lock: null, ...over,
});

describe("ESPN scoreboard", () => {
  it("parses live and upcoming games", () => {
    const live = parseScoreboard(scoreboard);
    expect(live.get("1")).toMatchObject({ state: "in", homeScore: 70, awayScore: 64, home: "MIA", detail: "7:12 - 3rd" });
    expect(live.get("2")).toMatchObject({ state: "pre", homeScore: null });
  });

  it("merges live scores over exported data", () => {
    const merged = mergeLive(game({}), parseScoreboard(scoreboard).get("1"));
    expect(merged).toMatchObject({ state: "in", home_pts: 70, away_pts: 64, detail: "7:12 - 3rd" });
    expect(mergeLive(game({}), undefined).state).toBe("pre");
  });
});

describe("postponed games", () => {
  const data = {
    events: [{
      id: "9",
      competitions: [{
        status: { type: { state: "post", completed: false, shortDetail: "Postponed" } },
        competitors: [
          { homeAway: "home", score: "0", team: { abbreviation: "LAL" } },
          { homeAway: "away", score: "0", team: { abbreviation: "SA" } },
        ],
      }],
    }],
  };
  it("carry no 0-0 score", () => {
    const live = parseScoreboard(data).get("9")!;
    expect(live.postponed).toBe(true);
    expect(live.homeScore).toBeNull();
    const merged = mergeLive(game({ id: "9", home_pts: 0, away_pts: 0 }), live);
    expect(merged.postponed).toBe(true);
    expect(merged.home_pts).toBeNull();
    expect(merged.away_pts).toBeNull();
  });
  it("stop the near-tip polling once the tip is hours past", () => {
    const tip = Date.parse("2026-12-04T00:30:00Z");
    expect(pollInterval([game({})], undefined, tip + 60 * 60_000)).toBe(60_000);
    expect(pollInterval([game({})], undefined, tip + 5 * 60 * 60_000)).toBe(false);
  });
});

describe("polling", () => {
  const tip = Date.parse("2026-12-04T00:30:00Z");
  it("is fast while a game is live", () => {
    expect(pollInterval([game({ state: "in" })], undefined, tip)).toBe(15_000);
    expect(pollInterval([game({})], parseScoreboard(scoreboard), tip - 3 * 3600_000)).toBe(15_000);
  });
  it("is slow near tip-off and off otherwise", () => {
    expect(pollInterval([game({})], undefined, tip - 20 * 60_000)).toBe(60_000);
    expect(pollInterval([game({})], undefined, tip - 3 * 3600_000)).toBe(false);
    expect(pollInterval([game({ state: "post" })], undefined, tip)).toBe(false);
  });
});

describe("summary box score", () => {
  it("parses linescores and players", () => {
    const box = parseSummary({
      header: { competitions: [{ status: { type: { state: "post", shortDetail: "Final" } }, competitors: [
        { id: "14", homeAway: "home", linescores: [{ displayValue: "30" }, { displayValue: "25" }] },
        { id: "27", homeAway: "away", linescores: [{ displayValue: "20" }, { displayValue: "22" }] },
      ] }] },
      boxscore: {
        teams: [{ team: { id: "14", abbreviation: "MIA" }, statistics: [{ name: "fg", label: "FG", displayValue: "40-80" }] }],
        players: [{ team: { id: "14" }, statistics: [{ labels: ["MIN", "PTS"], athletes: [{ athlete: { displayName: "Bam Adebayo" }, starter: true, stats: ["34", "21"] }] }] }],
      },
    });
    expect(box?.linescores.home).toEqual([30, 25]);
    expect(box?.teams.home.players[0].stats.PTS).toBe("21");
    expect(box?.teams.home.stats.FG).toBe("40-80");
  });

  it("places ESPN's win chances on a game clock", () => {
    expect(elapsedSeconds(1, "12:00")).toBe(0);
    expect(elapsedSeconds(2, "5:12")).toBe(720 + 720 - 312);
    expect(elapsedSeconds(4, "45.3")).toBeCloseTo(2880 - 45.3);
    expect(elapsedSeconds(5, "5:00")).toBe(2880); // overtime periods are five minutes
    expect(elapsedSeconds(5, "0.0")).toBe(3180);
  });

  it("reads win chance and each team's leaders", () => {
    const box = parseSummary({
      header: { competitions: [{ status: { type: { state: "in", shortDetail: "Q5 1:00" } }, competitors: [
        { id: "14", homeAway: "home" }, { id: "27", homeAway: "away" },
      ] }] },
      plays: [
        { id: "a", period: { number: 1 }, clock: { displayValue: "11:30" } },
        { id: "b", period: { number: 5 }, clock: { displayValue: "1:00" } },
      ],
      winprobability: [
        { playId: "a", homeWinPercentage: 0.55 },
        { playId: "gone", homeWinPercentage: 0.9 }, // a play that isn't listed is skipped
        { playId: "b", homeWinPercentage: 0.31 },
      ],
      leaders: [{ team: { id: "14" }, leaders: [
        { name: "assists", leaders: [{ athlete: { id: "9", displayName: "Davion Mitchell" }, mainStat: { value: "12", label: "AST" }, summary: "2 TO, 37 MIN" }] },
        { name: "points", leaders: [{ athlete: { id: "7", displayName: "Giannis Antetokounmpo" }, mainStat: { value: "29", label: "PTS" }, summary: "13/20 FG" }] },
        { name: "rating", leaders: [{ athlete: { displayName: "Someone" } }] },
      ] }],
    });
    expect(box?.winProb).toEqual([
      { t: 30, home: 0.55, label: "Q1 11:30" },
      { t: 2880 + 240, home: 0.31, label: "OT1 1:00" },
    ]);
    expect(box?.periods).toBe(5);
    expect(box?.leaders.home.map((l) => [l.stat, l.name, l.value])).toEqual([["PTS", "Giannis Antetokounmpo", "29"], ["AST", "Davion Mitchell", "12"]]);
    expect(box?.leaders.away).toEqual([]);
  });
});

describe("format", () => {
  it("uses the Eastern date for 'today'", () => {
    // 03:00 UTC on Dec 4 is still Dec 3 in New York
    expect(etDate(new Date("2026-12-04T03:00:00Z"))).toBe("2026-12-03");
    expect(etDate(new Date("2026-07-04T05:00:00Z"))).toBe("2026-07-04");
  });
  it("shifts dates across month ends", () => {
    expect(shiftDate("2026-11-30", 1)).toBe("2026-12-01");
  });
  it("labels spreads from the home margin", () => {
    expect(spreadLabel("MIA", "WSH", 10.4)).toBe("MIA -10.5");
    expect(spreadLabel("MIA", "WSH", -3.1)).toBe("WSH -3.0");
    expect(spreadLabel("MIA", "WSH", 0.1)).toBe("Pick'em");
  });
  it("never shows a signed zero", () => {
    expect(signed(-0.04)).toBe("0.0");
    expect(signed(0.04)).toBe("0.0");
    expect(signed(-0.4, 0)).toBe("0");
    expect(sameWord("Suspension", "suspension ")).toBe(true);
    expect(sameWord("Knee", "Out")).toBe(false);
  });
  it("makes even whole-number axis ticks", () => {
    expect(niceTicks(-9.5, -5.7)).toEqual([-10, -9, -8, -7, -6, -5]);
    expect(niceTicks(-3.2, 8.7)).toEqual([-5, 0, 5, 10]);
    expect(niceTicks(2.1, 2.4)).toEqual([2, 3]);
  });
  it("signs numbers with a real minus", () => {
    expect(signed(2.345)).toBe("+2.3");
    expect(signed(-1.25)).toBe("−1.3");
  });
});

describe("home page labels", () => {
  it("names nearby days", () => {
    expect(dayLabel("2026-12-03", "2026-12-03")).toBe("Today");
    expect(dayLabel("2026-12-04", "2026-12-03")).toBe("Tomorrow");
    expect(dayLabel("2026-12-02", "2026-12-03")).toBe("Yesterday");
    expect(dayLabel("2026-12-05", "2026-12-03")).toMatch(/Sat/);
  });
  it("uses a weekday only within the coming week", () => {
    expect(weekdayOrDate("2026-12-03", "2026-12-03")).toBe("Today");
    expect(weekdayOrDate("2026-12-04", "2026-12-03")).toBe("Tmrw");
    expect(weekdayOrDate("2026-12-06", "2026-12-03")).toMatch(/^Sun/);
    expect(weekdayOrDate("2026-12-10", "2026-12-03")).toMatch(/Dec/);
  });
  it("prints ESPN minus signs properly", () => {
    expect(minus("-5.2")).toBe("−5.2");
    expect(minus("-")).toBe("–");
    expect(minus("+3.1")).toBe("+3.1");
    expect(minus(null)).toBe("");
  });
});

describe("standings", () => {
  it("shows win percentage as a whole percent", () => {
    expect(winPct("15", "5")).toBe("75%");
    expect(winPct(2, 19)).toBe("10%");
    expect(winPct(13, 8)).toBe("62%");
    expect(winPct(0, 0)).toBe("–");
  });

  it("reads ESPN streaks", () => {
    expect(parseStreak("W3")).toEqual({ won: true, n: 3 });
    expect(parseStreak("L12")).toEqual({ won: false, n: 12 });
    expect(parseStreak("")).toBeNull();
    expect(parseStreak("-")).toBeNull();
  });
});
