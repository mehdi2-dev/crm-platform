# ADR-0004: JWT RS256 ile kimlik doğrulama

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** NFR-24, NFR-26

## Bağlam
Kullanıcı CRM'e giriş yapar ama dosya indirme ve WebSocket için yardımcı servislere de doğrudan (gateway üzerinden) istek atar. Yardımcı servisler CRM'e senkron bağlanmamalı ([ADR-0003](0003-veri-sahipligi-ve-veritabani-ayrimi.md)).

## Karar
- **Access token:** JWT, **RS256**, 15 dakika. Claim'ler: `sub`, `role`, `team_id`, `iss=crm`, `aud=crm-platform`, `iat`, `exp`, `jti`; header'da `kid`.
- **Private key yalnızca CRM'de** (`crm-api` container'ına secret olarak mount). Diğer servisler yalnızca public key ile doğrular; rotasyon için birden fazla public key (`kid` ile) yüklenebilir.
- **Refresh token:** opak rastgele değer, 7 gün; DB'de yalnızca SHA-256 hash'i (`refresh_tokens`). Her kullanımda rotasyon; iptal edilmiş bir token tekrar kullanılırsa aynı `family_id`'deki tüm token'lar iptal edilir (çalıntı tespiti).
- Refresh token httpOnly, `Secure`, `SameSite=Strict`, `Path=/api/v1/auth` cookie'de taşınır; access token SPA belleğinde tutulur (localStorage yok).
- CRM her istekte kullanıcının aktifliğini ve rol izinlerini cache'ten (Redis, kısa TTL; DB fallback) doğrular.
- Parolalar bcrypt; giriş denemesi Redis ile sınırlanır.

## Gerekçe
- Asimetrik imza: yardımcı servisler token **doğrulayabilir ama üretemez**; bir servisin ele geçirilmesi token sahteciliğine yol açmaz.
- Kısa access token süresi, yardımcı servislerde iptal kontrolü olmamasının riskini 15 dakikayla sınırlar.
- Cookie + tek origin (gateway) CSRF ve XSS yüzeyini küçültür.

## Sonuçlar
- (+) Servisler arası çalışma zamanı bağımlılığı olmadan yetkilendirme.
- (−) Pasife alınan kullanıcı yardımcı servislerde en fazla 15 dk daha dosya indirebilir/WS'e bağlanabilir (kabul edilen risk).
- (−) `team_id` claim'i ekip değişikliğinde 15 dk'ya kadar eski kalabilir; CRM kendi kontrollerinde DB'deki güncel değeri kullanır.

## Değerlendirilen alternatifler
- **HS256 paylaşılan secret:** her servis token üretebilir hale gelir.
- **Sunucu tarafı oturum + introspection:** yardımcı servislerin her istekte CRM'e sorması gerekir.
- **Refresh token'ı gövdede/localStorage'da tutmak:** XSS ile çalınabilir.
