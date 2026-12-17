/** Normalize Devanagari digits (०–९) to ASCII (0–9) before the API boundary.
 * AGENTS.md §3.5: normalize Devanagari digits at ingress. The backend also
 * normalizes, but sending ASCII digits keeps the request clean and matches
 * the login hint ("Devanagari digits are accepted"). */
const DEVANAGARI = "०१२३४५६७८९";

export function normalizePhone(input: string): string {
  return input.replace(/[०-९]/g, (ch) => String(DEVANAGARI.indexOf(ch)));
}
