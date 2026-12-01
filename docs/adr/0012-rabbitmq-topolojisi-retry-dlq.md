# ADR-0012: RabbitMQ topolojisi, sınırlı retry ve DLQ

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** NFR-12…NFR-16, AC-07

## Bağlam
Belge exchange/routing key, acknowledgement, kalıcı mesaj, sınırlı retry ve DLQ istiyor; başarısız mesajlar deneme sınırından sonra incelenebilmeli.

## Karar
- Tek **topic exchange `crm.events`**; routing key'ler `<varlık>.<olay>` (`lead.assigned`, `quote.created`, `quote.revised`, `quote.approval_requested`, `sale.completed`, `sale.cancelled`, `report.requested`, `report.completed`, `report.failed`, `task.overdue`).
- Her (servis, event) çifti için kendi **quorum** kuyruğu (`notification.lead-assigned` gibi); kuyruk üçlüsü: `<queue>`, `<queue>.retry`, `<queue>.dlq`. Ayrıntı: [events.md §4](../api/events.md#4-rabbitmq-topolojisi).
- **Manual ack**, ack commit'ten sonra. Kalıcılık: durable exchange/kuyruk + `delivery_mode=2`.
- **Retry:** geçici hatada `reject(requeue=false)` → DLX `crm.retry` → `<queue>.retry` (TTL **10 sn**) → DLX varsayılan exchange → ana kuyruk. Deneme sayısı `x-death`'ten okunur; **3. deneme** de başarısızsa consumer mesajı `crm.dlq` üzerinden `<queue>.dlq`'ya hata header'larıyla yayınlar (confirm bekler) ve ack'ler.
- **Kalıcı hatalar** (şema/doğrulama, bilinmeyen sürüm) retry'sız doğrudan DLQ.
- Quorum `x-delivery-limit=5` ek güvencedir: ack'lenmeden çöken consumer'da zehirli mesaj sonsuz döngüye girmez.
- Topoloji tek tanımdan idempotent declare edilir; relay başlangıçta tamamını declare eder.
- DLQ inceleme: Management UI + `dlq list/replay/purge` CLI.
- **RPC topolojisi** ([ADR-0026](0026-teklif-pdf-onizleme-rpc.md)): durable **direct** exchange `pdf.rpc`; kuyruk `pdf.rpc.render-preview` durable + auto-delete classic kuyruk, sunucu (`pdf-rpc`) tarafından declare edilir (relay declare etmez). İstek `delivery_mode=1`, `expiration=5000`, `mandatory=True`; yanıt direct reply-to (`amq.rabbitmq.reply-to`). RPC için **retry ve DLQ yoktur**; hata istemciye 503 olarak döner.

## Gerekçe
- Kuyruğun (servis, event) bazında olması bir tüketicinin hatasının diğerlerini etkilemesini önler ve DLQ'ları anlamlı kılar; replay yalnızca ilgili kuyruğa yapılır.
- TTL'li retry kuyruğu, sıcak döngüde yeniden deneme yerine gecikmeli deneme sağlar ve broker dışında durum tutmaz.
- Quorum kuyruklar replikasyon ve teslim limiti sunar; RabbitMQ 4.x'te klasik mirrored kuyruklar yoktur.
- RPC mesajları kalıcı olmamalıdır: 5 sn sonra kimse yanıtı beklemez; servis kapalıyken kuyruğun hiç olmaması `basic.return` ile anında hata verir (event kuyruklarının tersine, AC-06 burada "beklet" değil "hemen reddet" demektir).

## Sonuçlar
- (+) AC-07: deneme sınırından sonra mesaj, hata nedeniyle birlikte DLQ'da kalır.
- (−) Kuyruk sayısı fazladır (18 × 3); topoloji kodla yönetildiği için operasyonel yük düşüktür.
- (−) Sabit 10 sn gecikme; üstel gecikme gerekirse kademeli retry kuyrukları eklenebilir.

## Değerlendirilen alternatifler
- **`requeue=true` ile anında tekrar:** sıcak döngü, sayaç yok.
- **Consumer içinde sleep + tekrar:** kuyruğu bloklar.
- **Delayed message plugin:** ek eklenti bağımlılığı.
- **Servis başına tek kuyruk, çok binding:** bir event türündeki hata diğerlerini geciktirir; DLQ analizi zorlaşır.
