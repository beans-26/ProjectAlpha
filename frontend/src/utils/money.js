// Philippine peso, en-PH. Whole amounts drop the centavos (₱45), others keep them (₱12.50).
const wholeFormat = new Intl.NumberFormat("en-PH", {
  style: "currency",
  currency: "PHP",
  minimumFractionDigits: 0,
  maximumFractionDigits: 0,
});

const centsFormat = new Intl.NumberFormat("en-PH", {
  style: "currency",
  currency: "PHP",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function formatPeso(value) {
  const amount = Number(value || 0);
  if (!Number.isFinite(amount)) return centsFormat.format(0);
  const rounded = Math.round(amount * 100) / 100;
  return Number.isInteger(rounded) ? wholeFormat.format(rounded) : centsFormat.format(rounded);
}

/** "TXN-20261130-6B1F2" -> "6B1F2", the code cashiers call out. */
export function orderCode(reference) {
  const parts = String(reference || "").split("-");
  return parts[parts.length - 1] || String(reference || "");
}
