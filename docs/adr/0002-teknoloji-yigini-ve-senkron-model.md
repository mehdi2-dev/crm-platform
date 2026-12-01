# ADR-0002: Teknoloji yığını ve senkron çalışma modeli

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** NFR-20…NFR-31

## Bağlam
Belge "mevcut teknoloji yığınına uygun framework", PostgreSQL/MySQL, Redis, RabbitMQ, Docker Compose, merkezi loglama ve CI/CD istiyor. Geliştiricinin mevcut yığını referans projedeki Python/FastAPI/SQLAlchemy/Vue'dur. Teslim süresi kısadır.

## Karar
| Alan | Seçim |
|---|---|
| Dil / API | Python 3.12, FastAPI, Pydantic 2, OpenAPI |
| Veri | PostgreSQL 16, SQLAlchemy 2.1 **senkron** (psycopg3), Alembic |
| Mesajlaşma | RabbitMQ 4.4, **pika `>=1.5,<2`** (`pika.Connection`, publisher confirms) |
| HTTP istemcisi | httpx (senkron; yalnızca sağlık sorgusu, [ADR-0025](0025-servisler-arasi-iletisim-stili.md)) |
| Cache / kilit | Redis 8 |
| Zamanlama | APScheduler 3.11 |
| Belgeler | WeasyPrint (PDF), openpyxl `write_only` (Excel) |
| Frontend | Vue 3, Vite 8, Node 24 |
| Altyapı | nginx gateway, Docker Compose, GitHub Actions, uv workspace + `uv.lock` |
| Loglama | Graylog 7 (ayrı compose profili), stdout JSON + GELF |

- Endpoint'ler ve consumer'lar senkron yazılır. Tek istisna Notification Service'in WebSocket ucudur (FastAPI WebSocket doğası gereği async); orada DB erişimi thread pool'da, Redis aboneliği `redis.asyncio` ile yapılır.
- **pika sürümü:** pika 1.5.0 (17.11.2026) yeni thread-safe `pika.Connection`'ı önerilen giriş noktası yapar; `BlockingConnection` deprecated ve Pika 2.0'da kaldırılacak. Sürüm yeni olduğundan Gün 2'de relay (publisher confirms), consumer (manual ack) ve RPC (direct reply-to) için kısa bir **spike** yapılır; sorun çıkarsa `pika>=1.4,<1.5` + `BlockingConnection`'a sabitlenir ve gerekçe bu ADR'ye yazılır.
- **Async I/O ≠ async protokol:** async I/O (aio-pika, `async def`) bir uygulama detayıdır; async protokol (event, fire-and-forget) mimari bir karardır. HTTP async istemciyle kullanılsa da senkron bir protokoldür (Azure Architecture Center, *Interservice communication*). Bu ADR I/O modelini seçer; iletişim stili [ADR-0025](0025-servisler-arasi-iletisim-stili.md)'tedir.

### Spike sonucu (2026-12-01, CRM-65)
`pika 1.5.0` + RabbitMQ 4.4 ile denendi; **pika 1.5 ve `pika.Connection` korunuyor.**
- **Publisher confirms:** `confirm_delivery(callback)` + `basic_publish(on_publish=...)` ile delivery tag eşleştirmesi çalışıyor. `mandatory` ile yönlendirilemeyen mesaj önce Basic.Return, sonra Basic.Ack ile dönüyor; ikisi birlikte izleniyor (`crm_messaging.publisher`).
- **Manual ack:** delivery callback'i kanalın worker thread'inde, sırayla çalışıyor; DB işi callback içinde güvenle yapılabiliyor. Confirm beklemesi aynı kanalda yapılırsa deadlock olur; bu yüzden DLQ yayını ayrı kanaldan yapılıyor.
- **Direct reply-to:** `amq.rabbitmq.reply-to` ile istek/yanıt çalışıyor.
- **Bulunan iki RabbitMQ 4.x farkı:** (1) kalıcı olmayan ve exclusive olmayan kuyruklar reddediliyor; RPC kuyruğu durable + auto-delete yapıldı ([ADR-0026](0026-teklif-pdf-onizleme-rpc.md)). (2) Quorum kuyrukların varsayılan teslim sınırı 20; DLQ'da `x-delivery-limit=-1` verildi, yoksa listeleme mesaj kaybettiriyordu ([events.md §4](../api/events.md#4-rabbitmq-topolojisi)).

## Gerekçe
- Referans projeyle tutarlılık: aynı session/UoW, Alembic, import-linter, test kalıpları yeniden kullanılır; senkron kod daha basit yazılır, debug ve test edilir (eşzamanlılık testleri gerçek bağlantılarla).
- **aio-pika seçilmedi:** relay, consumer ve worker ayrı ve doğası gereği senkron process'lerdir; crm-api endpoint'leri `def` olduğu için FastAPI bunları thread pool'da çalıştırır, senkron pika event loop'u bloklamaz; iki kütüphane iki topoloji/test seti demektir.
- Bu ölçekte (onlarca eşzamanlı kullanıcı) async'in getirisi yoktur; gerekirse uvicorn worker ve consumer replikası artırılır.
- GitHub Actions belgedeki "GitLab CI/CD veya eşdeğer" şartını karşılar; repo GitHub'dadır.

## Sonuçlar
- (+) Tek programlama modeli, düşük bilişsel yük.
- (−) Uzun süren işler consumer'ı bloklar; bu yüzden uzun işler (rapor) ayrı worker'a alınır ve consumer'da prefetch düşük tutulur.
- (−) WebSocket ucu async/sync karışımıdır; yalnızca notification-api ile sınırlıdır.
- (−) pika 1.5 yenidir; spike sonucu sürüm sabitlemesini değiştirebilir.

## Değerlendirilen alternatifler
- **Tam async (SQLAlchemy asyncio + aio-pika):** referansla tutarsız, test ve hata ayıklama karmaşıklığı; ölçek kazancı gereksiz.
- **Celery (referans projede var):** retry/DLQ/outbox kavramlarını soyutlar; belge bu kavramların açıkça uygulanmasını istiyor.
- **MySQL:** partial index, `SKIP LOCKED`, `jsonb`, pg_trgm gibi kullanılan özelliklerde PostgreSQL daha güçlü.
