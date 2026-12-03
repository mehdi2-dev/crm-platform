import { describe, expect, it } from "vitest";

import { priceQuote, toHundredths } from "@/utils/pricing";

describe("quote pricing preview", () => {
  it("matches the business rules example (321.480,00 TL, %14,13)", () => {
    // is-kurallari §4 / events.md §3.2 örneği
    const totals = priceQuote(
      [
        { unit_price: "150000.00", vat_rate: "20.00", quantity: 2, discount_rate: "10.00" },
        { unit_price: "12000.00", vat_rate: "20.00", quantity: 1, discount_rate: "0.00" },
      ],
      "5.00",
    );
    expect(totals).toMatchObject({
      subtotal: "312000.00", discount_total: "44100.00", net_total: "267900.00",
      vat_total: "53580.00", grand_total: "321480.00", effective_discount_rate: "14.13",
    });
    expect(totals.lines[0]).toMatchObject({ discount: "43500.00", net: "256500.00", total: "307800.00" });
    expect(totals.lines[1]).toMatchObject({ discount: "600.00", net: "11400.00", vat: "2280.00" });
  });

  it("rounds half up at every step and handles empty input", () => {
    const t = priceQuote([{ unit_price: "0.05", vat_rate: "10.00", quantity: 1, discount_rate: "50.00" }], "0");
    expect(t.lines[0]).toMatchObject({ discount: "0.03", net: "0.02", vat: "0.00" });
    expect(priceQuote([], "0").effective_discount_rate).toBe("0.00");
    expect(toHundredths("12,5")).toBe(1250n);
    expect(toHundredths("abc")).toBe(0n);
  });
});
