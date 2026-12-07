import { describe, expect, it } from "vitest";
import { expandLog, foldName, pct1, positionName } from "./components/players";
import { addMonths, googleGameUrl, highlightsUrl, monthGrid, ptsClass, seasonLabel, weekStart } from "./format";

describe("player helpers", () => {
  it("matches names across accents, case and punctuation", () => {
    expect(foldName("Luka Dončić")).toBe(foldName("Luka Doncic"));
    expect(foldName("Kristaps Porziņģis")).toBe(foldName("kristaps porzingis"));
    expect(foldName("Shai Gilgeous-Alexander")).toBe("shaigilgeousalexander");
    expect(foldName("De'Aaron Fox")).toBe(foldName("DeAaron Fox"));
  });

  it("formats shooting percentages without the % sign", () => {
    expect(pct1(0.4583)).toBe("45.8");
    expect(pct1(1)).toBe("100.0");
    expect(pct1(null)).toBe("–");
    expect(pct1(undefined)).toBe("–");
  });

  it("spells out positions and passes unknown ones through", () => {
    expect(positionName("G")).toBe("Guard");
    expect(positionName("PF")).toBe("Power forward");
    expect(positionName("XX")).toBe("XX");
    expect(positionName(null)).toBeNull();
  });
});

describe("past game logs", () => {
  const columns = ["id", "date", "opp", "home", "result", "score", "starter", "type",
    "min", "pts", "reb", "ast", "stl", "blk", "tov", "pf", "fg", "tp", "ft", "pm"];

  it("expands list rows into log rows", () => {
    const [played, sat] = expandLog({
      season: 2025,
      label: "2024-25",
      columns,
      games: [
        ["g2", "2025-04-30", "MIN", 1, "L", "96-103", 1, 3, 40, 28, 7, 9, 1, 0, 2, 4, "7-18", "2-8", "12-15", -5],
        ["g1", "2025-04-28", "MIN", 0, "W", "110-99", 0, 2, "Rest"],
      ],
    });
    expect(played).toMatchObject({ id: "g2", home: true, starter: true, playoffs: true, pts: 28, fg: "7-18", pm: -5 });
    expect(played.dnp).toBeUndefined();
    expect(sat).toMatchObject({ id: "g1", home: false, starter: false, playoffs: false, dnp: "Rest" });
    expect(sat.pts).toBeUndefined();
  });

  it("lays out weeks and months, Sunday first", () => {
    expect(weekStart("2026-12-07")).toBe("2026-12-06"); // a Monday -> the Sunday before
    expect(weekStart("2026-12-06")).toBe("2026-12-06");
    expect(addMonths("2026-12-07", 1)).toBe("2027-01-01");
    expect(addMonths("2027-01-31", -1)).toBe("2026-12-01");
    const dec = monthGrid("2026-12-15");
    expect(dec.length).toBe(5);
    expect(dec[0]).toEqual([null, null, "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05"]); // Dec 1 is a Tuesday
    expect(dec[4].filter(Boolean).pop()).toBe("2026-12-31");
  });

  it("names seasons by their two years", () => {
    expect(seasonLabel(2025)).toBe("2024-25");
    expect(seasonLabel(2000)).toBe("1999-00");
  });
});

describe("ptsClass", () => {
  it("is green ahead, red behind, grey level", () => {
    expect(ptsClass(110, 104)).toBe("pts-win");
    expect(ptsClass(104, 110)).toBe("pts-lose");
    expect(ptsClass(98, 98)).toBe("pts-tie");
  });
  it("compares forecasts as shown, in whole points", () => {
    expect(ptsClass(112.4, 111.6)).toBe("pts-tie");
    expect(ptsClass(112.6, 111.4)).toBe("pts-win");
  });
  it("leaves missing scores uncoloured", () => {
    expect(ptsClass(null, 100)).toBe("");
    expect(ptsClass(100, undefined)).toBe("");
  });
});

describe("highlightsUrl", () => {
  it("searches YouTube the way the NBA titles its videos", () => {
    const url = new URL(highlightsUrl("Heat", "Pacers", "2026-12-07"));
    expect(url.origin + url.pathname).toBe("https://www.youtube.com/results");
    expect(url.searchParams.get("search_query")).toBe("Heat at Pacers full game highlights December 7, 2026");
  });
});

describe("googleGameUrl", () => {
  it("asks Google for the game on its date", () => {
    const url = new URL(googleGameUrl("Heat", "Pacers", "2026-12-07"));
    expect(url.origin + url.pathname).toBe("https://www.google.com/search");
    expect(url.searchParams.get("q")).toBe("Heat vs Pacers December 7, 2026");
  });
});
