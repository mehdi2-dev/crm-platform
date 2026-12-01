# ADR-0019: Gözlemlenebilirlik: JSON log, Graylog, correlation ID

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** NFR-27, NFR-28

## Bağlam
Merkezi loglama ve servisler arası correlation ID isteniyor; bir isteğin CRM, relay ve tüketici servislerdeki izleri tek ID ile bulunabilmeli.

## Karar
- Tüm process'ler stdout'a tek satır **JSON log** yazar; zorunlu alanlar `timestamp`, `level`, `service`, `correlation_id`, `user_id`, `message`; bağlama göre `event_type`, `message_id`, `consumer`, `job`.
- **Graylog 7** ayrı compose profilinde (`observability`); profil açıldığında override dosyası Docker log driver'ını **GELF** yapar. Profil kapalıyken loglar `docker compose logs` ile okunur.
- **Correlation ID:** gateway/middleware `X-Correlation-ID`'yi alır veya üretir → yanıt header'ı ve hata gövdesi → `outbox.correlation_id` → AMQP `headers.x-correlation-id` + zarf alanı `correlation_id` → consumer log context'i (`contextvars`) → tüketicinin ürettiği yeni event'ler. Scheduler job'ları çalıştırma başına yeni ID üretir.
- AMQP `correlation_id` **özelliği** izleme için kullanılmaz; RPC istek/yanıt eşleştirmesine ayrılmıştır ([ADR-0026](0026-teklif-pdf-onizleme-rpc.md)). Tutarlılık için event'ler de izleme ID'sini yalnızca header ve zarfta taşır. RPC isteklerinde izleme ID'si `headers.x-correlation-id`'dedir; `pdf-rpc` loglarına geçer.
- Hassas alanlar (parola, token, TCKN, `Authorization`) log formatter'ında maskelenir.
- Health: her serviste `/health/live` ve `/health/ready`.

## Gerekçe
- Stdout + log driver, uygulamayı Graylog'a bağımlı kılmaz (Graylog kapalıyken servis çalışır).
- Graylog geliştirme makinesinde ağırdır (MongoDB + Data Node); ayrı profil varsayılan kurulumu hafif tutar.

## Sonuçlar
- (+) "Satış isteği → SaleCompleted → PDF/Notification/Reporting" zinciri tek correlation ID ile aranabilir.
- (−) Metrik/trace (OpenTelemetry) yok; relay gecikmesi gibi göstergeler log olarak üretilir.

## Değerlendirilen alternatifler
- **Uygulama içinden doğrudan GELF handler:** Graylog kapalıyken log kaybı/gecikme, uygulamaya ağ bağımlılığı.
- **ELK/Loki:** belge Graylog veya eşdeğerini istiyor; Graylog belgede adı geçen seçenek.
- **OpenTelemetry tracing:** değerli ama kapsamı büyütür; correlation ID ile temel izlenebilirlik sağlanıyor.
- **İzleme ID'sini AMQP `correlation_id` özelliğinde taşımak (önceki taslak):** RPC eşleştirmesiyle çakışır; aynı alanın iki anlamı olur.
