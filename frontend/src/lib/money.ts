/**
 * Money is exact: BigInt/string only, zero JS float arithmetic on money.
 * The backend stores BIGINT paisa; JSON integers below 2^53 are exact in
 * IEEE-754 and are converted to BigInt at this boundary, before any use.
 */
export function formatPaisaToNpr(paisa: string | bigint): string {
  const digits = typeof paisa === "bigint" ? paisa.toString() : String(paisa).trim();
  if (!/^-?\d+$/.test(digits)) {
    throw new Error(`paisa must be an integer string or bigint, got: ${digits}`);
  }
  const negative = digits.startsWith("-");
  const abs = negative ? digits.slice(1) : digits;
  const p = BigInt(abs);
  const rupees = p / 100n;
  const rem = p % 100n;
  const grouped = rupees.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${negative ? "-" : ""}NPR ${grouped}.${rem.toString().padStart(2, "0")}`;
}

/**
 * Boundary conversion only: a JSON integer paisa value arrives as a JS number
 * (< 2^53, exact) and becomes a string for BigInt math. Never arithmetic.
 */
export function toPaisaString(paisa: string | number | bigint): string {
  if (typeof paisa === "bigint") return paisa.toString();
  if (typeof paisa === "number") {
    if (!Number.isSafeInteger(paisa)) {
      throw new Error(`paisa number must be a safe integer, got: ${paisa}`);
    }
    return BigInt(paisa).toString();
  }
  return paisa;
}

/**
 * Human NPR input ("1,250.50") to BIGINT paisa string, by string math only.
 * At most two decimal places; NPR has no sub-paisa.
 */
export function parseNprToPaisa(input: string): string {
  const cleaned = input.trim().replace(/,/g, "");
  const m = /^(-)?(\d+)(?:\.(\d{1,2}))?$/.exec(cleaned);
  if (!m) {
    throw new Error(`amount must look like 1250.50, got: ${input}`);
  }
  const [, sign, rupees, frac = ""] = m;
  const paisa = BigInt(rupees) * 100n + BigInt(frac.padEnd(2, "0"));
  return `${sign ?? ""}${paisa.toString()}`;
}

const DEVANAGARI_DIGITS = "०१२३४५६७८९";

function toAsciiDigits(input: string): string {
  return input.replace(/[०-९]/g, (ch) => String(DEVANAGARI_DIGITS.indexOf(ch)));
}

/**
 * Parse a positive rational quantity ("12", "12.5", "25/2", or Devanagari)
 * into exact BigInt numerator/denominator without float arithmetic.
 * Returns null if invalid or non-positive.
 */
export function parseQtyRational(input: string): { num: bigint; den: bigint } | null {
  const s = toAsciiDigits(input).trim();
  if (/^\d+(?:\.\d+)?$/.test(s)) {
    const [whole, frac = ""] = s.split(".");
    const den = 10n ** BigInt(frac.length);
    const num = BigInt(whole) * den + BigInt(frac || "0");
    return num > 0n ? { num, den } : null;
  }
  if (/^\d+\/\d+$/.test(s)) {
    const [nStr, dStr] = s.split("/");
    const num = BigInt(nStr);
    const den = BigInt(dStr);
    return den > 0n && num > 0n ? { num, den } : null;
  }
  return null;
}

/**
 * Exact rational qty × integer paisa, rounded half-up to whole paisa using
 * pure BigInt arithmetic (matches backend line_total_paisa).
 */
export function calcLineTotalPaisa(
  qty: string,
  unitPricePaisa: string | number | bigint,
): bigint | null {
  const q = parseQtyRational(qty);
  if (!q) return null;
  const price = BigInt(toPaisaString(unitPricePaisa));
  if (price < 0n) return null;
  const scaled = q.num * price;
  return (2n * scaled + q.den) / (2n * q.den);
}

/** Quantities are exact rationals like "2" or "25/2" — rendered as-is. */
export function formatQty(qty: string): string {
  const [num, den] = qty.split("/");
  if (!den) return num;
  return `${num}/${den}`;
}

/**
 * Outbound boundary only: an exact paisa string becomes the JSON integer the
 * API expects. Guarded so an unsafe value is refused instead of rounded.
 */
export function paisaToSafeNumber(paisa: string | bigint): number {
  const n = Number(paisa);
  if (!Number.isSafeInteger(n)) {
    throw new Error(`paisa is too large for the JSON number boundary: ${paisa}`);
  }
  return n;
}

export function formatNprRange(
  minPaisa: number | null | undefined,
  maxPaisa: number | null | undefined,
): string {
  if (minPaisa == null && maxPaisa == null) return "Verify PAN for wholesale slabs";
  const a = minPaisa ?? maxPaisa ?? 0;
  const b = maxPaisa ?? minPaisa ?? 0;
  if (a === b) return formatPaisaToNpr(toPaisaString(a));
  return `${formatPaisaToNpr(toPaisaString(a))} – ${formatPaisaToNpr(toPaisaString(b))}`;
}
