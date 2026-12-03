/**
 * Teklif toplamlarının istemci tarafı önizlemesi (backend `quotes.domain.price` ile aynı kural):
 * her adımda 2 haneye yarım yukarı yuvarlama, genel indirim her kaleme çarpımsal uygulanır.
 * Kayan nokta hatası olmasın diye kuruş ve baz puan cinsinden BigInt ile hesaplanır.
 * Kesin tutar her zaman sunucunun döndürdüğüdür; bu yalnızca editördeki canlı gösterimdir.
 */
export interface PriceLine {
  unit_price: string; // "150000.00"
  vat_rate: string; // "20.00"
  quantity: number;
  discount_rate: string; // "10.00"
}

export interface PricedLine {
  subtotal: string;
  discount: string;
  net: string;
  vat: string;
  total: string;
}

export interface PriceTotals {
  lines: PricedLine[];
  subtotal: string;
  discount_total: string;
  net_total: string;
  vat_total: string;
  grand_total: string;
  effective_discount_rate: string;
}

/** "150000.5" → 15000050n (1/100 birim). Geçersiz değer 0. */
export function toHundredths(value: string | number): bigint {
  const text = String(value ?? "").trim().replace(",", ".");
  const match = /^(\d+)(?:\.(\d{0,2}))?$/.exec(text);
  if (!match) return 0n;
  return BigInt(match[1]!) * 100n + BigInt((match[2] ?? "").padEnd(2, "0") || "0");
}

function fromHundredths(value: bigint): string {
  const sign = value < 0n ? "-" : "";
  const abs = value < 0n ? -value : value;
  return `${sign}${abs / 100n}.${String(abs % 100n).padStart(2, "0")}`;
}

/** numerator / denominator, yarım yukarı (pozitif sayılar). */
function divRound(numerator: bigint, denominator: bigint): bigint {
  return (numerator * 2n + denominator) / (denominator * 2n);
}

const HUNDRED_PERCENT = 10_000n; // baz puan

export function priceQuote(lines: PriceLine[], headerDiscountRate: string): PriceTotals {
  const header = HUNDRED_PERCENT - toHundredths(headerDiscountRate);
  let subtotal = 0n, discount = 0n, net = 0n, vat = 0n, total = 0n;
  const priced = lines.map((line) => {
    const lineSubtotal = toHundredths(line.unit_price) * BigInt(Math.max(0, Math.trunc(line.quantity || 0)));
    const keep = (HUNDRED_PERCENT - toHundredths(line.discount_rate)) * header; // 1e8 ölçekli
    const lineDiscount = divRound(lineSubtotal * (HUNDRED_PERCENT * HUNDRED_PERCENT - keep), HUNDRED_PERCENT * HUNDRED_PERCENT);
    const lineNet = lineSubtotal - lineDiscount;
    const lineVat = divRound(lineNet * toHundredths(line.vat_rate), HUNDRED_PERCENT);
    const lineTotal = lineNet + lineVat;
    subtotal += lineSubtotal; discount += lineDiscount; net += lineNet; vat += lineVat; total += lineTotal;
    return {
      subtotal: fromHundredths(lineSubtotal), discount: fromHundredths(lineDiscount),
      net: fromHundredths(lineNet), vat: fromHundredths(lineVat), total: fromHundredths(lineTotal),
    };
  });
  const effective = subtotal > 0n ? divRound(discount * HUNDRED_PERCENT, subtotal) : 0n;
  return {
    lines: priced,
    subtotal: fromHundredths(subtotal), discount_total: fromHundredths(discount),
    net_total: fromHundredths(net), vat_total: fromHundredths(vat), grand_total: fromHundredths(total),
    effective_discount_rate: fromHundredths(effective),
  };
}
