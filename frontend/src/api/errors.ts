/** Sunucunun problem+json hatası (rest.md §1.5). `code` istemcinin dayandığı sabit koddur. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: string;
  readonly correlationId: string | null;
  readonly retryAfter: number | null;
  readonly body: Record<string, unknown>;

  constructor(status: number, body: Record<string, unknown>, headers?: Headers) {
    const code = typeof body.code === "string" ? body.code : `http_${status}`;
    const detail = typeof body.detail === "string" ? body.detail : "";
    super(detail || code);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
    this.body = body;
    this.correlationId =
      (typeof body.correlation_id === "string" ? body.correlation_id : null) ??
      headers?.get("x-correlation-id") ??
      null;
    const retry = headers?.get("retry-after");
    this.retryAfter = retry ? Number(retry) : null;
  }
}

/** Ağ hatası veya gateway'e ulaşılamaması. */
export class NetworkError extends Error {
  constructor() {
    super("Sunucuya ulaşılamadı. Bağlantınızı kontrol edip tekrar deneyin.");
    this.name = "NetworkError";
  }
}

const MESSAGES: Record<string, string> = {
  invalid_credentials: "E-posta veya parola hatalı.",
  too_many_attempts: "Çok fazla başarısız deneme. Lütfen biraz sonra tekrar deneyin.",
  token_expired: "Oturumunuzun süresi doldu, lütfen tekrar giriş yapın.",
  invalid_refresh_token: "Oturumunuz sona erdi, lütfen tekrar giriş yapın.",
  permission_denied: "Bu işlem için yetkiniz yok.",
  resource_not_found: "Kayıt bulunamadı.",
  service_unavailable: "Servis şu an yanıt veremiyor, birazdan tekrar deneyin.",
  // Teklif ve satış (409/422): kullanıcının ne yapması gerektiğini söyleyen metinler.
  quote_not_approved: "Satış yapmak için teklifin onaylanmış olması gerekir.",
  quote_expired: "Teklifin geçerlilik tarihi geçmiş. Yeni bir revizyon oluşturun.",
  quote_already_converted: "Bu teklif zaten satışa dönüştürülmüş.",
  quote_version_mismatch: "Teklif siz bakarken değişti. Sayfayı yenileyip güncel versiyonu kontrol edin.",
  sale_in_progress: "Bu teklif için şu anda başka bir satış işlemi sürüyor. Birkaç saniye sonra tekrar deneyin.",
  self_approval_forbidden: "Kendi teklifinizi onaylayamazsınız.",
  cancel_window_expired: "30 günlük iptal süresi geçti. İptal için satış müdürüne başvurun.",
  invalid_state_transition: "Bu işlem kaydın şu anki durumunda yapılamaz. Sayfayı yenileyin.",
  product_inactive: "Pasif bir ürün yeni teklife eklenemez.",
  pdf_preview_unavailable: "Önizleme şu an üretilemiyor; birazdan tekrar deneyin. Teklif işlemleri etkilenmez.",
  document_not_found: "PDF henüz hazırlanıyor. Birkaç saniye sonra tekrar deneyin.",
  report_not_found: "Rapor hazır değil veya süresi dolmuş.",
};

/** Kullanıcıya gösterilecek Türkçe mesaj: bilinen kodlar sabit metin, diğerleri sunucunun `detail`'i. */
export function userMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "too_many_attempts" && error.retryAfter) {
      const minutes = Math.ceil(error.retryAfter / 60);
      return `Çok fazla başarısız deneme. ${minutes} dakika sonra tekrar deneyin.`;
    }
    return MESSAGES[error.code] ?? (error.detail || "Beklenmeyen bir hata oluştu.");
  }
  if (error instanceof NetworkError) return error.message;
  return "Beklenmeyen bir hata oluştu.";
}
