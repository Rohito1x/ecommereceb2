import { describe, expect, it } from "vitest";

import {
  calcLineTotalPaisa,
  formatPaisaToNpr,
  formatQty,
  parseNprToPaisa,
  parseQtyRational,
  paisaToSafeNumber,
  toPaisaString,
} from "./money";

describe("formatPaisaToNpr", () => {
  it("formats whole rupees", () => {
    expect(formatPaisaToNpr("250000")).toBe("NPR 2,500.00");
    expect(formatPaisaToNpr(BigInt(0))).toBe("NPR 0.00");
  });

  it("formats paisa remainders without float math", () => {
    expect(formatPaisaToNpr("125050")).toBe("NPR 1,250.50");
    expect(formatPaisaToNpr("5")).toBe("NPR 0.05");
    expect(formatPaisaToNpr("125")).toBe("NPR 1.25");
  });

  it("keeps negative balances signed", () => {
    expect(formatPaisaToNpr("-5")).toBe("-NPR 0.05");
    expect(formatPaisaToNpr("-2906600")).toBe("-NPR 29,066.00");
  });

  it("handles bigint inputs and huge exact values beyond Number range", () => {
    expect(formatPaisaToNpr(2906600n)).toBe("NPR 29,066.00");
    const huge = 10n ** 20n; // 10^20 paisa — impossible via float math
    expect(formatPaisaToNpr(huge)).toBe(`NPR 1,000,000,000,000,000,000.00`);
  });

  it("rejects non-integer input at the boundary", () => {
    expect(() => formatPaisaToNpr("12.5")).toThrow(/integer/);
    expect(() => formatPaisaToNpr("")).toThrow(/integer/);
    expect(() => formatPaisaToNpr("abc")).toThrow(/integer/);
  });
});

describe("toPaisaString", () => {
  it("converts exact JSON integers at the boundary", () => {
    expect(toPaisaString(125050)).toBe("125050");
    expect(toPaisaString("125050")).toBe("125050");
    expect(toPaisaString(125050n)).toBe("125050");
  });

  it("refuses numbers that already lost precision", () => {
    expect(() => toPaisaString(2 ** 53 + 1)).toThrow(/safe integer/);
    expect(() => toPaisaString(12.5)).toThrow(/safe integer/);
  });
});

describe("parseNprToPaisa", () => {
  it("parses human NPR input by string math", () => {
    expect(parseNprToPaisa("1250.50")).toBe("125050");
    expect(parseNprToPaisa("1,250.5")).toBe("125050");
    expect(parseNprToPaisa("0.05")).toBe("5");
    expect(parseNprToPaisa("2500")).toBe("250000");
    expect(parseNprToPaisa("-12.05")).toBe("-1205");
  });

  it("rejects more than two decimals or junk", () => {
    expect(() => parseNprToPaisa("1.005")).toThrow(/amount/);
    expect(() => parseNprToPaisa("1e3")).toThrow(/amount/);
    expect(() => parseNprToPaisa("")).toThrow(/amount/);
  });

  it("round-trips with the formatter", () => {
    expect(formatPaisaToNpr(parseNprToPaisa("0.01"))).toBe("NPR 0.01");
    expect(formatPaisaToNpr(parseNprToPaisa("99.99"))).toBe("NPR 99.99");
    expect(formatPaisaToNpr(parseNprToPaisa("1234567.89"))).toBe("NPR 1,234,567.89");
  });
});

describe("formatQty", () => {
  it("renders exact rationals unchanged", () => {
    expect(formatQty("12")).toBe("12");
    expect(formatQty("25/2")).toBe("25/2");
    expect(formatQty("0.5")).toBe("0.5");
  });
});

describe("paisaToSafeNumber", () => {
  it("converts at the JSON boundary only when exact", () => {
    expect(paisaToSafeNumber("125050")).toBe(125050);
    expect(paisaToSafeNumber(0n)).toBe(0);
    expect(() => paisaToSafeNumber("9007199254740993")).toThrow(/JSON number boundary/);
  });
});

describe("parseQtyRational & calcLineTotalPaisa", () => {
  it("parses whole, decimal, fraction, and Devanagari quantities", () => {
    expect(parseQtyRational("12")).toEqual({ num: 12n, den: 1n });
    expect(parseQtyRational("12.5")).toEqual({ num: 125n, den: 10n });
    expect(parseQtyRational("25/2")).toEqual({ num: 25n, den: 2n });
    expect(parseQtyRational("१२.५")).toEqual({ num: 125n, den: 10n });
    expect(parseQtyRational("0")).toBeNull();
    expect(parseQtyRational("1/0")).toBeNull();
    expect(parseQtyRational("abc")).toBeNull();
  });

  it("computes half-up paisa totals matching backend exact math", () => {
    expect(calcLineTotalPaisa("0.5", 125)).toBe(63n);
    expect(calcLineTotalPaisa("25/2", 485000)).toBe(6062500n);
    expect(calcLineTotalPaisa("10", 485000)).toBe(4850000n);
    expect(calcLineTotalPaisa("-1", 100)).toBeNull();
  });
});
