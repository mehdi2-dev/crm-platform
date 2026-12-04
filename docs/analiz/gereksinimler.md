# Gereksinim Kataloğu ve Kullanım Senaryoları

> Kaynak: *CRM ve Satış Yönetim Platformu – Proje gereksinimleri* (4 sayfa). Belgedeki her madde aşağıda bir ID ile listelenmiştir. Belgede olmayan ama tasarımda eklenen öğeler **EK-xx** ile ayrıca işaretlenmiş ve gerekçelendirilmiştir.
>
> ID önekleri: **FR** fonksiyonel, **BR** iş kuralı, **EV** event, **AC** kabul kriteri, **NFR** teknik/mimari, **UC** kullanım senaryosu, **EK** belgeye ek.

İlgili dokümanlar: [İş kuralları](is-kurallari.md) · [Mimari](../mimari/mimari.md) · [ER](../mimari/er.md) · [REST API](../api/rest.md) · [Event'ler](../api/events.md) · [ADR'ler](../adr/) · [Onay paketi](../mimari/onay-paketi.md)

## 1. Fonksiyonel gereksinimler (belge bölüm 2)

| ID | Gereksinim | Karşılayan tasarım |
|---|---|---|
| FR-01 | Kullanıcı tanımlama | identity modülü, `users`, `POST /users` |
| FR-02 | Ekip tanımlama | `teams`, `POST /teams` |
| FR-03 | Rol ve izin tanımlama | `roles`, `permissions`, `role_permissions`, `PUT /roles/{code}/permissions` ([ADR-0005](../adr/0005-yetki-modeli-ve-kayit-gorunurlugu.md)) |
| FR-04 | Yönetici ve satış temsilcisi erişimlerinin ayrılması | Rol/izin matrisi + `AccessScope` ([is-kurallari §8](is-kurallari.md#8-rol-ve-izin-matrisi)) |
| FR-05 | Lead (potansiyel müşteri) oluşturma | `POST /leads` |
| FR-06 | Lead'i temsilciye atama | `POST /leads/{id}/assign`, `LeadAssigned` |
| FR-07 | Lead durum takibi | Lead durum makinesi, `lead_status_history` |
| FR-08 | Mükerrer lead kontrolü | Mükerrer kuralı ([is-kurallari §3](is-kurallari.md#3-mükerrer-lead-kuralı)), partial unique index'ler |
| FR-09 | Lead'i müşteriye dönüştürme | `POST /leads/{id}/convert` |
| FR-10 | Bireysel ve kurumsal müşteri kayıtları | `customers.type` (individual/corporate) |
| FR-11 | Müşteri iletişim bilgileri | `customer_contacts` |
| FR-12 | Müşteri görüşmeleri ve notları | `interactions`, `notes` |
| FR-13 | Ürün kategorisi yönetimi | `product_categories` |
| FR-14 | Ürün ve fiyat yönetimi | `products`, fiyat değişikliği audit'i |
| FR-15 | Stok yönetimi | `products.stock`, `stock_movements` |
| FR-16 | Ürün aktif/pasif durum yönetimi | `products.is_active` |
| FR-17 | Çok kalemli teklif | `quote_versions`, `quote_lines` |
| FR-18 | Teklifte indirim | Kalem ve genel indirim oranı ([ADR-0008](../adr/0008-indirim-esigi-ve-onay.md)) |
| FR-19 | Teklif geçerlilik süresi | `quote_versions.valid_until`, süre dolumu job'u |
| FR-20 | Teklif yönetici onayı | `pending_approval` durumu, `POST /quotes/{id}/approve` |
| FR-21 | Teklif revizyonu | Değişmez `quote_versions` ([ADR-0007](../adr/0007-teklif-versiyonlama-ve-snapshot.md)) |
| FR-22 | Teklif PDF çıktısı | PDF Service: `QuoteCreated`/`QuoteRevised` ile filigranlı taslak, `QuoteDecided` (`approved`) ile resmi PDF (EK-18); anında önizleme RPC (EK-15) |
| FR-23 | Onaylı tekliften satış oluşturma | `POST /sales` |
| FR-24 | Satışta stok kontrolü | `SELECT ... FOR UPDATE` ([ADR-0009](../adr/0009-es-zamanli-satis-ve-stok.md)) |
| FR-25 | Satış iptali | `POST /sales/{id}/cancel` ([ADR-0010](../adr/0010-satis-iptali.md)) |
| FR-26 | Görev atama, öncelik, son tarih | `tasks`, `POST /tasks`, `POST /tasks/{id}/assign` |
| FR-27 | Görüşme geçmişi | `interactions` (lead ve müşteri için kronolojik) |
| FR-28 | Gecikme takibi | `overdue=true` filtresi, scheduler, `TaskOverdue` |
| FR-29 | Sistem içi bildirim | Notification Service, `notifications`, WebSocket |
| FR-30 | E-posta bildirimi | `email_deliveries`, SMTP adaptörü |
| FR-31 | Satış raporu | Reporting Service, `report_type=sales` |
| FR-32 | Temsilci performans raporu | `report_type=rep_performance` |
| FR-33 | Filtreli Excel raporları | openpyxl write_only, `POST /reports` |
| FR-34 | Denetim kayıtları (kullanıcı, tarih, değişiklik) | `audit_logs` ([ADR-0018](../adr/0018-soft-delete-ve-audit-log.md)) |

## 2. İş kuralları (belge bölüm 3)

| ID | Kural | Ayrıntı |
|---|---|---|
| BR-01 | Satış temsilcisi yalnızca yetkili olduğu müşteri ve kayıtları görür | [is-kurallari §9](is-kurallari.md#9-kayıt-görünürlüğü) |
| BR-02 | Yönetici kendi ekibini takip eder | [is-kurallari §9](is-kurallari.md#9-kayıt-görünürlüğü) |
| BR-03 | Yeni lead atandığında arama görevi oluşturulur | [is-kurallari §7](is-kurallari.md#7-görev-kuralları) |
| BR-04 | Geciken görevler için hatırlatma gönderilir | [is-kurallari §7](is-kurallari.md#7-görev-kuralları) |
| BR-05 | Temsilci değiştiğinde açık görevler aktarılır | [is-kurallari §7](is-kurallari.md#7-görev-kuralları) |
| BR-06 | Lead durum geçişleri kurallara göre sınırlıdır | [is-kurallari §1](is-kurallari.md#1-lead-durum-makinesi) |
| BR-07 | Teklif durum geçişleri kurallara göre sınırlıdır | [is-kurallari §2](is-kurallari.md#2-teklif-durum-makinesi) |
| BR-08 | Teklifte birden fazla ürün ve indirim bulunabilir | [is-kurallari §4](is-kurallari.md#4-teklif-tutarı-indirim-ve-onay-kuralı) |
| BR-09 | İndirim sınırı aşıldığında yönetici onayı gerekir | [is-kurallari §4](is-kurallari.md#4-teklif-tutarı-indirim-ve-onay-kuralı) |
| BR-10 | Onaylı teklif doğrudan değiştirilemez | [is-kurallari §2](is-kurallari.md#2-teklif-durum-makinesi) |
| BR-11 | Teklif revizyon geçmişi korunur | Değişmez `quote_versions` |
| BR-12 | Ürün fiyatı değişince eski teklifler etkilenmez | `quote_lines` fiyat/KDV snapshot'ı |
| BR-13 | Süresi dolmuş teklif satışa dönüştürülemez | [is-kurallari §5](is-kurallari.md#5-satış-kuralları) |
| BR-14 | Onaylanmamış teklif satışa dönüştürülemez | [is-kurallari §5](is-kurallari.md#5-satış-kuralları) |
| BR-15 | Aynı tekliften ikinci satış oluşturulamaz | `sales.quote_id UNIQUE` + kilit |
| BR-16 | Stok yetersizse satış tamamlanmaz | [is-kurallari §5](is-kurallari.md#5-satış-kuralları) |
| BR-17 | İptal edilen satışta stok iadesi yapılır | [is-kurallari §6](is-kurallari.md#6-satış-iptali) |
| BR-18 | Eş zamanlı satışlarda stok negatif olmaz | `FOR UPDATE` + `CHECK (stock >= 0)` |
| BR-19 | Geçmiş işlemlerde kullanılan kayıtlar fiziksel silinmez | Soft delete + DB yetkisi ([ADR-0018](../adr/0018-soft-delete-ve-audit-log.md)) |
| BR-20 | Kritik değişiklikler denetlenebilir | `audit_logs`, aynı transaction |

## 3. Event'ler (belge bölüm 5)

| ID | Event | Belgedeki etki | Tasarımdaki tüketiciler |
|---|---|---|---|
| EV-01 | `LeadAssigned` | Görev ve bildirim süreci | crm-consumer (arama görevi), Notification |
| EV-02 | `QuoteCreated` | PDF üretimi | PDF, Reporting |
| EV-03 | `QuoteRevised` | PDF üretimi | PDF, Reporting |
| EV-04 | `QuoteApprovalRequested` | Yöneticiye bildirim | Notification |
| EV-05 | `SaleCompleted` | Bildirim ve raporlama | Notification, Reporting, PDF |
| EV-06 | `ReportRequested` | Arka planda Excel raporu | Reporting |
| EV-07 | `TaskOverdue` | Gecikme bildirimi | Notification |
| EK-17 | `QuoteDecided` (belgeye ek) | Onay/ret sonucunun teklif sahibine bildirimi, resmi PDF | Notification, PDF |

Ayrıntılı sözleşmeler: [events.md](../api/events.md).

## 4. Teknik ve mimari gereksinimler (belge bölüm 4, 5, 6, 8)

| ID | Gereksinim | Karşılayan tasarım |
|---|---|---|
| NFR-01 | Ana CRM modüler monolith + hexagonal mimari | [ADR-0001](../adr/0001-moduler-monolith-ve-hexagonal-mimari.md), import-linter kontratları |
| NFR-02 | CRM iş verisi tek ilişkisel veritabanında, ilişkili tablolar halinde | `crm` veritabanı, FK'lı şema ([er.md](../mimari/er.md)) |
| NFR-03 | Ana CRM: kullanıcı, müşteri, lead, ürün, teklif, satış, görev | CRM modülleri |
| NFR-04 | Notification Service: e-posta ve sistem içi bildirim | [mimari §4](../mimari/mimari.md#4-servisler-ve-sorumluluklar) |
| NFR-05 | PDF Service: teklif ve satış belgelerinin arka planda hazırlanması | [mimari §4](../mimari/mimari.md#4-servisler-ve-sorumluluklar) |
| NFR-06 | Reporting Service: büyük raporlar ve Excel çıktıları | [ADR-0014](../adr/0014-raporlama-mimarisi.md) |
| NFR-07 | Yardımcı servisler bağımsız çalıştırılabilir | Ayrı container, ayrı DB, kuyrukta bekleme |
| NFR-08 | Yardımcı servisler CRM ile API veya RabbitMQ üzerinden haberleşir | **Her iki yolla:** RabbitMQ (varsayılan event'ler + PDF önizleme RPC, EK-15) ve API (CRM → servis `/health/ready` sağlık sorgusu, EK-16; istemci → servis HTTP uçları gateway üzerinden). Yardımcı servisler CRM'i senkron çağırmaz ([ADR-0025](../adr/0025-servisler-arasi-iletisim-stili.md)) |
| NFR-09 | Yardımcı servisler CRM tablolarına doğrudan yazmaz | Ayrı veritabanı ve DB kullanıcısı, `crm`'e CONNECT yok ([ADR-0003](../adr/0003-veri-sahipligi-ve-veritabani-ayrimi.md)) |
| NFR-10 | Domain katmanı framework/altyapıdan bağımsız | import-linter `forbidden` kontratları |
| NFR-11 | RabbitMQ ile asenkron işleme; kullanıcı PDF/rapor için beklemez | Outbox + 201 hemen dönüş; rapor Asynchronous Request-Reply (202 + `Location` + `Retry-After`) ([mimari §15](../mimari/mimari.md#15-senkron-ve-asenkron-üç-eksen)) |
| NFR-12 | Producer/consumer, exchange, routing key | `crm.events` topic exchange ([ADR-0012](../adr/0012-rabbitmq-topolojisi-retry-dlq.md)) |
| NFR-13 | Acknowledgement | Manual ack, publisher confirms |
| NFR-14 | Kalıcı mesajlar | `delivery_mode=2`, durable quorum kuyruklar |
| NFR-15 | Sınırlı retry | TTL'li retry kuyruğu, en fazla 3 deneme |
| NFR-16 | Dead letter queue | `<queue>.dlq` |
| NFR-17 | Idempotent consumer | `processed_messages` + doğal anahtarlar ([ADR-0013](../adr/0013-idempotent-consumer.md)) |
| NFR-18 | Transactional Outbox | [ADR-0011](../adr/0011-transactional-outbox.md) |
| NFR-19 | Mesaj sözleşmeleri ve hata davranışları dokümante | [events.md](../api/events.md) |
| NFR-20 | REST API ve Swagger/OpenAPI | FastAPI OpenAPI, [rest.md](../api/rest.md) |
| NFR-21 | PostgreSQL; migration, index, transaction, pagination | PostgreSQL 16, Alembic, [er.md](../mimari/er.md), sayfalama kuralı |
| NFR-22 | Redis: cache, locking, cache invalidation | [ADR-0023](../adr/0023-redis-kullanimi.md) |
| NFR-23 | Docker Compose: CRM, yardımcı servisler, DB, RabbitMQ, Redis | [mimari §8](../mimari/mimari.md#8-dağıtım-docker-compose) |
| NFR-24 | JWT ve rol bazlı erişim kontrolü | [ADR-0004](../adr/0004-jwt-rs256-kimlik-dogrulama.md), [ADR-0005](../adr/0005-yetki-modeli-ve-kayit-gorunurlugu.md) |
| NFR-25 | Input validation | Pydantic şemaları + domain doğrulaması, 422 |
| NFR-26 | Güvenli konfigürasyon | pydantic-settings, secret'lar env/secret dosyasında, zayıf secret ile prod başlatma reddi |
| NFR-27 | Graylog veya eşdeğer merkezi loglama | Graylog 7, GELF ([ADR-0019](../adr/0019-gozlemlenebilirlik.md)) |
| NFR-28 | Servisler arası correlation ID | `X-Correlation-ID` → outbox → mesaj (`headers.x-correlation-id` + zarf) → consumer log ([ADR-0019](../adr/0019-gozlemlenebilirlik.md)) |
| NFR-29 | WebSocket ile anlık bildirim | [ADR-0016](../adr/0016-websocket-bildirimleri.md) |
| NFR-30 | Scheduler ile zamanlanmış görevler | [ADR-0017](../adr/0017-scheduler.md) |
| NFR-31 | CI/CD: otomatik test ve build | GitHub Actions ([ADR-0002](../adr/0002-teknoloji-yigini-ve-senkron-model.md)) |
| NFR-32 | Teslim: kaynak kod, README/kurulum, ER ve mimari diyagram, API/event dokümanı, testler, Compose, CI/CD, demo | Bu doküman seti + geliştirme fazları |
| NFR-33 | Önceki API test uygulaması CRM API testlerinde kullanılmalı | api-test-platform koleksiyonları ([ADR-0020](../adr/0020-test-stratejisi.md)) |
| NFR-34 | Geliştirme öncesi mimari tasarım onaya sunulmalı; tablo şeması, endpoint, sınıflar ve teknik çözüm gerekçelendirilmeli | [Onay paketi](../mimari/onay-paketi.md), ADR'ler |
| NFR-35 | Teslim aşamaları: analiz → ana CRM → entegrasyon → tamamlama | README "Geliştirme aşamaları" |

## 5. Kabul kriterleri (belge bölüm 7)

| ID | Kabul kriteri |
|---|---|
| AC-01 | Lead kaydından teklif ve satışa kadar uçtan uca senaryo çalışır |
| AC-02 | Yetkisiz kullanıcı başka temsilcinin kayıtlarına API üzerinden de erişemez |
| AC-03 | Aynı teklif eş zamanlı iki kez satışa dönüştürüldüğünde yalnızca bir satış oluşur |
| AC-04 | RabbitMQ geçici olarak kapandığında kaydedilmiş event daha sonra yayınlanır |
| AC-05 | Aynı mesaj tekrar işlendiğinde mükerrer PDF, görev veya bildirim oluşmaz |
| AC-06 | PDF veya bildirim servisi kapalıyken CRM ana işlemleri devam eder; servis açılınca bekleyen işler işlenir |
| AC-07 | Başarısız mesajlar deneme sınırından sonra DLQ üzerinden incelenebilir |
| AC-08 | Raporlar filtrelere uygun veri üretir ve arka plan işinin durumu takip edilebilir |
| AC-09 | Domain kuralları unit test; API, veritabanı ve queue entegrasyonları integration test ile doğrulanır |

## 6. Belgeye ek öğeler

| ID | Ek | Gerekçe |
|---|---|---|
| EK-01 | `SaleCancelled` event'i | Raporlar iptali yansıtmalı (ciro, dönüşüm); temsilci/yöneticiye bilgi. Belge iptali istiyor ama event tanımlamıyor. |
| EK-02 | `ReportCompleted` / `ReportFailed` event'leri | Rapor iş durumunun CRM'de izlenebilmesi (AC-08) ve kullanıcıya bildirim; Reporting Service CRM tablosuna yazamaz (NFR-09). |
| EK-03 | nginx API gateway | Tek origin: CORS yok, refresh cookie güvenli, yardımcı servislerin dosya/WS uçları tek adresten. |
| EK-04 | `/api/v1/notifications` yolunun Notification Service'e yönlendirilmesi | Bildirim listesi ve okundu işaretleme bildirim verisinin sahibi olan serviste; CRM'e senkron çağrı yok. |
| EK-05 | Refresh token (7 gün, rotasyonlu) | 15 dakikalık access token ile kullanılabilir oturum. |
| EK-06 | Telefon eşleşmesinde uyarı + yönetici gerekçeli devam | Telefon paylaşımlı olabilir (santral); e-posta/vergi no kadar kesin değil. |
| EK-07 | Satış iptali için 30 gün kuralı, yalnızca tam iptal | Belge iptal kuralını tanımlamıyor; kısmi iptal stok/tutar karmaşıklığını artırır. |
| EK-08 | İndirim eşiğinin `system_settings` tablosunda tutulması (varsayılan %15) | "Belirlenen indirim sınırı" kod değişikliği olmadan değiştirilebilmeli. |
| EK-09 | `stock_movements` stok hareket tablosu | Stok değişikliğinin denetlenebilirliği (BR-20), iade izi (BR-17). |
| EK-10 | Ürün türü (physical/service) | Hizmet ürünlerinde (kurulum, bakım) stok anlamsız. |
| EK-11 | Lead durum geçmişi ve atama geçmişi tabloları | "Durum takibi" (FR-07) ve görev devri izi. |
| EK-12 | Kullanıcı ekip değiştirdiğinde açık kayıtların `team_id`'sinin taşınması | Yönetici görünürlüğünün tutarlı kalması (BR-02). |
| EK-13 | Health endpoint'leri (`/health/live`, `/health/ready`) | Compose healthcheck ve bağımlılık sırası. |
| EK-14 | DLQ listeleme/yeniden kuyruğa alma CLI'ı | AC-07'deki "incelenebilmeli" maddesinin operasyonel karşılığı. |
| EK-15 | Teklif PDF önizleme (`POST /quotes/{id}/versions/{version_no}/preview`, RabbitMQ RPC) | Kalıcı PDF kuyrukta beklerken kullanıcı belgeyi anında görebilsin; servis kapalıyken 503, ana işlemler etkilenmez ([ADR-0026](../adr/0026-teklif-pdf-onizleme-rpc.md)). |
| EK-16 | Sistem durumu (`GET /admin/system-status`) | Admin servislerin ve kuyruk/DLQ sayılarının durumunu tek yerden görsün; NFR-08'in "API" yolunun somut örneği ([ADR-0025](../adr/0025-servisler-arasi-iletisim-stili.md)). |
| EK-17 | `QuoteDecided` event'i (onay/ret sonucu) | Temsilci teklifinin onaylandığını/reddedildiğini listeye bakmadan öğrensin; resmi PDF'i tetikler ([ADR-0027](../adr/0027-teklif-karar-eventi.md)). |
| EK-18 | Taslak ve resmi teklif PDF'i | Onaysız indirimin resmi belge olarak müşteriye gitmesini engeller ([ADR-0028](../adr/0028-taslak-ve-resmi-teklif-pdf.md)). |

## 7. Aktörler

| Aktör | Açıklama |
|---|---|
| Admin | Kullanıcı, ekip, rol/izin, katalog ve sistem ayarlarını yönetir; tüm kayıtları görür. |
| Yönetici (`manager`) | Tek bir ekibin yöneticisi; ekibinin kayıtlarını görür, lead atar, indirim onaylar, geç iptal yapar. |
| Satış temsilcisi (`sales_rep`) | Kendi lead, müşteri, teklif, satış ve görevlerini yönetir. |
| Scheduler (sistem) | Teklif süre dolumu, görev gecikmesi, temizlik job'ları. |
| CRM consumer (sistem) | `LeadAssigned` → arama görevi; rapor sonuçları → talep durumu. |
| Yardımcı servisler (sistem) | Notification, PDF, Reporting; event tüketir, kendi verisini yazar. |
| Operasyon (geliştirici) | DLQ inceleme, log izleme, yeniden işleme. |

## 8. Kullanım senaryoları

Kısaltma: **AA** ana akış, **AL** alternatif/hata akışı. Hata kodları [rest.md §1.5](../api/rest.md#15-hata-formatı-ve-hata-kodları)'te.

### UC-01 Giriş ve oturum yenileme (tüm kullanıcılar)
- **AA:** Kullanıcı e-posta/parola gönderir → access token (15 dk) gövdede, refresh token (7 gün) httpOnly cookie'de döner → token süresi dolunca istemci `POST /auth/refresh` ile yeni çift alır (eski refresh iptal edilir).
- **AL1:** Yanlış bilgi → 401 `invalid_credentials`. **AL2:** Pasif kullanıcı → 401 `invalid_credentials` (bilgi sızdırılmaz). **AL3:** 15 dk'da 5 başarısız deneme → 429. **AL4:** İptal edilmiş refresh token tekrar kullanılırsa tüm token ailesi iptal edilir → 401.

### UC-02 Kullanıcı, ekip ve rol/izin yönetimi (Admin)
- **AA:** Admin kullanıcı oluşturur (rol, ekip) → ekip oluşturur ve yönetici atar → rollerin izin setini düzenler. Her işlem audit'e yazılır.
- **AL1:** Bir ekibe ikinci yönetici atanamaz → 409. **AL2:** Kullanıcı silinmez, pasife alınır. **AL3:** Kullanıcının ekibi değişirse açık kayıtlarının `team_id`'si taşınır (EK-12).

### UC-03 Lead oluşturma ve mükerrer kontrol (Temsilci, Yönetici, Admin)
- **AA:** Kullanıcı lead bilgilerini girer → e-posta/telefon normalize edilir → mükerrer kontrolü temiz → lead `new` olarak oluşur; temsilci oluşturduysa sahibi kendisidir → sahip atandıysa `LeadAssigned` outbox'a yazılır.
- **AL1:** E-posta veya vergi no açık bir lead ya da müşteriyle eşleşir → 409 `duplicate_lead`. **AL2:** Yalnızca telefon eşleşir → 409 `possible_duplicate`; yönetici/admin `duplicate_override_reason` ile tekrar gönderip kaydı açabilir, temsilci açamaz. **AL3:** Eşleşen kayıt kullanıcının kapsamı dışındaysa kimliği gösterilmez.

### UC-04 Lead atama ve yeniden atama (Yönetici, Admin)
- **AA:** Yönetici lead'i ekibindeki temsilciye atar → aynı transaction'da: lead sahibi ve `team_id` güncellenir, lead'in açık görevleri yeni temsilciye aktarılır, `lead_assignments` ve audit kaydı yazılır, `LeadAssigned` outbox'a eklenir → crm-consumer 1 iş günü son tarihli "İlk arama" görevi açar, Notification temsilciye bildirim ve e-posta gönderir.
- **AL1:** Hedef kullanıcı yöneticinin ekibinde değil → 422 `invalid_assignee`. **AL2:** Lead `unqualified`/`converted` → 409 `invalid_state_transition`. **AL3:** Lead'de zaten aktarılmış açık "ilk arama" görevi varsa yeni görev açılmaz. **AL4:** Event işlendiğinde lead başka birine atanmışsa görev açılmaz (eski event). **AL5:** Aktarılan görevlerin gecikme işareti sıfırlanır; ilk arama görevinin son tarihi yeni atanma anına göre yeniden hesaplanır. Gecikmiş manuel görev yeni sahibe bir kez bildirilir.

### UC-05 Lead durum güncelleme (Temsilci, Yönetici, Admin)
- **AA:** `new → contacted → qualified` geçişleri yapılır; her geçiş `lead_status_history`'ye yazılır.
- **AL1:** İzinli olmayan geçiş → 409 `invalid_state_transition`. **AL2:** `unqualified` gerekçesiz → 422. **AL3:** `unqualified → contacted` temsilci tarafından → 403; yönetici yaparsa mükerrer kontrolü tekrar çalışır.

### UC-06 Lead'i müşteriye dönüştürme (Temsilci, Yönetici, Admin)
- **AA:** `qualified` lead için müşteri bilgileri (bireysel/kurumsal) girilir → tek transaction'da müşteri oluşur (sahip = lead sahibi), lead `converted` olur, lead'in görüşme, not ve açık görevleri müşteriye bağlanır.
- **AL1:** Lead `qualified` değil → 409. **AL2:** Mevcut bir müşteriye bağlama (`existing_customer_id`, kapsam içinde olmalı). **AL3:** Kurumsal müşteride vergi no eksik → 422.

### UC-07 Müşteri, iletişim, görüşme ve not yönetimi (Temsilci, Yönetici, Admin)
- **AA:** Müşteri kaydı oluşturulur/güncellenir → iletişim kişileri eklenir → görüşme (tip, tarih, özet) ve notlar girilir → görüşme geçmişi tarih sırasıyla sayfalı listelenir.
- **AL1:** Teklif/satışı olan müşteri silinmek istenir → 409 `resource_in_use`. **AL2:** Müşteri yeniden atanır → açık görevler aktarılır.

### UC-08 Ürün, kategori ve stok yönetimi (Admin; stok düzeltme Yönetici de)
- **AA:** Kategori ve ürün (tür, SKU, fiyat, KDV, stok) tanımlanır → fiyat değişir (audit) → stok gerekçeyle düzeltilir (`stock_movements`).
- **AL1:** Kullanılmış ürün silinemez → 409, pasife alınır. **AL2:** Düzeltme stoğu negatife düşürür → 409 `insufficient_stock`. **AL3:** Hizmet ürününde stok girilirse → 422.

### UC-09 Teklif oluşturma (Temsilci, Yönetici, Admin)
- **AA:** Kapsamdaki müşteri için kalemler (ürün, miktar, kalem indirimi), genel indirim ve `valid_until` girilir → ürün adı/fiyat/KDV snapshot'lanır, tutarlar hesaplanır → teklif v1 `draft` → `QuoteCreated` → PDF Service "TASLAK" filigranlı PDF üretir.
- **AL1:** Pasif ürün → 422 `product_inactive`. **AL2:** `valid_until` geçmiş tarih → 422.

### UC-10 Teklifi onaya gönderme (Temsilci, Yönetici, Admin)
- **AA:** `draft` teklif gönderilir → efektif indirim eşik (%15) altında/eşitse `approved` → `QuoteDecided` (`auto_approved=true`) → PDF Service resmi (filigransız) PDF üretir.
- **AL1:** Eşik aşıldı → `pending_approval` + `QuoteApprovalRequested` → yönetici bildirim alır. **AL2:** Süre dolmuş → 409 `quote_expired`.

### UC-11 Teklif onay/ret (Yönetici, Admin)
- **AA:** Teklif sahibinin ekip yöneticisi teklifi onaylar → `approved` → `QuoteDecided` → temsilciye bildirim + e-posta, PDF Service resmi PDF üretir.
- **AL1:** Ret gerekçeyle → `rejected` → `QuoteDecided` → temsilciye gerekçeli bildirim + e-posta. **AL2:** Başka ekibin teklifi → 404. **AL3:** Yönetici kendi teklifini onaylayamaz → 403 `self_approval_forbidden` (admin onaylar). **AL4:** Süre dolmuş → 409.

### UC-12 Teklif revizyonu (Temsilci, Yönetici, Admin)
- **AA:** `draft`, `approved` veya `rejected` teklif için yeni içerik gönderilir → önceki versiyon `superseded` olur ve değişmez → yeni versiyon `draft` → `QuoteRevised` → yeni PDF. Revizyon onay sürecini sıfırlar.
- **AL1:** `pending_approval`, `converted`, `expired` → 409. **AL2:** Eski versiyonlar `GET /quotes/{id}/versions/{n}` ile okunur.

### UC-13 Teklif PDF indirme (Temsilci, Yönetici, Admin)
- **AA:** Teklif detayındaki `pdf_url` ile `/files/pdf/...` istenir → PDF Service JWT'yi doğrular, belge snapshot'ındaki sahip/ekip ile yetkilendirir → versiyon onaylıysa resmi PDF, değilse her sayfasında "TASLAK – ONAYLANMAMIŞTIR" filigranı olan taslak döner (`X-Document-Variant: final|draft`).
- **AL1:** PDF henüz üretilmedi (servis kapalı/kuyrukta) → 404 `document_not_found`; arayüz "hazırlanıyor" gösterir ve önizleme sunar (EK-15): `POST /quotes/{id}/versions/{n}/preview` → PDF anında döner; PDF servisi kapalıysa veya 5 sn'de yanıt yoksa 503 `pdf_preview_unavailable`. **AL2:** Kapsam dışı → 404.

### UC-14 Tekliften satış (Temsilci, Yönetici, Admin)
- **AA:** `approved` ve süresi geçmemiş teklif için `POST /sales` → teklif ve fiziksel ürün satırları kilitlenir → stok yeterli → stok düşülür, `stock_movements` yazılır, satış ve satış kalemleri (snapshot fiyatlarla) oluşur, teklif `converted` olur, audit + `SaleCompleted` outbox → Notification, Reporting, PDF işler.
- **AL1:** Teklif onaysız → 409 `quote_not_approved`. **AL2:** Süre dolmuş → versiyon `expired` yapılır, 409 `quote_expired`. **AL3:** Stok yetersiz → 409 `insufficient_stock`, hiçbir stok değişmez. **AL4:** Aynı teklif eş zamanlı ikinci kez → 409 `quote_already_converted`.

### UC-15 Satış iptali (Temsilci ≤30 gün, Yönetici/Admin her zaman)
- **AA:** Gerekçeyle iptal → satış `cancelled`, fiziksel ürün stokları iade edilir (`cancel_return`), audit + `SaleCancelled`.
- **AL1:** Temsilci, 30 günden sonra → 403 `cancel_window_expired`. **AL2:** Zaten iptal → 409.

### UC-16 Görev yönetimi ve gecikme (Temsilci, Yönetici, Admin, Scheduler)
- **AA:** Görev oluşturulur (tip, öncelik, son tarih, ilişkili lead/müşteri) → tamamlanır.
- **AL1:** Son tarih geçer → scheduler bir kez `overdue_notified_at` işaretler ve `TaskOverdue` yazar → atanan kişiye bildirim/e-posta. **AL2:** Son tarih ileri alınırsa işaret sıfırlanır. **AL3:** Temsilci başkasına görev atayamaz → 403.

### UC-17 Bildirim alma (tüm kullanıcılar)
- **AA:** Arayüz `/ws`'ye bağlanır, ilk mesajda token gönderir → bildirim anlık gelir → okunmamış sayacı artar → kullanıcı okundu işaretler.
- **AL1:** Kullanıcı bağlı değil → bildirim listede bekler. **AL2:** 5 sn içinde doğrulama yok → 1008 ile kapatılır.

### UC-18 Rapor talebi ve indirme (Temsilci, Yönetici, Admin)
- **AA:** Kullanıcı rapor türü ve filtreleri seçer → CRM filtreleri doğrular, yetki kapsamını ekler, `queued` talep açar, `ReportRequested` yazar, 202 + talep id + `Location` + `Retry-After` döner → Reporting Excel üretir → `ReportCompleted` → CRM durumu `completed` yapar, kullanıcıya bildirim → kullanıcı `/files/reports/{id}` ile indirir.
- **AL1:** Kapsam dışı filtre (ör. temsilci başka temsilciyi seçer) → 422 `filter_out_of_scope`. **AL2:** Üretim hatası → `ReportFailed` → durum `failed`, hata mesajı görünür. **AL3:** Reporting kapalı → talep `queued` kalır, servis açılınca işlenir.

### UC-19 Denetim kaydı inceleme (Admin, Yönetici kendi ekibi)
- **AA:** Varlık, kullanıcı, işlem tipi ve tarih aralığıyla filtrelenmiş audit listesi; kayıtlar değiştirilemez.

### UC-20 DLQ inceleme ve yeniden işleme (Operasyon)
- **AA:** `<queue>.dlq` mesajları RabbitMQ Management UI veya `dlq list` CLI ile hata nedeni header'larıyla incelenir → sorun giderilir → `dlq replay` ile ana kuyruğa geri gönderilir (idempotency tekrar işlemeyi güvenli kılar).

## 9. Kabul kriterleri izlenebilirlik tablosu

| AC | Tasarım öğeleri | Doğrulama (test) |
|---|---|---|
| AC-01 | UC-03→UC-14; leads, customers, quotes, sales modülleri; outbox; PDF/Notification/Reporting consumer'ları | Uçtan uca compose testi (`tests/e2e/test_demo_flow.py`: bildirim, PDF, Excel rapor zinciri) + api-test-platform "lead→satış" koleksiyonu (`tests/api-collections/`) |
| AC-02 | `Actor` + `AccessScope` merkezi repository filtresi; kapsam dışı 404, izin yok 403; PDF/rapor servislerinde snapshot yetkisi ([ADR-0005](../adr/0005-yetki-modeli-ve-kayit-gorunurlugu.md), [ADR-0015](../adr/0015-dosya-indirme-ve-gateway.md)) | OpenAPI route listesinden üretilen IDOR paketi (`tests/e2e/test_idor.py`; sınıflandırılmayan yeni route testi kırar) |
| AC-03 | Teklif satırı `FOR UPDATE`, `sales.quote_id UNIQUE`, IntegrityError→409, opsiyonel Redis lock ([ADR-0009](../adr/0009-es-zamanli-satis-ve-stok.md)) | Gerçek PostgreSQL'de iki paralel bağlantıyla eş zamanlı satış testi |
| AC-04 | Transactional outbox, ayrı relay, backoff, publisher confirms ([ADR-0011](../adr/0011-transactional-outbox.md)) | RabbitMQ durdurulup başlatılan kesinti testi (`tests/e2e/test_outage.py`) |
| AC-05 | `processed_messages` + `tasks.source_message_id`, `documents (document_type, entity_id, version_no)`, `notifications (source_message_id, recipient_user_id)`, `report_jobs.request_id` UNIQUE ([ADR-0013](../adr/0013-idempotent-consumer.md)) | Aynı mesajı iki kez yayınlayan integration testleri + compose'da aynı `message_id` ile iki kez yayın → tek bildirim (`test_outage.py`) |
| AC-06 | Topolojinin relay tarafından önceden declare edilmesi, durable quorum kuyruklar, kritik akışlarda CRM'in yardımcı servise senkron bağımlılığı olmaması; önizleme RPC'si 5 sn timeout + `mandatory` ile hızlı 503 ([ADR-0025](../adr/0025-servisler-arasi-iletisim-stili.md), [ADR-0026](../adr/0026-teklif-pdf-onizleme-rpc.md)) | PDF/Notification container'ı durdurulup CRM işlemi yapılan ve sonra servisi açan test; PDF servisi kapalıyken önizleme 503, teklif 201 (`test_outage.py`) |
| AC-07 | Retry kuyruğu (10 sn TTL), `x-death` sayacı, 3 deneme, `<queue>.dlq`, hata header'ları, DLQ CLI ([ADR-0012](../adr/0012-rabbitmq-topolojisi-retry-dlq.md)) | Her zaman hata veren handler ile DLQ testi: 3 deneme → `retries_exhausted`; okunamayan zarf → denemesiz `permanent` (`test_outage.py`) |
| AC-08 | `report_requests` durum makinesi, CRM'in kapsam enjeksiyonu, Reporting projeksiyonları, `ReportCompleted`/`ReportFailed` ([ADR-0014](../adr/0014-raporlama-mimarisi.md)) | Bilinen seed ile Excel içeriği karşılaştırma testi + durum takibi testi |
| AC-09 | Hexagonal katmanlar (DB'siz domain), gerçek PostgreSQL/RabbitMQ ile integration ([ADR-0020](../adr/0020-test-stratejisi.md)) | CI'da unit + integration job'ları |
