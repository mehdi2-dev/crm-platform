# ADR-0014: Raporlama mimarisi

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** FR-31…FR-33, NFR-06, NFR-11, AC-08

## Bağlam
Büyük raporlar ve Excel çıktıları arka planda Reporting Service'te üretilmeli, raporlar filtrelere uygun olmalı ve iş durumu takip edilebilmeli. Reporting CRM veritabanını okuyamaz ([ADR-0003](0003-veri-sahipligi-ve-veritabani-ayrimi.md)).

## Karar
- **Kalıp:** Azure *Asynchronous Request-Reply*. `POST /api/v1/reports` → **202 Accepted** + `Location: /api/v1/reports/{id}` + `Retry-After: 5`; istemci `Location`'ı izler. İsteğe bağlı `Idempotency-Key` header'ı: aynı kullanıcı + anahtar tekrarında yeni talep açılmaz, mevcut talep aynı yanıtla döner (`report_requests.idempotency_key`).
- **Talep CRM'de:** filtreleri doğrular, kullanıcının yetki kapsamını (`owner`/`team`/`all`) `scope` olarak ekler, `report_requests` tablosuna `queued` kayıt açar, `ReportRequested` yazar. Kapsam dışı filtre 422.
- **Veri Reporting'de:** `SaleCompleted`, `SaleCancelled`, `QuoteCreated`, `QuoteRevised` event'lerinden kendi `sales_facts`, `sale_line_facts`, `quote_facts` projeksiyonlarını idempotent ve sıradan bağımsız upsert'lerle tutar.
- **Üretim:** `reporting-consumer` talebi `report_jobs`'a (queued) yazar; `reporting-worker` işi `SKIP LOCKED` ile alır, filtre **ve** kapsamı sorguya uygular, openpyxl `write_only` ve `yield_per` ile akış halinde Excel üretir, dosyayı volume'a yazar ve kendi outbox'ından `ReportCompleted`/`ReportFailed` yayınlar (belgeye ek, EK-02).
- **Durum CRM'de:** crm-consumer bu event'lerle `report_requests` durumunu günceller; kullanıcı `GET /api/v1/reports/{id}` ile izler, `/files/reports/{id}` ile indirir.
- Rapor türleri: filtreli satış raporu; temsilci performansı (satış adedi, KDV hariç ciro, ağırlıklı ortalama indirim, teklif→satış dönüşüm oranı — iptal edilen satış dönüşüm sayılmaz).

## Gerekçe
- Yetki kararı tek yerde (CRM) verilir; Reporting kapsamı yalnızca uygular.
- Akış **event koreografisiyle basit bir saga**dır: CRM (talep) → Reporting (üretim) → CRM (durum); merkezi orkestratör ve dağıtık transaction yoktur, her adım kendi transaction'ında commit eder, başarısızlık `ReportFailed` ile telafi edilir.
- Projeksiyonlar raporlamaya uygun düz yapıdadır; CRM'in işlem tablolarına yük bindirilmez.
- Uzun işin consumer dışında yapılması RabbitMQ heartbeat/`consumer_timeout` sorunlarını önler.

## Sonuçlar
- (+) AC-08: durum `queued → completed/failed` olarak izlenir; Reporting kapalıyken talep `queued` bekler.
- (−) CRM'de `running` durumu görünmez (yalnızca queued/completed/failed); ihtiyaç olursa `ReportStarted` event'i eklenebilir.
- (−) Projeksiyonlar event akışından önceki veriyi içermez; ilk kurulumda boştur, mevcut veri için gerekirse yeniden oynatma (backfill) komutu eklenir.
- Rapor dosyaları varsayılan 30 gün saklanır, sonra `reporting-worker` dosyayı siler ve `report_jobs.file_path`'i boşaltır; indirme 404 `report_not_found` döner (onay paketi §6, karar 9).
- Çöken worker'da `running` kalan işler `heartbeat_at` ile tespit edilip en fazla 3 kez yeniden kuyruğa alınır.

## Değerlendirilen alternatifler
- **Raporu CRM içinde senkron üretmek:** kullanıcıyı bekletir, belgeye aykırı.
- **Reporting'in CRM veritabanının read replica'sını okuması:** veri sahipliği kuralını deler, şemaya sıkı bağlılık.
- **Raporu tek event'te tüm veriyi taşıyarak istemek:** büyük mesajlar, broker'a uygunsuz.
