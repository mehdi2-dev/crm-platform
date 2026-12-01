# ADR-0023: Redis kullanımı: cache, kilit, limiter, pub/sub

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** NFR-22

## Bağlam
Belge uygun veriler için cache, gerektiğinde locking ve cache invalidation istiyor. Redis'in çökmesi doğruluğu bozmamalı.

## Karar
| Kullanım | Anahtar / kanal | TTL | Davranış |
|---|---|---|---|
| Katalog cache (kategori listesi, ürün detayı/listesi) | `crm:catalog:*` | 5 dk | Değişiklikte **commit sonrası** invalidation |
| Rol izinleri | `crm:role_perms:<role>` | 10 dk | İzin değişince invalidation |
| Kullanıcı aktiflik/ekip | `crm:user:<id>` | 60 sn | Pasife alma/ekip değişikliğinde invalidation |
| Sistem ayarları | `crm:settings` | 60 sn | Değişiklikte invalidation |
| Satış ön kilidi | `lock:sale:quote:<id>` | 10 sn | `SET NX PX`, commit sonrası `DEL` (sahiplik token'ı ile) |
| Giriş deneme sınırı | `crm:login:<email>:<ip>` | 15 dk | 5 başarısız denemede 429 |
| Bildirim push | `notifications.user.<id>` | – | Pub/sub ([ADR-0016](0016-websocket-bildirimleri.md)) |

- Tüm Redis erişimi **fail-open**'dır: hata loglanır, cache için DB'ye düşülür, kilit atlanır. Giriş limiti Redis kapalıyken devre dışı kalır (WARN log).
- Cache yalnızca okuma kolaylığıdır; yazma kararları (stok, fiyat snapshot'ı) her zaman DB'den, kilit altında okunur.

## Gerekçe
- Katalog ve izinler sık okunur, seyrek değişir; cache için en uygun veriler.
- Commit sonrası invalidation, rollback olan bir işlemin cache'i boşa silmesini veya commit öncesi okunan eski verinin cache'e yazılmasını sınırlar; TTL son güvencedir.

## Sonuçlar
- (+) Redis kapalıyken sistem çalışır (yavaşlar).
- (−) Invalidation ile TTL arasında kısa süre eski veri görülebilir (yalnızca okuma ekranlarında).

## Değerlendirilen alternatifler
- **Redis'i doğruluk için kilit olarak kullanmak:** bkz. [ADR-0009](0009-es-zamanli-satis-ve-stok.md).
- **Uygulama içi bellek cache'i:** çoklu instance'ta tutarsız invalidation.
