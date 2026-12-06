import { describe, expect, it } from "vitest";
import { expandLog, foldName, pct1, positionName } from "./components/players";
import { seasonLabel } from "./format";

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

  it("names seasons by their two years", () => {
    expect(seasonLabel(2025)).toBe("2024-25");
    expect(seasonLabel(2000)).toBe("1999-00");
  });
});
