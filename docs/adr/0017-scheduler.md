# ADR-0017: Zamanlanmış görevler (scheduler)

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** NFR-30, FR-19, FR-28, BR-04

## Bağlam
Teklif süre dolumu, görev gecikmesi tespiti ve tablo temizliği zamanlanmış çalışmalı; birden fazla container çalışsa bile işler tekrar etmemeli.

## Karar
- **APScheduler 3.11**, ayrı `crm-scheduler` container'ında, job'lar kodda tanımlı (`MemoryJobStore`, kalıcı job store yok).
- Her job kendi transaction'ında önce `pg_try_advisory_xact_lock(<job_lock_id>)` alır; alamazsa o turu atlar (tek instance garantisi). Job'lar ayrıca **kendileri idempotenttir** (koşullu UPDATE, `overdue_notified_at IS NULL` gibi işaretler).
- Job'lar:

| Job | Sıklık | İş |
|---|---|---|
| `expire_quotes` | 15 dk | Güncel versiyonu `draft`/`pending_approval`/`approved` ve `valid_until` İstanbul günü geçmiş teklifleri `expired` yapar, audit (sistem aktörü) |
| `detect_overdue_tasks` | 5 dk | `open` ve `due_at < now()` ve `overdue_notified_at IS NULL` görevleri 500'lük partilerle işaretler, görev başına `TaskOverdue` outbox kaydı |
| `cleanup_outbox` | Günlük 03:00 | `published_at < now() - 7 gün` kayıtları siler |
| `cleanup_processed_messages` | Günlük 03:30 | 30 günden eski kayıtları siler |
| `cleanup_refresh_tokens` | Günlük 04:00 | Süresi dolmuş/iptal edilmiş token'ları siler |

- Yardımcı servisler kendi `processed_messages` temizliğini worker içindeki günlük döngüyle yapar.

## Gerekçe
- Job tanımları kodla versiyonlanır; kalıcı job store'a gerek yoktur (kaçırılan tur bir sonraki turda telafi edilir çünkü sorgular durum bazlıdır).
- Advisory lock ek tablo/altyapı gerektirmez ve transaction bitince otomatik bırakılır.

## Sonuçlar
- (+) Scheduler çökse de veri tutarlılığı bozulmaz; satış anında süre kontrolü ayrıca yapılır ([ADR-0009](0009-es-zamanli-satis-ve-stok.md)).
- (−) Süre dolumu en fazla 15 dk gecikmeli yansır (satış/onay anındaki kontrol bunu kapatır).

## Değerlendirilen alternatifler
- **Celery beat:** Celery bağımlılığı gerektirir ([ADR-0002](0002-teknoloji-yigini-ve-senkron-model.md)).
- **Cron container'ı:** loglama, correlation ve kod paylaşımı zayıf.
- **APScheduler SQLAlchemyJobStore:** job'lar zaten kodda; kalıcılık gereksiz karmaşıklık.
