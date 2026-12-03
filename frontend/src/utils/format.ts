const money = new Intl.NumberFormat("tr-TR", { style: "currency", currency: "TRY" });
const number = new Intl.NumberFormat("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const date = new Intl.DateTimeFormat("tr-TR", { dateStyle: "medium", timeZone: "Europe/Istanbul" });
const dateTime = new Intl.DateTimeFormat("tr-TR", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Europe/Istanbul",
});

/** Para API'de string gelir ("150000.00"); kayan nokta hatası olmadan gösterilir. */
export function formatMoney(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "–";
  return money.format(Number(value));
}

export function formatRate(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "–";
  return `%${number.format(Number(value))}`;
}

export function formatDate(value: string | null | undefined): string {
  return value ? date.format(new Date(value)) : "–";
}

export function formatDateTime(value: string | null | undefined): string {
  return value ? dateTime.format(new Date(value)) : "–";
}

/** `datetime-local` girdisi için yerel saat (İstanbul) değeri. */
export function toLocalInput(value: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}T${pad(value.getHours())}:${pad(value.getMinutes())}`;
}

/** Boş metinleri null'a çevirir; PATCH/POST gövdeleri için. */
export function emptyToNull<T extends Record<string, unknown>>(data: T): T {
  const result: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(data)) {
    result[key] = typeof value === "string" && value.trim() === "" ? null : value;
  }
  return result as T;
}
