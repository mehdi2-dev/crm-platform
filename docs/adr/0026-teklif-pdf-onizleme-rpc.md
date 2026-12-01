# ADR-0026: Teklif PDF önizleme için RabbitMQ RPC

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** FR-22, EK-15, AC-06, [ADR-0025](0025-servisler-arasi-iletisim-stili.md)

## Bağlam
Kalıcı teklif PDF'i `QuoteCreated`/`QuoteRevised` ile asenkron üretilir; kuyruk boşalana veya PDF servisi açılana kadar kullanıcı belgeyi göremez (UC-13 AL1). Kullanıcı bir versiyonun belgesini anında görmek istiyor. Şablon ve WeasyPrint PDF Service'tedir. İhtiyaç ADR-0025'in dört koşulunu sağlar: kullanıcı bekliyor, yanıt gerekli, yan etkisiz, kritik akış dışında.

## Karar
- `POST /api/v1/quotes/{id}/versions/{version_no}/preview` (izin `quotes.read`; CRM `AccessScope` kontrolü yapar, kapsam dışı 404). CRM versiyon snapshot'ını `QuoteCreated` v1 payload şemasıyla hazırlar.
- İstek `pdf.rpc` (durable, **direct**) exchange'ine routing key `pdf.rpc.render-preview` ile yayınlanır: `reply_to=amq.rabbitmq.reply-to` (direct reply-to), AMQP `correlation_id` = çağrı başına yeni UUID, `delivery_mode=1`, `expiration=5000`, `mandatory=True`; izleme ID'si `headers.x-correlation-id`'de.
- `pdf.rpc.render-preview` kuyruğunu sunucu (`pdf-rpc` container'ı, PDF Service ile aynı imaj, DB bağlantısı yok) declare eder: **durable + auto-delete classic kuyruk, exclusive değil** (RabbitMQ 4.4 kalıcı olmayan, exclusive olmayan kuyrukları reddeder; Gün 2 spike'ı). Servis kapalıyken kuyruk yoktur → `mandatory` ile mesaj geri döner (`basic.return`) → CRM beklemeden 503.
- İstemci: yayın ve tüketim aynı kanalda; reply-to tüketimi **no-ack**. Timeout **5 sn** → 503 `pdf_preview_unavailable`. Tanınmayan `correlation_id`'li yanıtlar atılır. **Otomatik retry yok.** Bellek içi circuit breaker: art arda 3 hata/timeout → 30 sn boyunca RabbitMQ'ya gitmeden 503.
- Yanıt gövdesi ham PDF baytlarıdır (base64 değil), en fazla **5 MB**; CRM `application/pdf` olarak döner, **saklamaz**. Önizleme "ÖNİZLEME" filigranı taşır.
- **Outbox, retry kuyruğu ve DLQ yok:** işlem bir sorgudur, durum değiştirmez, doğal olarak idempotenttir.
- Hexagonal: quotes application katmanında `QuotePreviewRenderer` portu, outbound adaptör `RabbitRpcPreviewRenderer`; unit testlerde sahte adaptör. Sözleşme: [events.md §8](../api/events.md#8-rpc-teklif-pdf-önizleme).

## Gerekçe
- Taşıma zaten RabbitMQ; servis-servis kimlik doğrulaması, yeni HTTP ucu ve adres yönetimi gerekmez; yük `pdf-rpc` replikalarına dağılır.
- `mandatory` + auto-delete kuyruk "servis kapalı" durumunu timeout beklemeden ayırır; `expiration` istemcinin vazgeçtiği isteğin işlenmesini önler; direct reply-to geçici yanıt kuyruğu gerektirmez.
- `pdf-rpc`'nin `pdf-worker`'dan ayrı olması önizlemenin prefetch=1 kalıcı PDF kuyruğunun arkasında beklemesini önler.

## Sonuçlar
- (+) Kabul: `pdf-rpc` ve `pdf-worker` durdurulunca önizleme 503, teklif oluşturma 201, PDF event'i kuyrukta bekler (AC-06 korunur).
- (−) Correlation eşleme, timeout ve breaker kodu bakım yükü getirir; breaker durumu process başınadır.
- (−) Ne zaman anti-pattern: kritik yazma akışında ve zincirleme çağrılarda. RabbitMQ RPC tutorial: "şüphedeysen RPC'den kaçın"; bu sınır ADR-0025 ile zorlanır.

## Değerlendirilen alternatifler
- **REST ile PDF servisine senkron çağrı:** çalışır; ancak servis kapalıyken bağlantı hatası/timeout beklenir, adres ve servis kimliği yönetimi eklenir.
- **Asenkron üretip hazır olunca bildirmek:** kalıcı PDF akışı zaten böyledir; "şimdi göster" ihtiyacını karşılamaz.
- **CRM içinde WeasyPrint ile üretmek:** ağır bağımlılık CRM imajına girer, şablon ve PDF sahipliği iki yere bölünür.
