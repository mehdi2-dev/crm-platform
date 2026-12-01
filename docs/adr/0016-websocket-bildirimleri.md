# ADR-0016: WebSocket ile anlık bildirim

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** FR-29, NFR-29

## Bağlam
Kullanıcılar bildirimleri sayfa yenilemeden görmeli; bağlı olmayan kullanıcılar sonradan görebilmeli. Bildirim verisi Notification Service'e aittir.

## Karar
- WebSocket ucu Notification Service'te (`/ws`, gateway üzerinden). Bağlantı kabulünden önce **Origin izin listesi** kontrol edilir.
- **Token query string'de taşınmaz.** Bağlantı açıldıktan sonra istemci ilk mesajda `{"type":"auth","token":"..."}` gönderir; **5 sn** içinde geçerli token gelmezse bağlantı **1008** ile kapatılır. Başarıda `{"type":"auth_ok","unread_count":n}`.
- Access token süresi dolunca sunucu bağlantıyı **4401** ile kapatır; SPA token'ı yenileyip yeniden bağlanır. 30 sn'de bir ping.
- `notification-worker` bildirimi DB'ye yazıp commit ettikten sonra Redis `notifications.user.<user_id>` kanalına yayınlar; `notification-api` instance'ları abone olur ve bağlı soketlere iletir.
- Kaçırılan bildirimler `GET /api/v1/notifications` ile görülür; okundu işaretleme REST ile.

## Gerekçe
- Query string'deki token gateway/erişim loglarına ve tarayıcı geçmişine sızar; ilk mesajla doğrulama bunu önler.
- Redis pub/sub, worker ve API process'lerini ayırır ve birden fazla API instance'ını destekler; Redis zaten yığında var.
- DB'deki kayıt doğruluk kaynağıdır; push yalnızca kolaylıktır, kaybolması veri kaybı değildir.

## Sonuçlar
- (+) Bağlantı kesintilerinde veri kaybı yok.
- (−) Redis pub/sub teslim garantisi vermez; SPA yeniden bağlanınca okunmamış sayısını yeniden çeker.
- (−) WebSocket ucu async'tir (bkz. [ADR-0002](0002-teknoloji-yigini-ve-senkron-model.md)).

## Değerlendirilen alternatifler
- **Server-Sent Events:** tek yönlü yeterli olurdu, ancak header ile token gönderilemez (EventSource) ve belge WebSocket istiyor.
- **Token'ı `Sec-WebSocket-Protocol` header'ında taşımak:** çalışır ama standart dışı kullanım, proxy loglarına düşebilir.
- **Polling:** anlık değil, gereksiz yük.
