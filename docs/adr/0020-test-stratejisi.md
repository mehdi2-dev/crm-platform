# ADR-0020: Test stratejisi

- **Durum:** Önerildi (onay bekliyor)
- **Tarih:** 2026-11-30
- **İlgili:** AC-01…AC-09, NFR-33

## Bağlam
Domain kuralları unit test, API/DB/queue entegrasyonları integration test ile doğrulanmalı; kabul kriterleri (eş zamanlı satış, kesinti, tekrar mesaj, DLQ, IDOR) otomatik testle kanıtlanmalı. Önceki API test uygulaması kullanılmalı.

## Karar
- **Domain unit:** DB'siz, saf Python; tüm durum geçiş tabloları, tutar hesabı, indirim eşiği, mükerrer politikası, iptal penceresi, iş günü hesabı, `AccessScope`.
- **Application unit:** use case'ler sahte port'larla. Sahte `EventPublisher` bir **in-process sync adapter**'dır (Laravel'deki `sync` queue driver benzeri): event kuyruğa gitmeden aynı process'te hemen ilgili handler'a verilir veya listeye yazılır; testler asenkron akışı deterministik doğrular. `QuotePreviewRenderer` için sahte adaptör kullanılır.
- **Integration:** gerçek **PostgreSQL 16** ve **RabbitMQ 4.4** (CI service container'ları); **SQLite kullanılmaz**. Test başına transaction rollback veya şema temizliği.
- **Eş zamanlılık testleri:** iki ayrı DB bağlantısı ve barrier ile aynı teklifin iki satışı; aynı ürünü içeren iki teklifin stoğu aşan satışı.
- **Kesinti senaryoları:** RabbitMQ durdurulur → işlem başarılı ve outbox'ta bekler → başlatılır → yayınlanır; PDF/Notification durdurulur → CRM çalışır → servis başlatılır → işlenir; aynı mesaj iki kez → tek kayıt; her zaman hata veren handler → 3 deneme → DLQ; **PDF servisi kapalı** (`pdf-rpc` + `pdf-worker` durdurulur) → önizleme 503 `pdf_preview_unavailable`, teklif oluşturma 201, PDF event'i kuyrukta bekler; bir servis kapalıyken `GET /api/v1/admin/system-status` 200 döner ve o servisi `down` gösterir.
- **Sözleşme testleri:** producer çıktısı ve consumer örnekleri `crm_contracts` JSON Schema'sına karşı.
- **IDOR paketi:** FastAPI route listesinden üretilir; 2 ekip × 2 temsilci; yeni bir route paket tarafından kapsanmazsa test kırılır.
- **API koleksiyonları:** api-test-platform formatında (`tests/api-collections/`): giriş/token aktarımı, lead→teklif→satış akışı, negatif senaryolar; CI'da compose ortamına karşı koşulur.

## Gerekçe
- `FOR UPDATE`, `SKIP LOCKED`, partial unique index, CHECK ve deferrable FK davranışları yalnızca gerçek PostgreSQL'de doğrulanabilir.
- Hexagonal yapı domain'i hızlı ve deterministik test etmeye olanak verir.

## Sonuçlar
- (+) Her kabul kriterinin bir otomatik testi vardır ([gereksinimler §9](../analiz/gereksinimler.md#9-kabul-kriterleri-izlenebilirlik-tablosu)).
- (−) Integration testleri daha yavaştır; kesinti ve uçtan uca testler main ve nightly'de koşar.
- (−) api-test-platform'da komut satırı koşturucu yoksa küçük bir CLI/script eklenmesi gerekir (açık soru).

## Değerlendirilen alternatifler
- **SQLite ile hızlı integration:** kilit ve constraint davranışları farklı, yanlış güven verir.
- **Testcontainers:** yerelde kullanılabilir; CI'da service container'ları daha basit.
- **Yalnızca uçtan uca test:** yavaş, hata yerini göstermez.
