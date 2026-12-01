# Event (Mesaj) Sözleşmeleri

> Kararlar: [ADR-0011 Outbox](../adr/0011-transactional-outbox.md), [ADR-0012 Topoloji/Retry/DLQ](../adr/0012-rabbitmq-topolojisi-retry-dlq.md), [ADR-0013 Idempotent consumer](../adr/0013-idempotent-consumer.md), [ADR-0026 PDF önizleme RPC](../adr/0026-teklif-pdf-onizleme-rpc.md). Payload modelleri kodda `libs/crm_contracts` paketinde Pydantic ile tanımlanır, JSON Schema oradan üretilir; bu doküman insan okunur karşılığıdır.

## 1. Ortak mesaj zarfı

Mesaj gövdesi (UTF-8 JSON):

```json
{
  "message_id": "5b0f6c1e-2d7a-4c1b-9a4e-7f3d2c8e9a10",
  "event_type": "LeadAssigned",
  "event_version": 1,
  "occurred_at": "2026-12-01T07:15:42.120Z",
  "correlation_id": "3f6c2a9e-8d0b-4a57-9c39-5d1e2b7a0c11",
  "producer": "crm",
  "payload": { }
}
```

| Alan | Tip | Açıklama |
|---|---|---|
| `message_id` | UUID | Mesajın tekil kimliği = `outbox.id`. Tekrar yayında değişmez; idempotency anahtarı. |
| `event_type` | string | PascalCase event adı. |
| `event_version` | int | Payload şema sürümü (şu an hepsi `1`). |
| `occurred_at` | ISO 8601 UTC | İş olayının gerçekleştiği an (transaction zamanı). |
| `correlation_id` | string | Olayı tetikleyen HTTP isteğinin ID'si; scheduler kaynaklıysa job çalıştırma başına üretilir. |
| `producer` | string | `crm` veya `reporting`. |
| `payload` | object | Event'e özgü snapshot (aşağıda). |

AMQP özellikleri: `message_id`, `type` = event_type, `app_id` = producer, `timestamp`, `content_type=application/json`, `delivery_mode=2` (persistent), `headers.event_version`, `headers.x-correlation-id`.

**Correlation ID kuralı:** izleme ID'si zarftaki `correlation_id` alanında ve `headers.x-correlation-id` header'ında taşınır. AMQP `correlation_id` **özelliği** event'lerde kullanılmaz; RPC istek/yanıt eşleştirmesine ayrılmıştır (§8, [ADR-0019](../adr/0019-gozlemlenebilirlik.md)).

Payload kuralları:
- Para ve oranlar string (`"12500.00"`), zaman ISO 8601 UTC, tarih `YYYY-MM-DD`.
- Payload tüketicinin ihtiyaç duyduğu **snapshot'ı** taşır (ad, e-posta, kalemler, `owner_id`/`team_id`); tüketici CRM'e geri sormaz.
- Tüketiciler bilinmeyen alanları yok sayar (ileri uyumluluk).

Ortak alt nesneler:

| Ad | Alanlar |
|---|---|
| `UserRef` | `user_id`, `full_name`, `email`, `team_id` (null olabilir) |
| `OwnerRef` | `UserRef` + `team_name` |
| `ActorRef` | `user_id`, `full_name` (sistem işlemlerinde `null`) |
| `CustomerSnapshot` | `customer_id`, `type`, `display_name`, `tax_office`, `tax_number`, `email`, `phone`, `address`, `city` |
| `LineSnapshot` | `line_no`, `product_id`, `sku`, `product_name`, `product_type`, `category_id`, `category_name`, `quantity`, `unit_price`, `vat_rate`, `discount_rate`, `line_subtotal`, `line_discount`, `line_net`, `line_vat`, `line_total` |
| `Totals` | `subtotal`, `discount_total`, `net_total`, `vat_total`, `grand_total`, `effective_discount_rate`, `header_discount_rate` |

## 2. Event kataloğu

