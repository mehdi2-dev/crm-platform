# ADR-0011: Transactional Outbox ve relay

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** NFR-18, AC-04, AC-06

## Bağlam
CRM işlemi commit edildiğinde event kaybolmamalı; RabbitMQ geçici olarak kapalıyken kaydedilmiş event daha sonra yayınlanabilmeli. DB ve broker arasında dağıtık transaction yoktur.

## Karar
- Use case'ler event'leri `EventPublisher` portuna verir; adaptör bunları **iş transaction'ı içinde** `outbox` tablosuna yazar (id = `message_id`, routing key, payload, correlation_id). Doğrudan broker'a yayın yapılmaz.
- Ayrı **`crm-outbox-relay`** process'i döngüde `SELECT ... WHERE published_at IS NULL AND next_attempt_at <= now() ORDER BY created_at LIMIT n FOR UPDATE SKIP LOCKED` ile okur; her mesajı **persistent**, `mandatory=True` ve **publisher confirms** ile yayınlar; ack gelince `published_at` doldurur. Hata/nack/return'de `attempts`, `last_error` ve üstel backoff ile `next_attempt_at` güncellenir.
- Teslim garantisi **at-least-once**; tekrarları tüketici idempotency'si yutar ([ADR-0013](0013-idempotent-consumer.md)).
- Yayınlanmış kayıtlar **7 gün** sonra scheduler ile silinir.
- Reporting Service de `ReportCompleted`/`ReportFailed` için aynı kalıbı (kendi `outbox` tablosu + relay döngüsü) kullanır; çekirdek `crm_messaging` kütüphanesindedir.

## Gerekçe
- Event, iş verisiyle aynı commit'e girdiği için "işlem oldu ama event yok" veya "event var ama işlem geri alındı" durumları oluşmaz.
- `SKIP LOCKED` birden fazla relay instance'ının aynı satırı eşzamanlı yayınlamasını engeller, yatay ölçeğe izin verir.
- Publisher confirms + `mandatory`, broker'ın mesajı gerçekten bir kuyruğa yazdığını doğrular.

## Sonuçlar
- (+) AC-04: broker kapalıyken CRM çalışır, event'ler birikir ve broker açılınca yayınlanır.
- (−) Yayın gecikmesi relay döngü aralığı kadardır (≈1 sn).
- (−) Confirm sonrası `published_at` commit'lenemezse mesaj tekrar yayınlanır (tasarım gereği at-least-once).
- (−) Global sıra garantisi yoktur; tüketiciler sıradan bağımsız yazılır.

## Değerlendirilen alternatifler
- **Commit sonrası doğrudan yayın:** commit ile yayın arasında çökme event kaybettirir.
- **CDC (Debezium) ile outbox okuma:** güçlü ama Kafka Connect/ek altyapı gerektirir.
- **PostgreSQL LISTEN/NOTIFY tek başına:** kalıcı değildir; relay'i uyandırmak için ileride ek olarak kullanılabilir.
