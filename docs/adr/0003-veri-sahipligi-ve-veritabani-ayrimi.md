# ADR-0003: Veri sahipliği: servis başına veritabanı ve snapshot payload

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** NFR-02, NFR-07, NFR-08, NFR-09, [ADR-0025](0025-servisler-arasi-iletisim-stili.md)

## Bağlam
Yardımcı servisler bağımsız çalışabilmeli, CRM ile yalnızca API veya RabbitMQ üzerinden haberleşmeli ve CRM tablolarına doğrudan yazmamalı. Compose ortamında kaynak tüketimi makul kalmalı.

## Karar
- Tek PostgreSQL 16 instance'ında dört veritabanı: `crm`, `notification`, `pdf`, `reporting`.
- Her servisin kendi DB kullanıcısı (`*_app`) ve migration kullanıcısı vardır; `REVOKE CONNECT ... FROM PUBLIC`, her kullanıcı yalnızca kendi veritabanına `CONNECT` alır. Yardımcı servis kullanıcılarının `crm` veritabanına bağlanma yetkisi yoktur.
- Yardımcı servisler ihtiyaç duydukları veriyi **event payload'ındaki snapshot'tan** alır (müşteri bilgisi, kalemler, tutarlar, alıcı e-postası, `owner_id`/`team_id`).
- Yardımcı servisler CRM'i senkron çağırmaz; CRM'den yardımcı servislere yalnızca [ADR-0025](0025-servisler-arasi-iletisim-stili.md) koşullarını sağlayan, kritik olmayan, okuma amaçlı senkron sorgular yapılabilir (PDF önizleme RPC, sağlık sorgusu).
- CRM'in yardımcı servis verisine ihtiyacı (rapor durumu) da event ile gelir (`ReportCompleted`/`ReportFailed`).

## Gerekçe
- "CRM tablolarına doğrudan yazmamalı" kuralı yalnızca kod disipliniyle değil, **DB yetkisiyle** garanti edilir; okuma bile mümkün değildir.
- Kritik akışlarda senkron çağrı olmadığı için CRM kapalıyken yardımcı servisler kuyruktaki işleri işlemeye, yardımcı servisler kapalıyken CRM çalışmaya devam eder (AC-06); yalnızca önizleme ve sağlık sorgusu kendi fallback'iyle etkilenir.
- Tek instance compose'da hafiftir; servisler ileride ayrı instance'a taşınırken yalnızca bağlantı adresi değişir.

## Sonuçlar
- (+) Net veri sahipliği, bağımsız migration ve dağıtım.
- (−) Payload'lar büyür, veri kopyalanır. Snapshot'lar olay anını yansıtır; bu belgeler (PDF) için zaten istenen davranıştır.
- (−) Yetki snapshot'ı sonradan eskiyebilir (ör. kullanıcının ekibi değişirse eski PDF'in `team_id`'si eski ekiptir). Sahip (`owner_id`) erişimi korunur; kabul edilen sınırdır.
- (−) Raporlama verisi projeksiyon olduğundan event teslim gecikmesi kadar geride kalabilir (saniyeler).

## Değerlendirilen alternatifler
- **Aynı veritabanında servis başına şema:** yetkiyle sınırlandırılabilir ama yanlış yapılandırma riski daha yüksek; ayrı veritabanı fiziksel olarak daha net.
- **Servis başına ayrı PostgreSQL instance'ı:** en güçlü izolasyon, ancak compose'da gereksiz kaynak ve operasyon yükü.
- **Yardımcı servislerin CRM API'sinden veri çekmesi:** CRM'e çalışma zamanı bağımlılığı ve servis-servis kimlik doğrulaması gerektirir; CRM kapalıyken PDF/rapor üretilemez.