| Event | Routing key | Producer | Tetikleyen | Tüketiciler (kuyruk) | Belge |
|---|---|---|---|---|---|
| `LeadAssigned` | `lead.assigned` | crm (leads) | Sahipli lead oluşturma, lead atama/yeniden atama | `crm.lead-assigned`, `notification.lead-assigned` | EV-01 |
| `QuoteCreated` | `quote.created` | crm (quotes) | Teklif oluşturma (v1) | `pdf.quote-created`, `reporting.quote-created` | EV-02 |
| `QuoteRevised` | `quote.revised` | crm (quotes) | Revizyon (yeni versiyon) | `pdf.quote-revised`, `reporting.quote-revised` | EV-03 |
| `QuoteApprovalRequested` | `quote.approval_requested` | crm (quotes) | Submit, indirim > eşik | `notification.quote-approval-requested` | EV-04 |
| `QuoteDecided` | `quote.decided.approved` / `quote.decided.rejected` | crm (quotes) | Onay, ret veya eşik altı otomatik onay | `notification.quote-decided`, `pdf.quote-approved` | **Belgeye ek** (EK-17) |
| `SaleCompleted` | `sale.completed` | crm (sales) | Satış oluşturma | `notification.sale-completed`, `reporting.sale-completed`, `pdf.sale-completed` | EV-05 |
| `SaleCancelled` | `sale.cancelled` | crm (sales) | Satış iptali | `reporting.sale-cancelled`, `notification.sale-cancelled` | **Belgeye ek** (EK-01) |
| `ReportRequested` | `report.requested` | crm (reporting_requests) | Rapor talebi | `reporting.report-requested` | EV-06 |
| `ReportCompleted` | `report.completed` | reporting | Excel üretildi | `crm.report-completed`, `notification.report-completed` | **Belgeye ek** (EK-02) |
| `ReportFailed` | `report.failed` | reporting | Rapor üretilemedi | `crm.report-failed`, `notification.report-failed` | **Belgeye ek** (EK-02) |
| `TaskOverdue` | `task.overdue` | crm (tasks, scheduler) | Görev son tarihi geçti (görev başına bir kez) | `notification.task-overdue` | EV-07 |

## 3. Payload şemaları

### 3.1 `LeadAssigned` v1

| Alan | Tip | Not |
|---|---|---|
| `lead_id` | UUID | |
| `lead` | object | `contact_name`, `company_name`, `email`, `phone`, `status` |
| `assigned_to` | `UserRef` | Yeni sahip (görev ve bildirim alıcısı) |
| `previous_owner_id` | UUID \| null | Yeniden atamada eski sahip |
| `assigned_by` | `ActorRef` | |
| `assignment_reason` | `created` \| `reassigned` | |
| `assigned_at` | datetime | İlk arama görevinin son tarihi buna göre hesaplanır |
| `team_id` | UUID \| null | Yetki snapshot'ı |

```json
{
  "lead_id": "8d2f...",
  "lead": {"contact_name": "Mehmet Kaya", "company_name": "Kaya Unlu Mamuller", "email": "mehmet@kayaunlu.com.tr", "phone": "+905321112233", "status": "new"},
  "assigned_to": {"user_id": "a7b2...", "full_name": "Ayşe Yılmaz", "email": "ayse@firma.com", "team_id": "t1..."},
  "previous_owner_id": null,
  "assigned_by": {"user_id": "m1...", "full_name": "Can Demir"},
  "assignment_reason": "created",
  "assigned_at": "2026-12-01T07:15:42.120Z",
  "team_id": "t1..."
}
```

### 3.2 `QuoteCreated` v1 ve `QuoteRevised` v1

İki event aynı şemayı kullanır; `QuoteRevised` ayrıca `previous_version_no` taşır.

| Alan | Tip | Not |
|---|---|---|
| `quote_id`, `quote_number` | UUID, string | |
| `version_no` | int | PDF idempotency anahtarının parçası |
| `previous_version_no` | int | Yalnızca `QuoteRevised` |
| `status` | string | Her zaman `draft` |
| `valid_until` | date | |
| `currency` | `TRY` | |
| `customer` | `CustomerSnapshot` | PDF başlığı |
| `owner` | `OwnerRef` | Yetki (`user_id`, `team_id`) ve raporlama |
| `lines` | `LineSnapshot[]` | |
| `totals` | `Totals` | |
| `notes` | string \| null | |
| `created_by` | `ActorRef` | |
| `version_created_at` | datetime | |
| `quote_created_at` | datetime | Dönüşüm metriği; sıra bağımsız upsert için iki event'te de var |

```json
{
  "quote_id": "1c9e...",
  "quote_number": "TKF-2026-000123",
  "version_no": 2,
  "previous_version_no": 1,
  "status": "draft",
  "valid_until": "2026-12-31",
  "currency": "TRY",
  "customer": {"customer_id": "6a1d...", "type": "corporate", "display_name": "Lezzet Pastaneleri A.Ş.", "tax_office": "Kadıköy", "tax_number": "1234567890", "email": "satinalma@lezzet.com.tr", "phone": "+902161112233", "address": "Moda Cad. 10", "city": "İstanbul"},
  "owner": {"user_id": "a7b2...", "full_name": "Ayşe Yılmaz", "email": "ayse@firma.com", "team_id": "t1...", "team_name": "Kurumsal Projeler"},
  "lines": [
    {"line_no": 1, "product_id": "f2c1...", "sku": "FRN-KNV-10", "product_name": "Konveksiyonel fırın 10 tepsi", "product_type": "physical", "category_id": "c1...", "category_name": "Fırınlar", "quantity": 2, "unit_price": "150000.00", "vat_rate": "20.00", "discount_rate": "10.00", "line_subtotal": "300000.00", "line_discount": "43500.00", "line_net": "256500.00", "line_vat": "51300.00", "line_total": "307800.00"},
    {"line_no": 2, "product_id": "9ab4...", "sku": "HZM-KURULUM", "product_name": "Kurulum hizmeti", "product_type": "service", "category_id": "c9...", "category_name": "Hizmetler", "quantity": 1, "unit_price": "12000.00", "vat_rate": "20.00", "discount_rate": "0.00", "line_subtotal": "12000.00", "line_discount": "600.00", "line_net": "11400.00", "line_vat": "2280.00", "line_total": "13680.00"}
  ],
  "totals": {"subtotal": "312000.00", "discount_total": "44100.00", "net_total": "267900.00", "vat_total": "53580.00", "grand_total": "321480.00", "effective_discount_rate": "14.13", "header_discount_rate": "5.00"},
  "notes": "Teslimat 3 hafta.",
  "created_by": {"user_id": "a7b2...", "full_name": "Ayşe Yılmaz"},
  "version_created_at": "2026-12-02T10:00:00Z",
  "quote_created_at": "2026-12-01T09:00:00Z"
}
```

