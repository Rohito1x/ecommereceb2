import { describe, expect, it } from "vitest";

import { normalizePhone } from "./phone";

describe("normalizePhone", () => {
  it("leaves ASCII digits untouched", () => {
    expect(normalizePhone("9800000002")).toBe("9800000002");
    expect(normalizePhone("+977-9800000002")).toBe("+977-9800000002");
  });

  it("converts Devanagari digits to ASCII", () => {
    expect(normalizePhone("९८०००००००२")).toBe("9800000002");
    expect(normalizePhone("९८००-०००००२")).toBe("9800-000002");
  });

  it("mixes ASCII and Devanagari digits", () => {
    expect(normalizePhone("98०००००००२")).toBe("9800000002");
  });

  it("returns empty string for empty input", () => {
    expect(normalizePhone("")).toBe("");
  });
});
