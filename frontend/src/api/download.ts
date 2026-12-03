import { ApiError } from "./errors";
import type { Http } from "./http";

/** Yetkili dosya indirme: token URL'de taşınmaz, `fetch` + Authorization ile blob alınır (ADR-0015). */
export async function fetchBlob(
  http: Http, method: "GET" | "POST", path: string,
): Promise<{ blob: Blob; filename: string | null; headers: Headers }> {
  const response = (await http.request<Response>(method, path, { raw: true, headers: { Accept: "*/*" } }));
  const disposition = response.headers.get("content-disposition") ?? "";
  const match = /filename\*=UTF-8''([^;]+)|filename="([^"]+)"/.exec(disposition);
  const filename = match ? decodeURIComponent(match[1] ?? match[2] ?? "") : null;
  return { blob: await response.blob(), filename, headers: response.headers };
}

export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export async function downloadFile(http: Http, path: string, fallbackName: string) {
  const { blob, filename } = await fetchBlob(http, "GET", path);
  saveBlob(blob, filename ?? fallbackName);
}

export { ApiError };
