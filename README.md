# CRM ve Satış Yönetim Platformu

Potansiyel müşteriden satışa kadar tüm süreci yöneten web tabanlı CRM uygulaması. Ana uygulama **modüler monolith + hexagonal mimari** ile, yardımcı işler (bildirim, PDF, raporlama) **RabbitMQ** üzerinden haberleşen bağımsız servislerle geliştirilir.

> Durum: Analiz aşaması. Mimari tasarım onaylanmadan geliştirmeye başlanmayacak.

## Modüller

| Bileşen | Sorumluluk |
|---|---|
| **Ana CRM** (`backend/`) | Kullanıcı, ekip, rol/izin, lead, müşteri, ürün, teklif, satış, görev, denetim kayıtları |
| **Notification Service** | E-posta ve sistem içi (WebSocket) bildirimler |
| **PDF Service** | Teklif ve satış belgelerinin arka planda üretilmesi |
| **Reporting Service** | Büyük raporlar ve filtreli Excel çıktıları |

## Planlanan teknoloji yığını

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic, OpenAPI/Swagger
- **Veritabanı:** PostgreSQL 16
- **Mesajlaşma:** RabbitMQ (exchange/routing key, ack, retry, DLQ, Transactional Outbox, idempotent consumer)
- **Cache ve kilit:** Redis
- **Frontend:** Vue 3 + Vite
- **Kimlik:** JWT, rol bazlı erişim kontrolü, kayıt seviyesinde yetki
- **Gözlemlenebilirlik:** Graylog, servisler arası correlation ID
- **Altyapı:** Docker Compose, GitHub Actions (test + build)

## Klasör yapısı

```
backend/                     Ana CRM (hexagonal: domain / application / adapters)
services/
  notification-service/      Bildirim servisi
  pdf-service/               PDF servisi
  reporting-service/         Rapor servisi
frontend/                    Vue arayüzü
docs/
  analiz/                    Gereksinimler, kullanım senaryoları, iş kuralları
  mimari/                    Mimari ve ER diyagramları
  adr/                       Mimari karar kayıtları
  api/                       API ve event (mesaj sözleşmesi) dokümantasyonu
```

## Event'ler

| Event | Tetiklediği iş |
|---|---|
| `LeadAssigned` | Arama görevi ve bildirim |
| `QuoteCreated` / `QuoteRevised` | PDF üretimi |
| `QuoteApprovalRequested` | Yöneticiye bildirim |
| `SaleCompleted` | Bildirim ve raporlama |
| `ReportRequested` | Arka planda Excel raporu |
| `TaskOverdue` | Gecikme bildirimi |

## Geliştirme aşamaları

1. **Analiz:** gereksinimler, kullanım senaryoları, ER diyagramı, mimari tasarım
2. **Ana CRM:** kimlik, yetki, müşteri, lead, ürün, teklif, satış, görev modülleri
3. **Entegrasyon:** RabbitMQ, yardımcı servisler, Redis, bildirimler
4. **Tamamlama:** frontend, raporlar, hata senaryoları, testler, deployment

Kurulum talimatları geliştirme başladığında eklenecek.
