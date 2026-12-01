# ADR-0001: Modüler monolith ve hexagonal mimari

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** NFR-01, NFR-02, NFR-03, NFR-10

## Bağlam
Belge ana CRM'in modüler monolith + hexagonal mimariyle, iş verisinin tek ilişkisel veritabanında tutulmasını ve domain katmanının framework/altyapıdan ayrılmasını istiyor. Satış (teklif + stok + satış) ve lead dönüştürme (lead + müşteri + görev) gibi işlemler birden çok iş alanını tek seferde ve atomik değiştirmeli.

## Karar
- Ana CRM tek dağıtım birimidir; 9 modülden oluşur: `identity`, `leads`, `customers`, `catalog`, `quotes`, `sales`, `tasks`, `audit`, `reporting_requests`.
- Her modül `domain` → `application` (use case + port) → `adapters` (inbound HTTP, outbound persistence/facade adaptörleri) katmanlarına ayrılır; bağımlılık yalnızca içe doğrudur.
- Modüller birbirinin tablolarına erişmez; yalnızca hedef modülün `facade`'ını, kendi tanımladıkları port'un adaptörü üzerinden çağırır. Ortak kavramlar (`Actor`, `AccessScope`, `Money`, `UnitOfWork`, `EventPublisher`) `shared` kernel'dedir.
- Kurallar import-linter kontratlarıyla CI'da zorlanır ([mimari §5](../mimari/mimari.md#5-hexagonal-katmanlar-ve-klasör-yapısı)).
- Aynı kod tabanı dört process olarak çalışır: `crm-api`, `crm-outbox-relay`, `crm-scheduler`, `crm-consumer`.

## Gerekçe
- Belge zorunluluğu; tek transaction ile çok modüllü işlemler ACID kalır, dağıtık transaction/saga gerekmez.
- Modül sınırları ve port'lar ileride bir modülü servise ayırmayı mümkün kılar.
- Domain'in DB'siz test edilebilmesi (AC-09) hexagonal yapının doğal sonucudur.
- Referans projede (api-test-platform) aynı katmanlama ve import-linter kalıbı kullanıldı; bilgi ve kod yeniden kullanılır.

## Sonuçlar
- (+) Basit dağıtım, tek migration seti, güçlü tutarlılık.
- (+) Sınır ihlalleri derleme zamanı yerine CI'da otomatik yakalanır.
- (−) Facade/port katmanı ek kod getirir; küçük modüllerde tören hissi oluşabilir.
- (−) Tek veritabanında modüller arası FK'lar vardır; modül ayrıştırılırsa bu FK'lar kaldırılmalıdır.

## Değerlendirilen alternatifler
- **Klasik katmanlı monolith (controller/service/repository):** domain izolasyonu ve modül sınırları zayıf; belgedeki hexagonal şartını karşılamaz.
- **CRM'i iş alanı bazında mikroservislere bölmek:** belge istemiyor; satış/stok tutarlılığı için saga ve dağıtık kilit gerekir.
- **Modül başına ayrı PostgreSQL şeması:** belge "her iş alanı için ayrı veritabanı beklenmiyor" diyor; FK ve tek transaction avantajını azaltır, kazancı küçük.
