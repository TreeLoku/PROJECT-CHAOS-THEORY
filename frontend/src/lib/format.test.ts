import { describe, expect, it } from "vitest";
import { axis, change, count, euroAxis, euros, NONE, percent, price, relative, words } from "./format.ts";

describe("format", () => {
  it("writes money without inventing a value for missing data", () => {
    expect(euros("10000.00")).toBe("€10,000");
    expect(euros("-1234.56")).toBe("−€1,235");
    expect(euros("-0.40")).toBe("€0");
    expect(euros("1614705.27")).toBe("€1.6M");
    expect(price("5.5")).toBe("€5.50");
    expect(price("-1234.56")).toBe("−€1,234.56");
    for (const missing of [null, undefined]) {
      expect([euros(missing), price(missing), count(missing), percent(missing), change(missing)]).toEqual(Array(5).fill(NONE));
    }
  });
  it("signs changes in both directions", () => {
    expect([change(0.123), change(-0.05), change(0)]).toEqual(["+12.3%", "−5.0%", "0.0%"]);
  });
  it("shortens axis labels only when they are long", () => {
    expect([axis(5000), axis(35000), axis(-0.25)]).toEqual(["5,000", "35K", "−0.25"]);
    expect([euroAxis(70000), euroAxis(-0.25)]).toEqual(["€70K", "−€0.25"]);
  });
  it("has no relative change without a base", () => {
    expect(relative("110", "100")).toBeCloseTo(0.1);
    expect(relative("-50", "-100")).toBeCloseTo(0.5);
    expect(relative("5", "0.00")).toBeNull();
    expect(relative("5", null)).toBeNull();
  });
  it("turns identifiers into words", () => {
    expect(words("co_marketing")).toBe("Co marketing");
  });
});