### 3.3 `QuoteApprovalRequested` v1

| Alan | Tip | Not |
|---|---|---|
| `quote_id`, `quote_number`, `version_no` | | |
| `customer` | object | `customer_id`, `display_name` |
| `owner` | `OwnerRef` | |
| `approvers` | `UserRef[]` | Bildirim alıcıları: sahibin ekip yöneticisi (sahip yöneticiyse yalnızca admin'ler) + aktif admin'ler |
| `effective_discount_rate`, `discount_threshold` | string | |
| `grand_total` | string | |
| `valid_until` | date | |
| `requested_by` | `ActorRef` | |
| `requested_at` | datetime | |

```json
{
  "quote_id": "1c9e...", "quote_number": "TKF-2026-000124", "version_no": 1,
  "customer": {"customer_id": "6a1d...", "display_name": "Grand Otel Kapadokya"},
  "owner": {"user_id": "a7b2...", "full_name": "Ayşe Yılmaz", "email": "ayse@firma.com", "team_id": "t1...", "team_name": "Kurumsal Projeler"},
  "approvers": [{"user_id": "m1...", "full_name": "Can Demir", "email": "can@firma.com", "team_id": "t1..."}],
  "effective_discount_rate": "18.50", "discount_threshold": "15.00",
  "grand_total": "845000.00", "valid_until": "2026-12-20",
  "requested_by": {"user_id": "a7b2...", "full_name": "Ayşe Yılmaz"},
  "requested_at": "2026-12-02T11:20:00Z"
}
```

### 3.4 `SaleCompleted` v1

| Alan | Tip | Not |
|---|---|---|
| `sale_id`, `sale_number` | | |
| `quote_id`, `quote_number`, `quote_version_no` | | |
| `quote_created_at` | datetime | Dönüşüm metriği (sıra bağımsız upsert) |
| `sold_at` | datetime | |
| `currency` | `TRY` | |
| `customer` | `CustomerSnapshot` | Satış belgesi PDF'i |
| `owner` | `OwnerRef` | Yetki, rapor |
| `team_manager` | `UserRef` \| null | Bildirim alıcısı |
| `created_by` | `ActorRef` | Bildirimde aktör hariç tutulur |
| `lines` | `LineSnapshot[]` | |
| `totals` | `Totals` | |

```json
{
  "sale_id": "s45...", "sale_number": "STS-2026-000045",
  "quote_id": "1c9e...", "quote_number": "TKF-2026-000123", "quote_version_no": 2,
  "quote_created_at": "2026-12-01T09:00:00Z",
  "sold_at": "2026-12-05T13:40:00Z", "currency": "TRY",
  "customer": {"customer_id": "6a1d...", "type": "corporate", "display_name": "Lezzet Pastaneleri A.Ş.", "tax_office": "Kadıköy", "tax_number": "1234567890", "email": "satinalma@lezzet.com.tr", "phone": "+902161112233", "address": "Moda Cad. 10", "city": "İstanbul"},
  "owner": {"user_id": "a7b2...", "full_name": "Ayşe Yılmaz", "email": "ayse@firma.com", "team_id": "t1...", "team_name": "Kurumsal Projeler"},
  "team_manager": {"user_id": "m1...", "full_name": "Can Demir", "email": "can@firma.com", "team_id": "t1..."},
  "created_by": {"user_id": "a7b2...", "full_name": "Ayşe Yılmaz"},
  "lines": ["... LineSnapshot (3.2 ile aynı)"],
  "totals": {"subtotal": "312000.00", "discount_total": "44100.00", "net_total": "267900.00", "vat_total": "53580.00", "grand_total": "321480.00", "effective_discount_rate": "14.13", "header_discount_rate": "5.00"}
}
```

### 3.5 `SaleCancelled` v1 (belgeye ek)

Reporting, `SaleCompleted`'tan önce gelse bile satır açabilsin diye satış başlığının tamamını taşır.

| Alan | Tip | Not |
|---|---|---|
| `sale_id`, `sale_number`, `quote_id`, `quote_number` | | |
| `sold_at`, `cancelled_at` | datetime | |
| `reason` | string | |
| `customer` | object | `customer_id`, `display_name` |
| `owner` | `OwnerRef` | |
| `team_manager` | `UserRef` \| null | |
| `cancelled_by` | `ActorRef` | |
| `totals` | `Totals` | |
| `returned_stock` | array | `{product_id, sku, quantity}` (yalnızca fiziksel ürünler) |

```json
{
  "sale_id": "s45...", "sale_number": "STS-2026-000045", "quote_id": "1c9e...", "quote_number": "TKF-2026-000123",
  "sold_at": "2026-12-05T13:40:00Z", "cancelled_at": "2026-12-09T08:00:00Z",
  "reason": "Müşteri projeyi erteledi.",
  "customer": {"customer_id": "6a1d...", "display_name": "Lezzet Pastaneleri A.Ş."},
  "owner": {"user_id": "a7b2...", "full_name": "Ayşe Yılmaz", "email": "ayse@firma.com", "team_id": "t1...", "team_name": "Kurumsal Projeler"},
  "team_manager": {"user_id": "m1...", "full_name": "Can Demir", "email": "can@firma.com", "team_id": "t1..."},
  "cancelled_by": {"user_id": "m1...", "full_name": "Can Demir"},
  "totals": {"subtotal": "312000.00", "discount_total": "44100.00", "net_total": "267900.00", "vat_total": "53580.00", "grand_total": "321480.00", "effective_discount_rate": "14.13", "header_discount_rate": "5.00"},
  "returned_stock": [{"product_id": "f2c1...", "sku": "FRN-KNV-10", "quantity": 2}]
}
```

### 3.6 `ReportRequested` v1

| Alan | Tip | Not |
|---|---|---|
| `request_id` | UUID | = `report_requests.id`; Reporting'de `report_jobs.request_id UNIQUE` |
| `report_type` | `sales` \| `rep_performance` | |
| `filters` | object | Doğrulanmış kullanıcı filtreleri ([rest.md §2.10](rest.md#210-raporlar-reporting_requests)) |
| `scope` | object | `{"type": "owner", "owner_id": ...}` \| `{"type": "team", "team_id": ...}` \| `{"type": "all"}` — Reporting sorguya **ayrıca** uygular |
| `requested_by` | `UserRef` + `role` | Dosya yetkisi ve bildirim |
| `requested_at` | datetime | |

```json
{
  "request_id": "r77...",
  "report_type": "sales",
  "filters": {"date_from": "2026-11-01", "date_to": "2026-11-30", "category_id": "c1...", "status": "completed"},
  "scope": {"type": "team", "team_id": "t1..."},
  "requested_by": {"user_id": "m1...", "full_name": "Can Demir", "email": "can@firma.com", "team_id": "t1...", "role": "manager"},
  "requested_at": "2026-12-01T08:00:00Z"
}
```

### 3.7 `ReportCompleted` v1 ve `ReportFailed` v1 (belgeye ek, producer: reporting)

| Alan | `ReportCompleted` | `ReportFailed` |
|---|---|---|
| `request_id`, `report_type` | ✓ | ✓ |
| `requested_by` (`UserRef`) | ✓ | ✓ |
| `completed_at` / `failed_at` | `completed_at` | `failed_at` |
| `row_count`, `file_name`, `file_size`, `download_path` | ✓ | – |
| `error_code`, `error_message` | – | ✓ (`error_message` kullanıcıya gösterilebilir, iç ayrıntı içermez) |

```json
{
  "request_id": "r77...", "report_type": "sales",
  "requested_by": {"user_id": "m1...", "full_name": "Can Demir", "email": "can@firma.com", "team_id": "t1..."},
  "completed_at": "2026-12-01T08:00:09Z",
  "row_count": 412, "file_name": "satis-raporu-2026-11.xlsx", "file_size": 58211,
  "download_path": "/files/reports/r77..."
}
```

```json
{
  "request_id": "r78...", "report_type": "rep_performance",
  "requested_by": {"user_id": "m1...", "full_name": "Can Demir", "email": "can@firma.com", "team_id": "t1..."},
  "failed_at": "2026-12-01T08:05:00Z",
  "error_code": "generation_failed", "error_message": "Rapor üretilemedi, lütfen tekrar deneyin."
}
```

### 3.8 `TaskOverdue` v1

| Alan | Tip | Not |
|---|---|---|
| `task_id`, `title`, `type`, `priority` | | |
| `due_at` | datetime | |
| `assignee` | `UserRef` | Bildirim alıcısı |
| `related` | object \| null | `{entity_type: lead\|customer, entity_id, display_name}` |
| `detected_at` | datetime | = `overdue_notified_at` |

```json
{
  "task_id": "k12...", "title": "İlk arama: Kaya Unlu Mamuller", "type": "call", "priority": "high",
  "due_at": "2026-12-02T15:00:00Z",
  "assignee": {"user_id": "a7b2...", "full_name": "Ayşe Yılmaz", "email": "ayse@firma.com", "team_id": "t1..."},
  "related": {"entity_type": "lead", "entity_id": "8d2f...", "display_name": "Kaya Unlu Mamuller"},
  "detected_at": "2026-12-02T15:05:00Z"
}
```

### 3.9 `QuoteDecided` v1 (belgeye ek)

Onay sonucunu bildirir ve resmi PDF'i tetikler ([ADR-0027](../adr/0027-teklif-karar-eventi.md)). Routing key karara göre `quote.decided.approved` veya `quote.decided.rejected`; böylece PDF yalnızca onaylananları dinler.

| Alan | Tip | Not |
|---|---|---|
| `quote_id`, `quote_number`, `version_no` | | |
| `decision` | `approved` \| `rejected` | |
| `auto_approved` | bool | Submit'te eşik altı otomatik onay; bildirim gönderilmez |
| `reason` | string \| null | Yalnızca `rejected` (zorunlu) |
| `owner` | `OwnerRef` | Bildirim alıcısı, PDF yetki snapshot'ı |
| `decided_by` | `ActorRef` | Otomatik onayda submit eden kişi |
| `decided_at` | datetime | |
| `valid_until`, `currency`, `customer`, `lines`, `totals`, `notes` | | Yalnızca `approved`: `QuoteCreated` ile aynı içerik; PDF Service CRM'e sormadan resmi belgeyi üretir |

```json
{
  "quote_id": "1c9e...", "quote_number": "TKF-2026-000124", "version_no": 1,
  "decision": "rejected", "auto_approved": false,
  "reason": "İndirim %18,5; en fazla %15 verilebilir.",
  "owner": {"user_id": "a7b2...", "full_name": "Ayşe Yılmaz", "email": "ayse@firma.com", "team_id": "t1...", "team_name": "Kurumsal Projeler"},
  "decided_by": {"user_id": "m1...", "full_name": "Can Demir"},
  "decided_at": "2026-12-02T14:05:00Z"
}
```

## 4. RabbitMQ topolojisi

**Exchange'ler** (hepsi durable):

| Exchange | Tip | Amaç |
|---|---|---|
| `crm.events` | topic | Tüm domain event'leri (CRM ve Reporting yayınlar) |
| `crm.retry` | direct | Reddedilen mesajları `<queue>.retry` kuyruğuna yönlendirir (routing key = kuyruk adı) |
| `crm.dlq` | direct | Deneme sınırını aşan/kalıcı hatalı mesajlar (routing key = kuyruk adı) |
| `pdf.rpc` | direct | Senkron RPC istekleri (PDF önizleme); kuyruk ve ayrıntı §8 |

**Kuyruk üçlüsü** (her consumer kuyruğu için):

| Kuyruk | Argümanlar | Bağlantı |
|---|---|---|
| `<queue>` | `x-queue-type=quorum`, `x-dead-letter-exchange=crm.retry`, `x-dead-letter-routing-key=<queue>`, `x-delivery-limit=5` | `crm.events` ← routing key |
| `<queue>.retry` | `x-queue-type=quorum`, `x-message-ttl=10000`, `x-dead-letter-exchange=""` (varsayılan), `x-dead-letter-routing-key=<queue>` | `crm.retry` ← `<queue>` |
| `<queue>.dlq` | `x-queue-type=quorum`, `x-delivery-limit=-1` (TTL yok; RabbitMQ 4'ün varsayılan 20 teslim sınırı listeleme sırasında mesaj düşürmesin diye kapalı) | `crm.dlq` ← `<queue>` |

**Kuyruk tablosu:**

| Kuyruk | Consumer process | Binding (routing key) | İş | Doğal idempotency anahtarı |
|---|---|---|---|---|
| `crm.lead-assigned` | crm-consumer | `lead.assigned` | İlk arama görevi | `tasks.source_message_id UNIQUE` |
| `crm.report-completed` | crm-consumer | `report.completed` | `report_requests` → completed | `UPDATE ... WHERE status='queued'` |
| `crm.report-failed` | crm-consumer | `report.failed` | `report_requests` → failed | `UPDATE ... WHERE status='queued'` |
| `notification.lead-assigned` | notification-worker | `lead.assigned` | Bildirim + e-posta | `notifications (source_message_id, recipient_user_id)` |
| `notification.quote-approval-requested` | notification-worker | `quote.approval_requested` | Onaylayıcılara bildirim + e-posta | aynı |
| `notification.quote-decided` | notification-worker | `quote.decided.*` | Teklif sahibine onay/ret bildirimi + e-posta (`auto_approved=true` ise atlanır) | aynı |
| `notification.sale-completed` | notification-worker | `sale.completed` | Sahip + yönetici bildirimi | aynı |
| `notification.sale-cancelled` | notification-worker | `sale.cancelled` | Sahip + yönetici bildirimi | aynı |
| `notification.report-completed` | notification-worker | `report.completed` | Talep edene bildirim + e-posta | aynı |
| `notification.report-failed` | notification-worker | `report.failed` | Talep edene bildirim | aynı |
| `notification.task-overdue` | notification-worker | `task.overdue` | Atanan kişiye bildirim + e-posta | aynı |
| `pdf.quote-created` | pdf-worker | `quote.created` | Taslak teklif PDF'i (filigranlı) | `documents (document_type, entity_id, version_no, variant)` |
| `pdf.quote-revised` | pdf-worker | `quote.revised` | Yeni versiyonun taslak PDF'i | aynı |
| `pdf.quote-approved` | pdf-worker | `quote.decided.approved` | Resmi teklif PDF'i (filigransız, `variant=final`) | aynı |
| `pdf.sale-completed` | pdf-worker | `sale.completed` | Satış belgesi | aynı (`version_no=1`, `variant=final`) |
| `reporting.quote-created` | reporting-consumer | `quote.created` | `quote_facts` upsert | `quote_facts.quote_id` PK + monoton upsert |
| `reporting.quote-revised` | reporting-consumer | `quote.revised` | `quote_facts` upsert | aynı |
| `reporting.sale-completed` | reporting-consumer | `sale.completed` | `sales_facts`, `sale_line_facts`, `quote_facts.converted_at` | `sales_facts.sale_id` PK |
| `reporting.sale-cancelled` | reporting-consumer | `sale.cancelled` | `sales_facts.status=cancelled`, `quote_facts.sale_cancelled_at` | aynı |
| `reporting.report-requested` | reporting-consumer | `report.requested` | `report_jobs` (queued) | `report_jobs.request_id UNIQUE` |

Topoloji tek bir tanımdan (`crm_messaging.topology`) idempotent olarak declare edilir. **`crm-outbox-relay` ve Reporting relay'i başlangıçta tüm topolojiyi declare eder**; böylece bir tüketici servisi hiç çalışmamış olsa bile kuyruğu vardır ve mesajlar birikir (AC-06). Consumer'lar da kendi kuyruklarını başlangıçta declare eder.

**Bildirim kanal matrisi** (notification-worker):

| Event | Alıcılar | Sistem içi | E-posta |
|---|---|:-:|:-:|
| `LeadAssigned` | `assigned_to` | ✓ | ✓ |
| `QuoteApprovalRequested` | `approvers` | ✓ | ✓ |
| `QuoteDecided` | `owner` (aktör hariç; otomatik onayda gönderilmez) | ✓ | ✓ |
| `SaleCompleted` | `owner`, `team_manager` (aktör hariç) | ✓ | – |
| `SaleCancelled` | `owner`, `team_manager` (aktör hariç) | ✓ | – |
| `ReportCompleted` | `requested_by` | ✓ | ✓ |
| `ReportFailed` | `requested_by` | ✓ | – |
| `TaskOverdue` | `assignee` | ✓ | ✓ |

## 5. Hata davranışları

### 5.1 Producer (outbox relay)

| Durum | Davranış |
|---|---|
| RabbitMQ kapalı / bağlantı koptu | Outbox satırı `published_at IS NULL` kalır; `attempts+1`, `next_attempt_at` üstel backoff (1 sn → en fazla 60 sn); relay yeniden bağlanır. CRM API etkilenmez (AC-04). |
| Publisher confirm `nack` | Aynı (yeniden denenir). |
| `mandatory` ile dönen mesaj (`basic.return`, kuyruk yok) | Yayın başarısız sayılır, `last_error` yazılır, ERROR log; topoloji yeniden declare edilip tekrar denenir. |
| Confirm geldi ama `published_at` commit'lenemedi (relay çöktü) | Satır tekrar yayınlanır → **at-least-once**; tüketici idempotency'si mükerreri yutar. |
| Çoklu relay instance'ı | `FOR UPDATE SKIP LOCKED` aynı satırın eşzamanlı iki relay tarafından alınmasını engeller. |
| Uzun süre yayınlanamayan kayıt | Her döngüde bekleyen sayısı ve en eski kaydın yaşı loglanır; 5 dk'yı aşınca WARN (Graylog alarmı). |

### 5.2 Consumer

Ack, iş transaction'ı commit edildikten **sonra** gönderilir. Prefetch: PDF ve Reporting 1, diğerleri 10.

| Hata sınıfı | Örnek | Davranış |
|---|---|---|
| Tekrar mesaj | `processed_messages` çakışması | ack, DEBUG log; iş tekrar yapılmaz |
| Kalıcı hata | Bozuk JSON, zorunlu alan eksik, bilinmeyen `event_version`, şema doğrulama hatası | **Retry'sız** `<queue>.dlq`'ya yayın (`x-error-type=permanent`), sonra ack |
| İş kuralı gereği uygulanamaz | Lead artık başka temsilcide (eski `LeadAssigned`); `report_requests` zaten son durumda | İş yapılmadan `processed_messages` yazılır, ack, INFO log (hata değil) |
| Geçici hata | DB bağlantısı, deadlock/serialization, dosya sistemi, Redis | `basic_reject(requeue=false)` → `crm.retry` → `<queue>.retry` (10 sn) → ana kuyruk |
| Beklenmeyen exception | Kod hatası | Geçici gibi ele alınır |
| Deneme sınırı | Ana kuyruk için `x-death` (`reason` = `rejected`/`delivery_limit`) sayısı + 1 = **3** ve yine hata | `<queue>.dlq`'ya yayın (`x-error-type=retries_exhausted`), publisher confirm beklenir, sonra ack |
| Consumer çöktü (ack yok) | Process öldü | RabbitMQ yeniden teslim eder; quorum `x-delivery-limit=5` aşılırsa mesaj DLX ile retry zincirine girer ve `x-death` ile sayılır (zehirli mesaj sonsuz döngüye girmez) |

DLQ'ya yazılan mesaj orijinal gövde ve özellikleri korur, ek header'lar: `x-original-queue`, `x-original-routing-key`, `x-consumer`, `x-error-type`, `x-error-class`, `x-error-message` (≤1000 karakter), `x-attempts`, `x-failed-at`.

**E-posta gönderimi** RabbitMQ retry'sına bağlı değildir: consumer `email_deliveries` satırını `pending` yazıp ack'ler; notification-worker içindeki gönderici thread'i SMTP hatasında 5 denemeye kadar üstel backoff ile tekrar dener, sonra `failed` yapar. Gönderim sonrası `sent` işaretlenemeden çökme olursa e-posta bir kez daha gidebilir (bilinen, kabul edilen sınır).

### 5.3 DLQ inceleme ve yeniden işleme (AC-07)

- RabbitMQ Management UI'da (`<queue>.dlq` → Get messages) mesaj ve header'lar görülür.
- `crm_messaging` CLI'ı (her servis image'ında):
  - `dlq list <queue> [--limit 20]` — mesajları kuyruktan çıkarmadan listeler (message_id, event_type, x-error-*, x-attempts).
  - `dlq replay <queue> [--message-id ID | --all]` — mesajı **varsayılan exchange üzerinden yalnızca `<queue>`'ya** yeniden yayınlar (diğer tüketicilere tekrar gitmez), `x-death` temizlenir, deneme sayacı sıfırlanır; DLQ'dan ack'lenir.
  - `dlq purge <queue> --message-id ID` — incelenip vazgeçilen mesajı siler.
- Replay güvenlidir çünkü tüketiciler idempotenttir.

## 6. Idempotency kuralı

1. Her consumer'ın kendi `consumer` adı vardır (ör. `pdf.quote-created`). İşleme başında aynı transaction içinde `INSERT INTO processed_messages (consumer, message_id, event_type, processed_at) ... ON CONFLICT DO NOTHING RETURNING` çalışır; satır dönmezse mesaj işlenmiştir → ack.
2. İşin DB yazımları ve `processed_messages` kaydı **aynı transaction'da** commit edilir; ack commit'ten sonra. Commit öncesi çökme → hiçbir şey yazılmamıştır, yeniden teslimde baştan işlenir. Commit sonrası ack öncesi çökme → yeniden teslimde 1. adım yakalar.
3. Aynı mesaj iki consumer instance'ına eşzamanlı giderse ikinci `INSERT` birinci commit edilene kadar PK kilidinde bekler, sonra çakışır → ack.
4. **Doğal anahtarlar ikinci savunmadır** (ör. `processed_messages` temizlendikten sonra gelen çok geç bir tekrar veya aynı iş için farklı `message_id`): `tasks.source_message_id`, `notifications (source_message_id, recipient_user_id)`, `email_deliveries (source_message_id, recipient_email)`, `documents (document_type, entity_id, version_no)`, `report_jobs.request_id`, projeksiyonlarda PK + `ON CONFLICT`.
5. DB dışı yan etkiler deterministik ve tekrarlanabilir olmalı: PDF dosya yolu `{document_type}/{entity_id}/v{version_no}-{variant}.pdf` (geçici dosyaya yazılıp atomik `rename`); WebSocket push commit sonrası en iyi çabayla; e-posta servis içi outbox ile.
6. `processed_messages` kayıtları 30 gün saklanır (scheduler/worker temizliği); bu süre outbox'ın 7 günlük saklamasından ve pratik yeniden teslim penceresinden uzundur.

## 7. Sıralama ve sürümleme

- **Global sıra garantisi yoktur** (çoklu relay, ayrı kuyruklar, retry). Tüketiciler sıradan bağımsız yazılır: Reporting upsert'leri monotondur (`cancelled` durumu `completed` ile ezilmez, `latest_version_no = GREATEST(...)`); crm-consumer `LeadAssigned`'da lead'in güncel sahibini kontrol eder; PDF her versiyon için ayrı belge üretir.
- Geriye uyumlu değişiklik (yeni opsiyonel alan) aynı `event_version` ile yapılır. Kırıcı değişiklikte `event_version` artırılır; önce her iki sürümü işleyebilen consumer'lar, sonra yeni sürümü yayınlayan producer dağıtılır. Bilinmeyen sürüm kalıcı hata olarak DLQ'ya gider.

## 8. RPC: teklif PDF önizleme

Event'lerden farklı olarak **senkron istek/yanıttır**: CRM yanıtı en fazla 5 sn bekler. Karar ve koşullar: [ADR-0025](../adr/0025-servisler-arasi-iletisim-stili.md), [ADR-0026](../adr/0026-teklif-pdf-onizleme-rpc.md). REST ucu: [rest.md §2.6](rest.md#26-teklifler-quotes).

### 8.1 Topoloji

| Öğe | Değer | Kim declare eder |
|---|---|---|
| Exchange | `pdf.rpc`, direct, durable | Topoloji tanımı (relay, crm-api, pdf-rpc; idempotent) |
| Kuyruk | `pdf.rpc.render-preview`; **durable + auto-delete, exclusive değil**, `x-queue-type=classic`. RabbitMQ 4.4 kalıcı olmayan ve exclusive olmayan kuyrukları reddettiği için durable; son tüketici gidince kuyruk yine silinir | Yalnızca sunucu (`pdf-rpc`) |
| Binding | `pdf.rpc` ← routing key `pdf.rpc.render-preview` | Sunucu |
| Yanıt | Direct reply-to (`amq.rabbitmq.reply-to`), varsayılan exchange | – (broker sanal kuyruğu) |

Relay RPC kuyruğunu declare **etmez**: servis kapalıyken kuyruğun olmaması bilinçlidir (mesaj `basic.return` ile hemen döner). Retry kuyruğu ve DLQ yoktur.

### 8.2 İstek

| AMQP özelliği | Değer |
|---|---|
| `reply_to` | `amq.rabbitmq.reply-to` |
| `correlation_id` | Çağrı başına yeni UUID (istek/yanıt eşleştirmesi) |
| `delivery_mode` | `1` (kalıcı değil) |
| `expiration` | `"5000"` (ms; istemci timeout'u ile aynı) |
| `mandatory` | `True` (yayın bayrağı) |
| `type` | `RenderQuotePreview` |
| `app_id` / `content_type` | `crm` / `application/json` |
| `headers` | `x-correlation-id` (izleme ID'si), `rpc_version=1` |

Gövde (UTF-8 JSON):

| Alan | Tip | Not |
|---|---|---|
| `quote` | object | `QuoteCreated` v1 payload şeması (§3.2); `previous_version_no` yok, `status` versiyonun güncel durumu |
| `requested_by` | `ActorRef` | Yalnızca log/filigran; yetki CRM'de verilmiştir |
| `requested_at` | datetime | |

### 8.3 Yanıt

| Durum | `headers.x-rpc-status` | `content_type` | Gövde |
|---|---|---|---|
| Başarılı | `ok` | `application/pdf` | Ham PDF baytları (base64 değil), en fazla 5 MB |
| Hata | `error` | `application/json` | `{"error_code": "render_failed" \| "too_large" \| "invalid_request", "message": "..."}` |

Yanıt, istekteki `correlation_id`'yi kopyalar; `delivery_mode=1`, varsayılan exchange'e `reply_to` routing key'iyle yayınlanır. Sunucu prefetch 1, manual ack (yanıt yayınlandıktan sonra); `expiration` geçmiş istekler kuyruktan broker tarafından atılır.

### 8.4 Hata davranışı (istemci, crm-api)

| Durum | Davranış | REST yanıtı |
|---|---|---|
| Kuyruk yok (servis kapalı) | `basic.return` (`NO_ROUTE`) gelir, beklenmez | 503 `pdf_preview_unavailable` |
| 5 sn içinde yanıt yok | Bekleme kesilir; geç gelen yanıt atılır | 503 `pdf_preview_unavailable` |
| `x-rpc-status=error` | Hata loglanır (`x-correlation-id` ile) | 503 `pdf_preview_unavailable` |
| Tanınmayan `correlation_id` | Yanıt atılır, DEBUG log | – |
| Art arda 3 hata/timeout | Circuit breaker açılır, 30 sn RabbitMQ'ya gidilmez; sonra tek deneme (half-open) | 503 `pdf_preview_unavailable` |
| RabbitMQ bağlantısı yok | Yayın denenmez | 503 `pdf_preview_unavailable` |

Otomatik retry yoktur (kullanıcı tekrar deneyebilir; işlem yan etkisiz ve idempotenttir). Outbox kullanılmaz; RPC hiçbir DB transaction'ının içinde çağrılmaz.
