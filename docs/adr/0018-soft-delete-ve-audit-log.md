# ADR-0018: Soft delete ve denetim kayıtları

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** BR-19, BR-20, FR-34

## Bağlam
Geçmiş işlemlerde kullanılan kayıtlar fiziksel silinmemeli; kritik değişiklikler kullanıcı, tarih ve değişiklik bilgisiyle denetlenebilir olmalı.

## Karar
- Silinebilir kayıtlarda `deleted_at`/`deleted_by` (soft delete); varsayılan sorgular silinmişleri hariç tutar; unique index'ler partial. Kullanılmış ürün/müşteri silinmek istenirse 409 `resource_in_use` (ürün pasife alınır). Teklif, satış, görev, görüşme, stok hareketi ve audit kayıtları için silme ucu yoktur; kullanıcılar pasife alınır. Ayrıntı: [is-kurallari §10](../analiz/is-kurallari.md#10-silme-ve-denetim-kuralları).
- Fiziksel silme **DB yetkisiyle** de engellenir: `crm_app` kullanıcısının iş tablolarında `DELETE` yetkisi yoktur (yalnızca `outbox`, `processed_messages`, `refresh_tokens`).
- `audit_logs`: `actor_type`, `actor_id`, `actor_role`, `action`, `entity_type`, `entity_id`, `team_id`, `before`, `after` (yalnızca değişen alanlar, hassas alanlar maskeli), `correlation_id`, `created_at`. **İş değişikliğiyle aynı transaction'da** `AuditLogger` portu üzerinden yazılır. `crm_app` yalnızca `INSERT, SELECT` yapabilir.

## Gerekçe
- Aynı transaction, "değişiklik oldu ama izi yok" durumunu imkânsız kılar.
- DB yetkileri, uygulama hatası veya elle yazılmış sorgu ile silme/değiştirme riskini kapatır.
- `correlation_id`, audit kaydını loglar ve event'lerle ilişkilendirir.

## Sonuçlar
- (+) Denetim kayıtları değiştirilemez ve silinemez.
- (−) Audit tablosu büyür; `created_at` ile partition veya arşivleme ileride gerekebilir.
- (−) Soft delete'li tablolarda tüm sorguların filtreyi unutmaması gerekir; repository taban sınıfı varsayılan olarak ekler.

## Değerlendirilen alternatifler
- **DB trigger ile audit:** aktör ve correlation bilgisi uygulama bağlamındadır, trigger'a taşımak zahmetli; domain anlamı (action adı) kaybolur.
- **Audit'i event olarak asenkron yazmak:** commit ile audit arasında kayıp riski.
- **Fiziksel silme + arşiv tablosu:** FK'lı geçmiş kayıtları bozar.
