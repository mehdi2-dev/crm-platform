# ADR-0025: Servisler arası iletişim stili

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** NFR-07, NFR-08, NFR-11, AC-06, EK-16

## Bağlam
Değerlendirici notu: *"Async ve sync queue sistemine bakacağız; mikroservis kullanımını da araştır."* Belge yardımcı servislerin CRM ile "API veya RabbitMQ üzerinden" haberleşmesini, bağımsız çalışmasını ve bir servis kapalıyken CRM'in devam etmesini (AC-06) istiyor. Senkron çağrı çalışma zamanı bağımlılığı yaratır; tamamen yasaklamak ise kullanıcının anında yanıt beklediği okuma ihtiyaçlarını çözümsüz bırakır. Üç eksenli analiz: [mimari §15](../mimari/mimari.md#15-senkron-ve-asenkron-üç-eksen).

## Karar
- **Varsayılan asenkron event** (outbox → `crm.events`). Durum değiştiren her servisler arası etki event'tir.
- Servisler arası **senkron** çağrıya yalnızca dört koşul **birlikte** sağlanırsa izin verilir: (1) kullanıcı sonucu bekliyor, (2) yanıt gerekli, (3) durum değiştirmiyor (yan etkisiz/okuma), (4) kritik iş akışında değil (hiçbir yazma transaction'ının içinde çağrılmaz).
- Yön yalnızca CRM → yardımcı servis; **yardımcı servisler CRM'i senkron çağırmaz**.
- Her senkron çağrıda **timeout**, **fallback**, **retry politikası** ve gerekirse **circuit breaker** tanımlıdır. **Zincirleme senkron çağrı (A→B→C) yasaktır**: senkron isteği karşılayan servis başka servisi senkron çağıramaz.
- Bugünkü iki kullanım: PDF önizleme RPC ([ADR-0026](0026-teklif-pdf-onizleme-rpc.md)) ve sistem durumu sorgusu.

**Sistem durumu (REST, senkron):** `GET /api/v1/admin/system-status` (izin `settings.manage`, varsayılan yalnızca admin).
- CRM, `notification-api`, `pdf-api`, `reporting-api` container'larının `/health/ready` uçlarını senkron **`httpx`** ile paralel çağırır; servis başına **2 sn timeout**, **retry yok**.
- RabbitMQ Management API'den (`http://rabbitmq:15672/api/queues`, `monitoring` etiketli salt okunur kullanıcı) kuyruk ve DLQ mesaj sayılarını okur.
- Ulaşılamayan veya timeout olan servis yanıtta `"status": "down"` döner; endpoint yine **200**. Management API'ye ulaşılamazsa `broker.status = "down"`.
- Adresler Compose DNS adlarıyla (`http://pdf-api:8000`); servis keşfi aracı (Consul vb.) gerekmez. Health uçları gateway dışına açılmaz, çağrı iç ağdadır.
- Circuit breaker yok: çağrı seyrek (admin ekranı) ve 2 sn timeout üst sınırı yeterli.

## Gerekçe
- Dört koşul senkron çağrının hatasını kullanıcının o anki okuma isteğiyle sınırlar; satış, teklif, rapor talebi etkilenmez (AC-06).
- Yan etkisiz çağrı outbox, idempotency ve retry altyapısı gerektirmez; tekrarı zararsızdır.
- Zincir yasağı gecikme ve hata olasılıklarının çarpılmasını, "distributed monolith"e kaymayı önler ([mimari §16](../mimari/mimari.md#16-mikroservis-yaklaşımı)).
- Belgedeki "API veya RabbitMQ" ifadesi iki yolla da karşılanır: event + RPC (RabbitMQ), sağlık sorgusu (REST).

## Sonuçlar
- (+) Varsayılan modelin dayanıklılığı korunur, etkileşimli okuma ihtiyaçları çözülür; admin servis ve kuyruk sağlığını tek uçtan görür.
- (−) CRM'e `httpx` bağımlılığı ve RabbitMQ Management kullanıcısı (secret) eklenir.
- (−) Her yeni senkron çağrı bu dört koşulla gerekçelendirilmelidir (PR incelemesinde kontrol listesi).

## Değerlendirilen alternatifler
- **Tamamen asenkron (senkron hiç yok):** en basit dayanıklılık modeli; ancak "şimdi göster" ihtiyaçları polling/bildirimle çözülür, servis sağlığı yalnızca loglardan izlenir.
- **REST ile servisler arası yaygın senkron çağrı:** basit görünür; zamansal bağlaşım, zincirleme hata ve AC-06 ihlali riski.
- **gRPC:** güçlü sözleşme ve performans; iki okuma çağrısı için protobuf/kod üretimi ve yığına yeni protokol eklemeye değmez.
