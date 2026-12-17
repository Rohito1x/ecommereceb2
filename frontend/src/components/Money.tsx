import { formatPaisaToNpr, formatQty, toPaisaString } from "@/lib/money";

/** Every money render goes through here: exact paisa math + tabular figures. */
export function Money({
  paisa,
  className = "",
}: {
  paisa: string | number | bigint;
  className?: string;
}) {
  return (
    <span className={`whitespace-nowrap tabular-nums ${className}`}>
      {formatPaisaToNpr(toPaisaString(paisa))}
    </span>
  );
}

/** Exact rational quantities ("25/2") with tabular figures. */
export function Qty({
  qty,
  unit,
  className = "",
}: {
  qty: string;
  unit?: string;
  className?: string;
}) {
  return (
    <span className={`tabular-nums ${className}`}>
      {formatQty(qty)}
      {unit ? ` ${unit}` : ""}
    </span>
  );
}
