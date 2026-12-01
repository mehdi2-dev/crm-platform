# REST API Tasarımı

> Kaynak sözleşme FastAPI'nin ürettiği OpenAPI'dir (`/api/docs`, `/api/openapi.json`); bu doküman tasarım kararlarını ve endpoint listesini onaya sunar. İzin kodları ve görünürlük: [is-kurallari §8–9](../analiz/is-kurallari.md#8-rol-ve-izin-matrisi). Alan adları [er.md](../mimari/er.md) ile aynıdır.

## 1. Ortak kurallar

### 1.1 Sürüm, biçim ve adlandırma
- Taban yol `/api/v1` (gateway üzerinden). Kırıcı değişiklikte `/api/v2` açılır; ek alanlar kırıcı sayılmaz.
- JSON, UTF-8, alan adları `snake_case`. Kimlikler UUID string.
- Zaman: ISO 8601 UTC (`2026-12-01T09:30:00Z`); yalnızca tarih alanları `YYYY-MM-DD` (`valid_until`, rapor `date_from`/`date_to`, İstanbul günü olarak yorumlanır).
- Para ve oranlar **string** (`"12500.00"`, `"15.00"`): kayan nokta hatası yok, `Decimal` ile birebir.
- Oluşturma `201` + `Location` header'ı; asenkron kabul `202` + `Location` (durum kaynağı) + `Retry-After` (Asynchronous Request-Reply, bkz. §2.10); gövdesiz başarı `204`.
- Durum değiştiren işlemler kaynak üzerinde **eylem uçları** olarak tasarlanır (`POST /quotes/{id}/submit`); durum alanı `PATCH` ile değiştirilemez. Böylece her geçiş tek bir use case'e ve izne bağlanır.
- Detay yanıtları arayüz için `allowed_actions` dizisi döner (ör. `["revise","submit"]`); istemci butonları buna göre gösterir, sunucu yine de her isteği doğrular.

### 1.2 Kimlik doğrulama
- `Authorization: Bearer <access_token>` (JWT RS256, 15 dk). Kimlik doğrulamasız uçlar: `POST /auth/login`, `POST /auth/refresh`, health uçları.
- Refresh token httpOnly cookie'dedir (`Path=/api/v1/auth`, `SameSite=Strict`, `Secure`); gövdede dönmez.
- Access token claim'leri: `sub` (user_id), `role`, `team_id`, `iss=crm`, `aud=crm-platform`, `iat`, `exp`, `jti`. İzinler token'da taşınmaz; CRM her istekte rolün güncel iznini Redis cache'ten (DB fallback) okur ve kullanıcının aktif olduğunu doğrular. Yardımcı servisler yalnızca imzayı, `exp`, `aud` ve `sub/role/team_id` claim'lerini kullanır.

### 1.3 Sayfalama ve sıralama
- `page` (≥1, varsayılan 1), `page_size` (1–100, varsayılan 20).
- Yanıt: `{"items": [...], "page": 1, "page_size": 20, "total": 137}`.
- `sort=-created_at,status` — yalnızca endpoint'in beyaz listesindeki alanlar; `-` azalan. Varsayılan `-created_at`. Listeler her zaman `id` ile ikincil sıralanır (kararlı sayfalama).

### 1.4 Filtreleme
- Eşitlik filtreleri sorgu parametresidir: `?status=new&owner_id=...`. Çoklu değer virgülle: `status=new,contacted`.
- Aralıklar `_from` / `_to` (dahil): `created_from=2026-11-01&created_to=2026-11-30`.
- `q`: serbest metin (≥2 karakter; pg_trgm ile ad/unvan/numara araması).
- Kapsam filtresi her zaman sunucu tarafından eklenir; istemcinin verdiği `owner_id`/`team_id` kapsamla **kesiştirilir** (kapsam dışı değer boş sonuç döner, hata vermez). Raporlarda ise kapsam dışı filtre 422 döner (bkz. §2.10), çünkü rapor sessizce eksik üretilmemeli.

### 1.5 Hata formatı ve hata kodları

Tüm hatalar `application/problem+json` (RFC 9457):

```json
{
  "type": "https://crm.local/problems/insufficient-stock",
  "title": "Stok yetersiz",
  "status": 409,
  "detail": "2 üründe istenen miktar stoktan fazla.",
  "instance": "/api/v1/sales",
  "code": "insufficient_stock",
  "correlation_id": "3f6c2a9e-8d0b-4a57-9c39-5d1e2b7a0c11",
  "errors": [
    {"field": "lines[0]", "product_id": "0b5e...", "requested": 3, "available": 1}
  ]
}
```

`code` makine tarafından okunur ve sabittir; `title`/`detail` Türkçe ve değişebilir. Doğrulama hatalarında `errors[]` alan bazlıdır (`{"field": "lines[1].quantity", "message": "..."}`).

| HTTP | `code` | Ne zaman |
|---|---|---|
| 401 | `authentication_required` | Token yok |
| 401 | `invalid_token` / `token_expired` | İmza/claim geçersiz / süresi dolmuş |
| 401 | `invalid_credentials` | Hatalı e-posta/parola veya pasif kullanıcı |
| 401 | `invalid_refresh_token` | Refresh token yok, süresi dolmuş, iptal edilmiş veya tekrar kullanılmış (aile iptal edilir) |
| 403 | `permission_denied` | Rolde gerekli izin yok |
| 403 | `self_approval_forbidden` | Kendi teklifini onaylama/reddetme |
| 403 | `cancel_window_expired` | Temsilci 30 gün sonrası iptal |
| 404 | `resource_not_found` | Kayıt yok, silinmiş **veya kapsam dışı** |
| 404 | `document_not_found` | PDF henüz üretilmemiş, yok veya kapsam dışı (PDF Service) |
| 404 | `report_not_found` | Rapor dosyası hazır değil, yok veya kapsam dışı (Reporting Service) |
| 409 | `invalid_state_transition` | Durum makinesinin izin vermediği geçiş |
| 409 | `resource_not_editable` | Salt okunur durumdaki kayıt (converted lead, açık olmayan görev vb.) |
| 409 | `duplicate_lead` | E-posta/vergi no açık lead veya müşteriyle eşleşiyor |
| 409 | `possible_duplicate` | Telefon eşleşmesi (uyarı); `can_override` alanı döner |
| 409 | `duplicate_customer` | Müşteri oluşturma/dönüştürmede e-posta/vergi no çakışması |
| 409 | `quote_not_approved` | Satış için teklif `approved` değil |
| 409 | `quote_expired` | Geçerlilik süresi dolmuş |
| 409 | `quote_already_converted` | Tekliften satış zaten var |
| 409 | `quote_version_mismatch` | İstekteki `version_no` güncel versiyon değil |
| 409 | `insufficient_stock` | Stok yetersiz (satış veya düzeltme) |
| 409 | `sale_in_progress` | Aynı teklif için satış işlemi sürüyor (Redis ön filtresi) |
| 409 | `resource_in_use` | Kullanılmış kayıt silinmek isteniyor |
| 409 | `email_taken` / `sku_taken` / `team_name_taken` / `category_name_taken` | Benzersizlik ihlali |
| 409 | `conflict` | Eşzamanlı başka bir işlemle DB kısıtı çakıştı; tekrar denenebilir (bilinen kısıtlar kendi koduyla döner, ör. `quote_already_converted`) |
| 409 | `team_manager_conflict` | Kullanıcı zaten başka ekibin yöneticisi / pasife alınacak kullanıcı ekip yöneticisi |
| 409 | `admin_lockout` | Admin rolünden `roles.manage` kaldırma veya son aktif admini pasife alma |
| 422 | `validation_error` | Şema/format doğrulaması |
| 422 | `reason_required` | Gerekçe zorunlu işlemlerde gerekçe yok |
| 422 | `invalid_assignee` | Atanan kullanıcı pasif, uygun rolde değil veya aktörün ekibinde değil |
| 422 | `product_inactive` | Pasif ürün teklif/revizyona ekleniyor |
| 422 | `not_stock_tracked` | Hizmet ürününde stok işlemi |
| 422 | `filter_out_of_scope` | Rapor filtresi kullanıcının kapsamı dışında |
| 422 | `idempotency_key_reused` | Aynı `Idempotency-Key` farklı bir gövdeyle tekrar gönderildi (rapor talebi) |
| 422 | `invalid_setting_value` / `weak_password` | Ayar/parola kuralı (parola: en az 10 karakter, harf ve rakam, en fazla 72 bayt) |
| 422 | `invalid_current_password` | Parola değiştirmede mevcut parola hatalı |
| 429 | `too_many_attempts` | Giriş deneme sınırı (`Retry-After` header'ı) |
| 500 | `internal_error` | Beklenmeyen hata (ayrıntı yalnızca logda, `correlation_id` ile) |
| 503 | `service_unavailable` | DB erişilemez |
| 503 | `pdf_preview_unavailable` | PDF önizleme üretilemedi: PDF servisi kapalı, 5 sn timeout, servis hatası veya circuit breaker açık ([ADR-0026](../adr/0026-teklif-pdf-onizleme-rpc.md)) |

### 1.6 404 / 403 politikası
1. Önce **izin**: endpoint'in izni rolde yoksa kayda bakılmadan **403**.
2. Sonra **kapsam**: kayıt kullanıcının kapsamında değilse, var olsa bile **404** `resource_not_found` (varlık, sahibi veya durumu sızdırılmaz). Aynı kural alt kaynaklarda (`/customers/{id}/notes`), dosya indirmede ve mükerrer kontrol yanıtında uygulanır.
3. Kapsam içindeki kayıtta domain kuralı ihlali → 409/422/403 (ilgili kod).

### 1.7 Correlation ID
- İstek header'ı `X-Correlation-ID` (≤64 karakter, `[A-Za-z0-9-]`); yoksa veya geçersizse gateway/middleware UUID üretir. Yanıtta aynı header döner, hata gövdesinde `correlation_id` alanı bulunur.
- ID log context'ine, `outbox.correlation_id`'ye, AMQP mesajının `headers.x-correlation-id` header'ına ve zarfına, tüketicilerin loglarına taşınır ([events.md §1](events.md#1-ortak-mesaj-zarfı)). AMQP `correlation_id` özelliği yalnızca RPC eşleştirmesi içindir.

### 1.8 Diğer
- `Idempotency-Key` yalnızca `POST /reports`'ta, **isteğe bağlı** desteklenir (≤64 karakter): aynı kullanıcı + anahtar tekrarında yeni talep açılmaz, mevcut talep aynı 202 yanıtıyla döner; aynı anahtar farklı gövdeyle 422 `idempotency_key_reused`. Satış `sales.quote_id UNIQUE` ile doğal olarak idempotent; diğer POST'ların tekrarı iş kuralıyla engellenir (ör. aynı geçiş ikinci kez 409).
- Rate limit: yalnızca giriş ucunda (uygulama içinde, Redis).

## 2. Endpoint'ler (CRM, `/api/v1`)

### 2.1 Kimlik ve oturum (identity)

| Metot | Yol | İzin | Açıklama | Önemli hatalar |
|---|---|---|---|---|
| POST | `/auth/login` | – | `{email, password}` → `{access_token, token_type, expires_in, user}` + refresh cookie | 401 `invalid_credentials`, 429 |
| POST | `/auth/refresh` | cookie | Refresh rotasyonu, yeni access token | 401 `invalid_refresh_token` |
| POST | `/auth/logout` | oturum | Refresh token ailesini iptal eder, cookie siler → 204 | – |
| GET | `/auth/me` | oturum | Kullanıcı, rol, ekip, izin listesi | – |
| PUT | `/auth/me/password` | oturum | `{current_password, new_password}` → 204; tüm refresh token'lar iptal edilir (diğer oturumlar kapanır) | 422 `weak_password`, `invalid_current_password` |

### 2.2 Kullanıcı, ekip, rol, ayar (identity)

| Metot | Yol | İzin | Açıklama | Önemli hatalar |
|---|---|---|---|---|
| GET | `/users` | `users.read` | Filtre: `role`, `team_id`, `is_active`, `q`. Manager yalnızca kendi ekibi | – |
| POST | `/users` | `users.manage` | `{email, full_name, password, role, team_id}` | 409 `email_taken`, 422 |
| GET | `/users/{id}` | `users.read` | Detay | 404 |
| PATCH | `/users/{id}` | `users.manage` | `full_name`, `role`, `team_id`. Ekip değişince açık kayıtların `team_id`'si taşınır | 409 `team_manager_conflict`, 422 |
| POST | `/users/{id}/deactivate` | `users.manage` | Pasife alır, refresh token'ları iptal eder | 409 `team_manager_conflict`, `admin_lockout` |
| POST | `/users/{id}/activate` | `users.manage` | Aktif eder | – |
| GET | `/teams` | `users.read` | Ekipler (manager: kendi ekibi) | – |
| POST | `/teams` | `teams.manage` | `{name, manager_id}` | 409 `team_manager_conflict`, 422 |
| GET | `/teams/{id}` | `users.read` | Ekip + üyeler | 404 |
| PATCH | `/teams/{id}` | `teams.manage` | `name`, `manager_id` | 409 `team_manager_conflict` |
| DELETE | `/teams/{id}` | `teams.manage` | Soft delete (üyesi yoksa) | 409 `resource_in_use` |
| GET | `/roles` | `roles.manage` | Roller ve izinleri | – |
| GET | `/permissions` | `roles.manage` | İzin kataloğu | – |
| PUT | `/roles/{code}/permissions` | `roles.manage` | `{permissions: [...]}` tam liste | 409 `admin_lockout`, 422 |
| GET | `/settings` | `settings.manage` | Sistem ayarları | – |
| PUT | `/settings/{key}` | `settings.manage` | ör. `discount_approval_threshold` = `"15.00"` (0–100) | 422 `invalid_setting_value`, 404 |

### 2.3 Lead'ler (leads)

| Metot | Yol | İzin | Açıklama | Önemli hatalar |
|---|---|---|---|---|
| GET | `/leads` | `leads.read` | Filtre: `status`, `owner_id`, `team_id`, `source`, `unassigned`, `q`, `created_from/to`. Sıralama: `created_at`, `updated_at`, `contact_name` | – |
| POST | `/leads` | `leads.create` | `{contact_name, company_name?, email?, phone?, tax_number?, source, owner_id?, duplicate_override_reason?}`; temsilcide `owner_id` = kendisi | 409 `duplicate_lead`, `possible_duplicate`; 403 (override izni yok); 422 `invalid_assignee` |
| POST | `/leads/duplicate-check` | `leads.create` | `{email?, phone?, tax_number?}` → `{matches: [{match_field, entity_type, id?, display_name?}]}` | – |
| GET | `/leads/{id}` | `leads.read` | Detay + `allowed_actions` | 404 |
| PATCH | `/leads/{id}` | `leads.update` | İletişim alanları (durum/sahip hariç); e-posta/telefon/vergi no değişince mükerrer kontrol | 409 `resource_not_editable`, `duplicate_lead` |
| DELETE | `/leads/{id}` | `leads.delete` | Soft delete | 409 `resource_in_use` (converted) |
| POST | `/leads/{id}/status` | `leads.update` (+`leads.reopen`) | `{status, reason?}` | 409 `invalid_state_transition`, `duplicate_lead`; 422 `reason_required`; 403 |
| POST | `/leads/{id}/assign` | `leads.assign` | `{owner_id}`; açık görevleri aktarır, `LeadAssigned` | 409 `invalid_state_transition`; 422 `invalid_assignee` |
| POST | `/leads/{id}/convert` | `leads.convert` | `{customer: {...}}` veya `{existing_customer_id}` → 201 müşteri | 409 `invalid_state_transition`, `duplicate_customer`; 404 (müşteri kapsam dışı) |
| GET | `/leads/{id}/history` | `leads.read` | Durum ve atama geçmişi | 404 |
| GET | `/leads/{id}/interactions` | `leads.read` | Görüşme geçmişi (`occurred_at` azalan) | 404 |
| POST | `/leads/{id}/interactions` | `activities.write` | `{type, occurred_at, subject, summary}` | 404, 422 |
| GET | `/leads/{id}/notes` | `leads.read` | Notlar | 404 |
| POST | `/leads/{id}/notes` | `activities.write` | `{body}` | 404 |

### 2.4 Müşteriler (customers + tasks/aktivite)

| Metot | Yol | İzin | Açıklama | Önemli hatalar |
|---|---|---|---|---|
| GET | `/customers` | `customers.read` | Filtre: `type`, `owner_id`, `team_id`, `city`, `q` | – |
| POST | `/customers` | `customers.create` | Tipe göre zorunlu alanlar (bireysel: `first_name`, `last_name`; kurumsal: `company_name`, `tax_office`, `tax_number`) | 409 `duplicate_customer`, 422 |
| GET | `/customers/{id}` | `customers.read` | Detay + birincil iletişim | 404 |
| PATCH | `/customers/{id}` | `customers.update` | `type` değiştirilemez | 409 `duplicate_customer`, 422 |
| DELETE | `/customers/{id}` | `customers.delete` | Soft delete | 409 `resource_in_use` |
| POST | `/customers/{id}/assign` | `customers.assign` | `{owner_id}`; açık görevler aktarılır | 422 `invalid_assignee` |
| GET | `/customers/{id}/contacts` | `customers.read` | İletişim kişileri | 404 |
| POST | `/customers/{id}/contacts` | `customers.update` | `{full_name, title?, email?, phone?, is_primary}` | 422 |
| PATCH | `/customers/{id}/contacts/{contact_id}` | `customers.update` | Güncelleme | 404 |
| DELETE | `/customers/{id}/contacts/{contact_id}` | `customers.update` | Soft delete | 404 |
| GET | `/customers/{id}/interactions` | `customers.read` | Görüşme geçmişi (dönüştürülen lead'inkiler dahil) | 404 |
| POST | `/customers/{id}/interactions` | `activities.write` | Görüşme kaydı | 404, 422 |
| GET | `/customers/{id}/notes` | `customers.read` | Notlar | 404 |
| POST | `/customers/{id}/notes` | `activities.write` | Not | 404 |
| PATCH | `/notes/{id}` | `activities.write` | Yalnızca yazan kişi veya kapsam içi manager/admin | 403, 404 |
| DELETE | `/notes/{id}` | `activities.write` | Soft delete, aynı kural | 403, 404 |

### 2.5 Katalog (catalog)

| Metot | Yol | İzin | Açıklama | Önemli hatalar |
|---|---|---|---|---|
| GET | `/categories` | `catalog.read` | Kategoriler (cache'li) | – |
| POST | `/categories` | `catalog.manage` | `{name, description?}` | 409 (ad), 422 |
| PATCH | `/categories/{id}` | `catalog.manage` | Ad, açıklama, `is_active` | 404 |
| DELETE | `/categories/{id}` | `catalog.manage` | Soft delete | 409 `resource_in_use` |
| GET | `/products` | `catalog.read` | Filtre: `category_id`, `type`, `is_active`, `q`. Sıralama: `name`, `unit_price` | – |
| POST | `/products` | `catalog.manage` | `{category_id, sku, name, description?, type, unit_price, vat_rate, stock?}` | 409 `sku_taken`; 422 (hizmette stok) |
| GET | `/products/{id}` | `catalog.read` | Detay | 404 |
| PATCH | `/products/{id}` | `catalog.manage` | `name`, `description`, `category_id`, `unit_price`, `vat_rate` (fiyat/KDV audit'lenir; `sku`, `type`, `stock` değişmez) | 422 |
| POST | `/products/{id}/activate` · `/deactivate` | `catalog.manage` | Aktif/pasif | 404 |
| DELETE | `/products/{id}` | `catalog.manage` | Soft delete | 409 `resource_in_use` |
| GET | `/products/{id}/stock-movements` | `catalog.read` | Stok hareketleri | 404 |
| POST | `/products/{id}/stock-adjustments` | `stock.adjust` | `{quantity_delta, reason}` | 409 `insufficient_stock`; 422 `not_stock_tracked`, `reason_required` |

### 2.6 Teklifler (quotes)

| Metot | Yol | İzin | Açıklama | Önemli hatalar |
|---|---|---|---|---|
| GET | `/quotes` | `quotes.read` | Filtre: `status`, `customer_id`, `owner_id`, `team_id`, `valid_until_from/to`, `created_from/to`, `q`. Yönetici onay kuyruğu: `status=pending_approval` | – |
| POST | `/quotes` | `quotes.create` | Gövde aşağıda → 201, v1 `draft`, `QuoteCreated` | 404 (müşteri), 422 `product_inactive`, `validation_error` |
| GET | `/quotes/{id}` | `quotes.read` | Güncel versiyon, kalemler, toplamlar, `pdf_url`, `allowed_actions` | 404 |
| GET | `/quotes/{id}/versions` | `quotes.read` | Versiyon özetleri (no, durum, toplam, oluşturan, tarih) | 404 |
| GET | `/quotes/{id}/versions/{version_no}` | `quotes.read` | Versiyon detayı (değişmez) | 404 |
| POST | `/quotes/{id}/versions/{version_no}/preview` | `quotes.read` | Anında PDF önizleme (senkron RabbitMQ RPC, en fazla 5 sn): `200 application/pdf`, ≤5 MB, "ÖNİZLEME" filigranlı, saklanmaz; gövde yok. Kalıcı PDF `/files/pdf/...`'ten indirilir ([ADR-0026](../adr/0026-teklif-pdf-onizleme-rpc.md)) | 404; 503 `pdf_preview_unavailable` |
| POST | `/quotes/{id}/revisions` | `quotes.update` | Tam içerikle yeni versiyon (`draft`), öncekini `superseded` yapar, `QuoteRevised` | 409 `invalid_state_transition`; 422 |
| POST | `/quotes/{id}/submit` | `quotes.submit` | → `approved` (+`QuoteDecided`, otomatik) veya `pending_approval` (+`QuoteApprovalRequested`) | 409 `invalid_state_transition`, `quote_expired` |
| POST | `/quotes/{id}/approve` | `quotes.approve` | Ekip yöneticisi/admin; `QuoteDecided` (`approved`) | 403 `self_approval_forbidden`; 404; 409 `invalid_state_transition`, `quote_expired` |
| POST | `/quotes/{id}/reject` | `quotes.approve` | `{reason}`; `QuoteDecided` (`rejected`) | 403; 404; 409; 422 `reason_required` |

Teklif oluşturma/revizyon gövdesi:

```json
{
  "customer_id": "6a1d...",
  "valid_until": "2026-12-31",
  "header_discount_rate": "5.00",
  "notes": "Teslimat 3 hafta.",
  "lines": [
    {"product_id": "f2c1...", "quantity": 2, "discount_rate": "10.00"},
    {"product_id": "9ab4...", "quantity": 1, "discount_rate": "0.00"}
  ]
}
```
(`customer_id` yalnızca oluşturmada; revizyonda müşteri değişmez.)

### 2.7 Satışlar (sales)

| Metot | Yol | İzin | Açıklama | Önemli hatalar |
|---|---|---|---|---|
| GET | `/sales` | `sales.read` | Filtre: `status`, `owner_id`, `team_id`, `customer_id`, `sold_from/to` | – |
| POST | `/sales` | `sales.create` | `{quote_id, version_no?}` → 201 satış, `SaleCompleted` | 404; 409 `quote_not_approved`, `quote_expired`, `quote_already_converted`, `quote_version_mismatch`, `insufficient_stock`, `sale_in_progress` |
| GET | `/sales/{id}` | `sales.read` | Satış, kalemler, `pdf_url`, `allowed_actions` | 404 |
| POST | `/sales/{id}/cancel` | `sales.cancel` (+`sales.cancel_late` 30 gün sonrası) | `{reason}`; stok iadesi, `SaleCancelled` | 403 `cancel_window_expired`; 409 `invalid_state_transition`; 422 `reason_required` |

### 2.8 Görevler (tasks)

| Metot | Yol | İzin | Açıklama | Önemli hatalar |
|---|---|---|---|---|
| GET | `/tasks` | `tasks.read` | Filtre: `status`, `type`, `priority`, `assignee_id`, `lead_id`, `customer_id`, `overdue=true`, `due_from/to`. Sıralama: `due_at`, `priority`, `created_at` | – |
| POST | `/tasks` | `tasks.create` (+`tasks.assign` başkasına) | `{title, description?, type, priority, due_at, assignee_id?, lead_id?, customer_id?}` | 403; 404 (ilişkili kayıt); 422 `invalid_assignee` |
| GET | `/tasks/{id}` | `tasks.read` | Detay | 404 |
| PATCH | `/tasks/{id}` | `tasks.update` | `title`, `description`, `type`, `priority`, `due_at` (ileri alınırsa gecikme işareti sıfırlanır) | 409 `resource_not_editable` |
| POST | `/tasks/{id}/assign` | `tasks.assign` | `{assignee_id}` | 409 `resource_not_editable`; 422 `invalid_assignee` |
| POST | `/tasks/{id}/complete` | `tasks.update` | `open → done` | 409 `invalid_state_transition` |
| POST | `/tasks/{id}/cancel` | `tasks.update` | `open → cancelled` (oluşturan, manager, admin) | 403; 409 |

### 2.9 Denetim (audit)

| Metot | Yol | İzin | Açıklama | Önemli hatalar |
|---|---|---|---|---|
| GET | `/audit-logs` | `audit.read` | Filtre: `entity_type`, `entity_id`, `actor_id`, `action`, `created_from/to`. Manager yalnızca `team_id` = kendi ekibi. Değiştirme/silme ucu yok | – |

### 2.10 Raporlar (reporting_requests)

| Metot | Yol | İzin | Açıklama | Önemli hatalar |
|---|---|---|---|---|
| POST | `/reports` | `reports.request` | `{report_type, filters}` → **202** `{id, status: "queued", ...}` + `Location: /api/v1/reports/{id}` + `Retry-After: 5`, `ReportRequested`. İsteğe bağlı `Idempotency-Key` header'ı | 422 `validation_error`, `filter_out_of_scope`, `idempotency_key_reused` |
| GET | `/reports` | `reports.request` | Kapsamdaki talepler; filtre `status`, `report_type` | – |
| GET | `/reports/{id}` | `reports.request` | `status` (`queued`/`completed`/`failed`), `row_count`, `error_message`, `download_url` (`/files/reports/{id}`) | 404 |

Rapor filtreleri:

| `report_type` | Filtreler | Çıktı |
|---|---|---|
| `sales` | `date_from`, `date_to` (zorunlu, ≤ 366 gün), `owner_ids[]`, `team_id`, `customer_id`, `product_id`, `category_id`, `status` (`completed`/`cancelled`/`all`, varsayılan `completed`) | Satış başına satır + kalem sayfası |
| `rep_performance` | `date_from`, `date_to` (zorunlu), `team_id`, `owner_ids[]` | Temsilci başına: satış adedi, ciro (KDV hariç net), ortalama indirim (Σ indirim / Σ brüt), teklif→satış dönüşüm oranı |

Kapsam: sales_rep için `owner_ids` yalnızca kendisi olabilir; manager için `team_id` yalnızca kendi ekibi ve `owner_ids` ekip üyeleri. Aksi 422 `filter_out_of_scope`. CRM kapsamı `scope` alanı olarak talebe ve event'e ekler.

**Asynchronous Request-Reply** ([ADR-0014](../adr/0014-raporlama-mimarisi.md)): istemci 202 yanıtındaki `Location`'ı `Retry-After` saniye arayla sorgular; `GET /reports/{id}` iş bitmeden `200` + `status: "queued"` ve `Retry-After` döner, bitince `completed`/`failed` + `download_url`. Kullanıcı ayrıca `ReportCompleted` bildirimi alır, yani polling zorunlu değildir.

### 2.11 Sağlık

`GET /health/live`, `GET /health/ready` — her serviste; gateway dışına açılmaz. CRM bunları iç ağdan sistem durumu için çağırır (§2.12).

### 2.12 Sistem durumu (yönetim)

| Metot | Yol | İzin | Açıklama | Önemli hatalar |
|---|---|---|---|---|
| GET | `/admin/system-status` | `settings.manage` (varsayılan yalnızca admin) | Yardımcı servislerin `/health/ready` sonucu (senkron `httpx`, servis başına 2 sn timeout, retry yok) + RabbitMQ Management API'den kuyruk ve DLQ mesaj sayıları. Ulaşılamayan servis `"status": "down"`; yanıt yine **200** ([ADR-0025](../adr/0025-servisler-arasi-iletisim-stili.md)) | 403 |

```json
{
  "checked_at": "2026-12-01T09:30:00Z",
  "services": [
    {"name": "crm-api", "status": "up"},
    {"name": "notification-api", "status": "up", "latency_ms": 14},
    {"name": "pdf-api", "status": "down", "error": "timeout"},
    {"name": "reporting-api", "status": "up", "latency_ms": 11}
  ],
  "broker": {
    "status": "up",
    "queues": [
      {"name": "pdf.quote-created", "messages": 3, "consumers": 0, "dlq_messages": 0},
      {"name": "notification.lead-assigned", "messages": 0, "consumers": 1, "dlq_messages": 2}
    ]
  }
}
```

`queues` yalnızca event kuyruklarını (ana kuyruk + `.dlq` sayısı) listeler; `consumers` Management API'nin verdiği tüketici sayısıdır (worker'ların HTTP ucu olmadığından onların durumu buradan izlenir). Management API'ye ulaşılamazsa `"broker": {"status": "down", "queues": []}`.

## 3. Yardımcı servislerin HTTP uçları (gateway üzerinden)

Tümü `Authorization: Bearer` ister; JWT public key ile doğrulanır.

| Servis | Metot | Yol | Açıklama | Hatalar |
|---|---|---|---|---|
| Notification | GET | `/api/v1/notifications` | Kendi bildirimleri; `unread_only`, sayfalama | – |
| Notification | GET | `/api/v1/notifications/unread-count` | `{count}` | – |
| Notification | POST | `/api/v1/notifications/{id}/read` | Okundu → 204 | 404 (başkasının) |
| Notification | POST | `/api/v1/notifications/read-all` | Tümü okundu → 204 | – |
| Notification | WS | `/ws` | Protokol: [ADR-0016](../adr/0016-websocket-bildirimleri.md) | close 1008, 4401 |
| PDF | GET | `/files/pdf/quotes/{quote_id}/versions/{version_no}` | Teklif PDF'i (`application/pdf`): onaylı versiyonda resmi belge, değilse "TASLAK – ONAYLANMAMIŞTIR" filigranlı taslak; `X-Document-Variant: final\|draft` ([ADR-0028](../adr/0028-taslak-ve-resmi-teklif-pdf.md)) | 404 `document_not_found` |
| PDF | GET | `/files/pdf/sales/{sale_id}` | Satış belgesi | 404 `document_not_found` |
| Reporting | GET | `/files/reports/{request_id}` | Excel (`.xlsx`) | 404 `report_not_found` |

Dosya uçlarında yetki, servisin kendi kaydındaki `owner_id`/`team_id` snapshot'ına göre [is-kurallari §9](../analiz/is-kurallari.md#9-kayıt-görünürlüğü) kuralıyla verilir. Kayıt yoksa (henüz üretilmemiş) ve kapsam dışıysa yanıt aynıdır (404); arayüz, CRM'de erişebildiği bir belge için 404'ü "hazırlanıyor" olarak gösterir.

## 4. Örnek yanıt: teklif detayı

```json
{
  "id": "1c9e...",
  "quote_number": "TKF-2026-000123",
  "status": "approved",
  "customer": {"id": "6a1d...", "display_name": "Lezzet Pastaneleri A.Ş."},
  "owner": {"id": "a7b2...", "full_name": "Ayşe Yılmaz"},
  "current_version": {
    "version_no": 2,
    "status": "approved",
    "valid_until": "2026-12-31",
    "header_discount_rate": "5.00",
    "lines": [
      {"line_no": 1, "product_id": "f2c1...", "sku": "FRN-KNV-10", "product_name": "Konveksiyonel fırın 10 tepsi",
       "quantity": 2, "unit_price": "150000.00", "vat_rate": "20.00", "discount_rate": "10.00",
       "line_subtotal": "300000.00", "line_discount": "43500.00", "line_net": "256500.00",
       "line_vat": "51300.00", "line_total": "307800.00"},
      {"line_no": 2, "product_id": "9ab4...", "sku": "HZM-KURULUM", "product_name": "Kurulum hizmeti",
       "quantity": 1, "unit_price": "12000.00", "vat_rate": "20.00", "discount_rate": "0.00",
       "line_subtotal": "12000.00", "line_discount": "600.00", "line_net": "11400.00",
       "line_vat": "2280.00", "line_total": "13680.00"}
    ],
    "totals": {"subtotal": "312000.00", "discount_total": "44100.00", "net_total": "267900.00",
               "vat_total": "53580.00", "grand_total": "321480.00", "effective_discount_rate": "14.13"},
    "approval_required": false,
    "discount_threshold": "15.00"
  },
  "pdf_url": "/files/pdf/quotes/1c9e.../versions/2",
  "allowed_actions": ["revise", "create_sale"]
}
```
